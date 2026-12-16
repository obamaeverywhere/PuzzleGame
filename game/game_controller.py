"""Application controller: window, main loop, input routing and screen switching.

Frame flow (60 FPS, never blocked by the camera):

1. pygame events -> keyboard shortcuts and mouse fallback pointer
2. newest VisionFrame from the camera thread -> HandInput -> HandState
3. hand or mouse becomes the active :class:`Pointer`
4. gesture events -> current screen (then global handlers)
5. screen.update / screen.draw, then the global cursor + FPS overlay
"""

from __future__ import annotations

import logging
import random
import time

import cv2
import numpy as np
import pygame

from camera.camera_manager import CameraManager, CameraStatus, VisionFrame
from config import TARGET_FPS, VISION, WINDOW_SIZE, Colors, Settings
from effects.animations import EffectLayer, FloatingText, ScreenFlash
from effects.particles import AmbientField, ParticleSystem
from effects.sound_manager import SoundManager
from game.game_state import GameState, Session, can_transition
from game.interaction_manager import Pointer
from game.statistics import StatsStore
from ui.theme import Fonts, background, draw_ring, draw_text, reset_caches
from vision.coordinate_mapper import CoordinateMapper
from vision.gesture_recognizer import Gesture, GestureEvent
from vision.hand_input import HandInput, HandState

log = logging.getLogger(__name__)

MOUSE_IDLE_S = 2.0   # mouse is the active pointer for this long after it moves


class App:
    def __init__(self, use_camera: bool = True, camera_index: int | None = None,
                 fullscreen: bool = False, settings: Settings | None = None,
                 headless: bool = False):
        pygame.init()
        reset_caches()
        pygame.display.set_caption("GESTURE PUZZLE")
        flags = pygame.SCALED | pygame.RESIZABLE
        if fullscreen:
            flags |= pygame.FULLSCREEN
        try:
            self.window = pygame.display.set_mode(WINDOW_SIZE, flags, vsync=0 if headless else 1)
        except pygame.error:
            self.window = pygame.display.set_mode(WINDOW_SIZE, flags)
        self.size = WINDOW_SIZE
        self.clock = pygame.time.Clock()
        self.settings = settings or Settings.load()
        if camera_index is not None:
            self.settings.camera_index = camera_index
        self.sound = SoundManager(self.settings.volume, self.settings.muted)
        self.stats_store = StatsStore()
        self.mapper = CoordinateMapper(*WINDOW_SIZE, VISION.active_inset_x, VISION.active_inset_y)
        self.hand_input = HandInput(self.mapper)
        self.hand: HandState = self.hand_input.state
        self.pointer = Pointer()
        self.vision: VisionFrame | None = None
        self.particles = ParticleSystem()
        self.ambient = AmbientField(*WINDOW_SIZE)
        self.overlay = EffectLayer()
        self.session: Session | None = None
        self.running = True
        self.fps = 0.0
        self.time_fn = time.monotonic   # injectable clock (tests use simulated time)
        self.now = self.time_fn()

        self.use_camera = use_camera
        self.camera = CameraManager(self.settings.camera_index, self.settings.lowlight_fps_boost)
        if use_camera:
            self.camera.start()
        else:
            self.camera.status = CameraStatus.OFF

        self._mouse = Pointer(source="mouse")
        self._last_mouse_activity = -1e9
        self._mouse_down_prev = False
        self._cam_cache: dict[tuple, tuple[int, pygame.Surface]] = {}
        self._cursor_trail: list[tuple[float, float]] = []

        from ui.camera_screen import CaptureScreen
        from ui.game_screen import GameScreen
        from ui.main_menu import MainMenu
        from ui.settings_screen import SettingsScreen
        from ui.victory_screen import VictoryScreen

        self.screens = {
            GameState.MENU: MainMenu(self),
            GameState.SETTINGS: SettingsScreen(self),
            GameState.CAPTURE: CaptureScreen(self),
            GameState.PLAYING: GameScreen(self),
            GameState.VICTORY: VictoryScreen(self),
        }
        self.state = GameState.MENU
        self.screen = self.screens[self.state]
        self.screen.enter()

    # ------------------------------------------------------------------ #
    # Navigation
    # ------------------------------------------------------------------ #
    def switch(self, state: GameState, **kwargs) -> None:
        if not can_transition(self.state, state):
            log.error("Illegal transition %s -> %s", self.state, state)
            return
        self.screen.exit()
        self.state = state
        self.screen = self.screens[state]
        self.screen.enter(**kwargs)

    def start_game(self, photo: np.ndarray, photo_path=None) -> None:
        self.session = Session(photo=photo, photo_path=photo_path,
                               difficulty=self.settings.difficulty, jigsaw=self.settings.jigsaw)
        self.switch(GameState.PLAYING, new_board=True)

    def quit(self) -> None:
        self.running = False

    # ------------------------------------------------------------------ #
    # Camera helpers for screens
    # ------------------------------------------------------------------ #
    def camera_surface(self, size: tuple[int, int]) -> pygame.Surface | None:
        """Latest camera frame scaled to ``size`` (cached per frame & size)."""
        frame = self.vision
        if frame is None:
            return None
        key = tuple(size)
        cached = self._cam_cache.get(key)
        if cached and cached[0] == frame.frame_id:
            return cached[1]
        img = cv2.resize(frame.display_rgb, key, interpolation=cv2.INTER_AREA)
        surf = pygame.image.frombuffer(img.tobytes(), key, "RGB")
        self._cam_cache[key] = (frame.frame_id, surf)
        return surf

    def camera_ready(self) -> bool:
        return self.use_camera and self.camera.status == CameraStatus.RUNNING and self.vision is not None

    def apply_camera_settings(self) -> None:
        if self.use_camera:
            self._cam_cache.clear()
            self.camera.restart(self.settings.camera_index, self.settings.lowlight_fps_boost)

    def random_seed(self) -> random.Random:
        return random.Random()

    # ------------------------------------------------------------------ #
    # Feedback helpers
    # ------------------------------------------------------------------ #
    def flash(self, color=(255, 255, 255), duration: float = 0.45) -> None:
        self.overlay.add(ScreenFlash(duration, color=color))

    def toast(self, text: str, pos=None, color=Colors.CYAN, size: int = 30) -> None:
        pos = pos or (self.size[0] / 2, self.size[1] / 2)
        self.overlay.add(FloatingText(1.1, text=text, pos=pos, color=color,
                                      font=Fonts.get(size, bold=True)))

    def celebrate(self, x: float | None = None, y: float | None = None) -> None:
        x = self.pointer.x if x is None else x
        y = self.pointer.y if y is None else y
        self.particles.burst(x, y, n=60, speed=380)
        self.toast("Nice!", (x, y - 30), Colors.AMBER, 34)
        self.sound.play("cheer")

    # ------------------------------------------------------------------ #
    # Input
    # ------------------------------------------------------------------ #
    def _handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.quit()
            elif event.type == pygame.KEYDOWN:
                self._on_key(event.key)
            elif event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                self._last_mouse_activity = self.now

    def _on_key(self, key: int) -> None:
        if key == pygame.K_ESCAPE:
            self.screen.on_escape()
        elif key == pygame.K_F11:
            pygame.display.toggle_fullscreen()
        elif key == pygame.K_l:
            self.settings.show_landmarks = not self.settings.show_landmarks
            self.settings.save()
        elif key == pygame.K_m:
            self.settings.muted = self.sound.muted = not self.sound.muted
            self.settings.save()
            self.toast("Muted" if self.sound.muted else "Sound on", size=24)
        elif key == pygame.K_F3:
            self.settings.show_fps = not self.settings.show_fps
        else:
            self.screen.on_key(key)

    def _update_pointer(self, dt: float) -> None:
        # Mouse fallback pointer
        mx, my = pygame.mouse.get_pos()
        down = pygame.mouse.get_pressed()[0]
        m = self._mouse
        m.x, m.y = mx, my
        m.pressed = down
        m.just_pressed = down and not self._mouse_down_prev
        m.just_released = self._mouse_down_prev and not down
        m.visible = pygame.mouse.get_focused()
        self._mouse_down_prev = down

        self.vision = self.camera.latest() if self.use_camera else None
        self.hand = self.hand_input.update(self.vision, self.now, dt)
        h = self.hand

        # Source arbitration: never switch source in the middle of a drag; the
        # hand is primary, the mouse takes over only while it is being used.
        mouse_active = down or m.just_released or (self.now - self._last_mouse_activity < MOUSE_IDLE_S)
        prev = self.pointer
        if prev.source == "hand" and prev.pressed and h.present:
            use_hand = True
        elif prev.source == "mouse" and (prev.pressed or down):
            use_hand = False
        else:
            use_hand = h.present and (not mouse_active or h.just_pressed)
        if use_hand:
            p = Pointer(h.cursor[0], h.cursor[1], h.pinching, h.just_pressed,
                        h.just_released, h.lost, True, "hand")
        elif self.pointer.source == "hand" and self.pointer.pressed:
            # Hand disappeared mid-pinch without a release edge: release safely.
            p = Pointer(self.pointer.x, self.pointer.y, False, False, True, True, False, "none")
        else:
            p = Pointer(m.x, m.y, m.pressed, m.just_pressed, m.just_released, False,
                        m.visible, "mouse")
        self.pointer = p
        pygame.mouse.set_visible(p.source != "hand")

        for ev in h.events:
            self._dispatch_gesture(ev)

    def _dispatch_gesture(self, ev: GestureEvent) -> None:
        if self.screen.on_gesture(ev):
            return
        if ev.gesture == Gesture.THUMBS_UP:
            self.celebrate()

    # ------------------------------------------------------------------ #
    # Main loop
    # ------------------------------------------------------------------ #
    def step(self, dt: float) -> None:
        """One frame of game logic + rendering (also used by smoke tests)."""
        self.now = self.time_fn()
        self._handle_events()
        self._update_pointer(dt)
        self.ambient.update(dt)
        self.particles.update(dt)
        self.overlay.update(dt)
        self.screen.update(dt)

        screen = self.window
        screen.blit(background(*self.size), (0, 0))
        self.ambient.draw(screen)
        self.screen.draw(screen)
        self.particles.draw(screen)
        self.overlay.draw(screen)
        self._draw_cursor(screen)
        if self.settings.show_fps:
            self._draw_fps(screen)
        pygame.display.flip()

    def run(self) -> None:
        try:
            while self.running:
                dt = min(self.clock.tick(TARGET_FPS) / 1000.0, 0.1)
                self.fps = self.clock.get_fps()
                self.step(dt)
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self.camera.stop()
        self.settings.volume = self.sound.volume
        self.settings.muted = self.sound.muted
        self.settings.save()
        pygame.quit()

    # ------------------------------------------------------------------ #
    # Overlays
    # ------------------------------------------------------------------ #
    def _draw_cursor(self, screen: pygame.Surface) -> None:
        p = self.pointer
        if p.source != "hand" or not p.visible:
            self._cursor_trail.clear()
            return
        x, y = p.x, p.y
        self._cursor_trail.append((x, y))
        self._cursor_trail = self._cursor_trail[-8:]
        for i, (tx, ty) in enumerate(self._cursor_trail[:-1]):
            a = int(20 + 12 * i)
            dot = pygame.Surface((12, 12), pygame.SRCALPHA)
            pygame.draw.circle(dot, (*Colors.CYAN, a), (6, 6), 3 + i // 3)
            screen.blit(dot, (tx - 6, ty - 6))

        pinching = self.hand.pinching
        color = Colors.PINK if pinching else Colors.CYAN
        radius = 13 if pinching else 20
        halo = pygame.Surface((80, 80), pygame.SRCALPHA)
        pygame.draw.circle(halo, (*color, 50), (40, 40), radius + 10)
        screen.blit(halo, (x - 40, y - 40))
        pygame.draw.circle(screen, color, (int(x), int(y)), radius, 3)
        pygame.draw.circle(screen, Colors.WHITE, (int(x), int(y)), 3 if not pinching else 6)
        if self.hand.hold_progress > 0:
            draw_ring(screen, (x, y), radius + 9, self.hand.hold_progress, Colors.AMBER, 4)
        g = self.hand.gesture
        if g not in (Gesture.NONE, Gesture.POINT):
            draw_text(screen, g.label, (x, y + radius + 16), 14, color, bold=True, anchor="center")

    def _draw_fps(self, screen: pygame.Surface) -> None:
        parts = [f"{self.fps:4.0f} FPS"]
        if self.vision is not None:
            parts.append(f"cam {self.vision.camera_fps:4.1f}")
            parts.append(f"track {self.vision.detect_ms:4.1f}ms")
        if self.hand.present:
            # Live pinch ratio vs. thresholds: the tool for tuning config.py.
            parts.append(f"pinch {self.hand.pinch_ratio:.2f} "
                         f"(on<{VISION.pinch_on_ratio:.2f} off>{VISION.pinch_off_ratio:.2f})")
        draw_text(screen, "  ·  ".join(parts), (self.size[0] - 12, self.size[1] - 8), 12,
                  Colors.TEXT_DIM, mono=True, anchor="bottomright")
