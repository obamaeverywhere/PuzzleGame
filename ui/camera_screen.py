"""Camera screen: live feed, open-palm countdown, capture flash and photo preview."""

from __future__ import annotations

import enum
import math
from datetime import datetime

import numpy as np
import pygame

from camera import frame_processor as fp
from config import CAPTURE_DIR, GESTURES, PHOTO_SIZE, VISION, Colors
from game.game_state import GameState
from ui.base import Screen, draw_camera_view
from ui.theme import draw_panel, draw_ring, draw_text, glow_text
from ui.widgets import status_dot
from vision.gesture_recognizer import Gesture, GestureEvent

VIEW = pygame.Rect(40, 100, 832, 468)        # 16:9 live view
CROP_FRACTION = 0.9


class Phase(enum.Enum):
    LIVE = "live"
    COUNTDOWN = "countdown"
    PREVIEW = "preview"


class CaptureScreen(Screen):
    def enter(self, **kwargs) -> None:
        super().enter()
        self.phase = Phase.LIVE
        self.countdown_left = 0.0
        self.photo: np.ndarray | None = None
        self.photo_path = None
        self.photo_surf: pygame.Surface | None = None
        self._last_beep = 0
        self.message = ""
        self._build()

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        self.buttons.clear()
        side_x, w = 900, 340
        if self.phase == Phase.PREVIEW:
            self.button(pygame.Rect(side_x, 470, w, 64), "ACCEPT & PLAY", self._accept,
                        size=24, hint="ENTER")
            self.button(pygame.Rect(side_x, 548, w, 52), "Retake photo", self._retake,
                        style="ghost", size=20, hint="R")
        else:
            label = "Cancel countdown" if self.phase == Phase.COUNTDOWN else "Capture (no gesture)"
            action = self._cancel if self.phase == Phase.COUNTDOWN else self._begin_countdown
            self.button(pygame.Rect(side_x, 470, w, 52), label, action, style="ghost", size=19,
                        hint="C", enabled=self.app.camera_ready() or self.phase == Phase.COUNTDOWN)
            self.button(pygame.Rect(side_x, 534, w, 52), "Use test image", self._use_test_image,
                        style="ghost", size=19, hint="T")
        self.button(pygame.Rect(side_x, 640, w, 52), "Back to menu", self.on_escape,
                    style="danger", size=19, hint="ESC")

    def _begin_countdown(self) -> None:
        if self.phase != Phase.LIVE or not self.app.camera_ready():
            return
        self.phase = Phase.COUNTDOWN
        self.countdown_left = GESTURES.countdown_s
        self._last_beep = math.ceil(self.countdown_left) + 1
        self._build()

    def _cancel(self) -> None:
        self.phase = Phase.LIVE
        self._build()

    def _capture(self) -> None:
        frame = self.app.camera.snapshot_full()
        if frame is None:
            self.message = "No camera frame available — try again"
            self._cancel()
            return
        self.app.sound.play("shutter")
        self.app.flash()
        self._set_photo(fp.crop_photo(frame, PHOTO_SIZE, CROP_FRACTION), save=True)

    def _use_test_image(self) -> None:
        self.app.sound.play("shutter")
        self.app.flash((180, 200, 255))
        self._set_photo(fp.test_pattern(PHOTO_SIZE), save=False)

    def _set_photo(self, photo: np.ndarray, save: bool) -> None:
        self.photo = photo
        self.photo_path = None
        if save:
            path = CAPTURE_DIR / f"photo_{datetime.now():%Y%m%d_%H%M%S}.jpg"
            if fp.save_photo(photo, path):
                self.photo_path = path
        surf = pygame.image.frombuffer(photo.tobytes(), photo.shape[1::-1], "RGB")
        self.photo_surf = pygame.transform.smoothscale(surf, (468, 468))
        self.phase = Phase.PREVIEW
        self._preview_t = 0.0
        self._build()

    def _accept(self) -> None:
        if self.photo is not None:
            self.app.start_game(self.photo, self.photo_path)

    def _retake(self) -> None:
        self.photo = None
        self.phase = Phase.LIVE
        self._build()

    # ------------------------------------------------------------------ #
    def on_escape(self) -> None:
        self.app.switch(GameState.MENU)

    def on_key(self, key: int) -> None:
        if key == pygame.K_c:
            self._begin_countdown() if self.phase == Phase.LIVE else self._cancel()
        elif key == pygame.K_t and self.phase != Phase.COUNTDOWN:
            self._use_test_image()
        elif key in (pygame.K_RETURN, pygame.K_SPACE) and self.phase == Phase.PREVIEW:
            self._accept()
        elif key == pygame.K_r and self.phase == Phase.PREVIEW:
            self._retake()

    def on_gesture(self, event: GestureEvent) -> bool:
        g = event.gesture
        if self.phase == Phase.LIVE and g == Gesture.OPEN_PALM:
            self._begin_countdown()
            return True
        if self.phase == Phase.COUNTDOWN and g == Gesture.FIST:
            self._cancel()
            return True
        if self.phase == Phase.PREVIEW:
            if g == Gesture.THUMBS_UP:
                self.app.celebrate()
                self._accept()
                return True
            if g == Gesture.FIST:
                self._retake()
                return True
        return False

    def update(self, dt: float) -> None:
        super().update(dt)
        if self.phase == Phase.COUNTDOWN:
            if not self.app.camera_ready():
                self._cancel()
                return
            self.countdown_left -= dt
            sec = math.ceil(self.countdown_left)
            if sec < self._last_beep and sec > 0:
                self._last_beep = sec
                self.app.sound.play("beep")
            if self.countdown_left <= 0:
                self._capture()
        elif self.phase == Phase.PREVIEW:
            self._preview_t += dt
        # Keep the manual-capture button state in sync with the camera.
        if self.phase == Phase.LIVE and self.buttons.buttons:
            self.buttons.buttons[0].enabled = self.app.camera_ready()

    # ------------------------------------------------------------------ #
    def draw(self, screen: pygame.Surface) -> None:
        title = "SMILE!" if self.phase == Phase.COUNTDOWN else (
            "LOOKING GOOD?" if self.phase == Phase.PREVIEW else "TAKE YOUR PHOTO")
        screen.blit(glow_text(title, 40, Colors.WHITE, Colors.CYAN, spacing=4), (20, 18))
        draw_panel(screen, VIEW.inflate(16, 16), glow=(*Colors.BLUE, 40))
        if self.phase == Phase.PREVIEW:
            self._draw_preview(screen)
        else:
            self._draw_live(screen)
        self._draw_sidebar(screen)
        self.buttons.draw(screen)

    def _crop_rect(self) -> pygame.Rect:
        side = int(VIEW.h * CROP_FRACTION)
        r = pygame.Rect(0, 0, side, side)
        r.center = VIEW.center
        return r

    def _draw_live(self, screen: pygame.Surface) -> None:
        ok = draw_camera_view(self.app, screen, VIEW)
        if not ok:
            pygame.draw.rect(screen, (4, 6, 14), VIEW, border_radius=8)
            st = self.app.camera.status
            msg = st.label if self.app.use_camera else "Camera disabled (mouse mode)"
            draw_text(screen, msg, (VIEW.centerx, VIEW.centery - 16), 26, Colors.TEXT, bold=True, anchor="center")
            draw_text(screen, "Use the test image to play without a camera", (VIEW.centerx, VIEW.centery + 20),
                      18, Colors.TEXT_DIM, anchor="center")
            return
        # Dim outside the square crop region and frame it
        crop = self._crop_rect()
        veil = pygame.Surface(VIEW.size, pygame.SRCALPHA)
        veil.fill((0, 0, 0, 120))
        veil.fill((0, 0, 0, 0), crop.move(-VIEW.x, -VIEW.y))
        screen.blit(veil, VIEW)
        col = Colors.PINK if self.phase == Phase.COUNTDOWN else Colors.CYAN
        L = 36
        for cx, cy, dx, dy in [(crop.left, crop.top, 1, 1), (crop.right, crop.top, -1, 1),
                               (crop.left, crop.bottom, 1, -1), (crop.right, crop.bottom, -1, -1)]:
            pygame.draw.line(screen, col, (cx, cy), (cx + dx * L, cy), 4)
            pygame.draw.line(screen, col, (cx, cy), (cx, cy + dy * L), 4)

        if self.phase == Phase.COUNTDOWN:
            sec = max(1, math.ceil(self.countdown_left))
            frac = self.countdown_left - (sec - 1)
            scale = 0.75 + 0.25 * frac
            num = glow_text(str(sec), 160, Colors.WHITE, Colors.PINK)
            num = pygame.transform.smoothscale_by(num, scale)
            screen.blit(num, num.get_rect(center=crop.center))
            draw_ring(screen, crop.center, 110, 1 - self.countdown_left / GESTURES.countdown_s,
                      Colors.PINK, 6)
        elif self.app.hand.gesture == Gesture.OPEN_PALM and self.app.hand.hold_progress > 0:
            # Capture indicator while the open palm is being held
            draw_ring(screen, crop.center, 90, self.app.hand.hold_progress, Colors.CYAN, 8)
            draw_text(screen, "Hold…", crop.center, 30, Colors.WHITE, bold=True, anchor="center")

        frame = self.app.vision
        if frame is not None and frame.brightness < VISION.dark_threshold:
            bar = pygame.Rect(VIEW.x, VIEW.bottom - 44, VIEW.w, 44)
            s = pygame.Surface(bar.size, pygame.SRCALPHA)
            s.fill((120, 60, 0, 180))
            screen.blit(s, bar)
            draw_text(screen, "Image is very dark — open the camera shutter or add light",
                      bar.center, 18, Colors.WHITE, bold=True, anchor="center")

    def _draw_preview(self, screen: pygame.Surface) -> None:
        pygame.draw.rect(screen, (4, 6, 14), VIEW, border_radius=8)
        if self.photo_surf is None:
            return
        t = min(1.0, self._preview_t / 0.35)
        size = int(468 * (0.85 + 0.15 * t))
        img = pygame.transform.smoothscale(self.photo_surf, (size, size)) if size != 468 else self.photo_surf
        rect = img.get_rect(center=VIEW.center)
        screen.blit(img, rect)
        pygame.draw.rect(screen, Colors.CYAN, rect.inflate(6, 6), 2, border_radius=6)
        where = f"Saved to {self.photo_path}" if self.photo_path else "Test image (not saved)"
        draw_text(screen, where, (VIEW.centerx, VIEW.bottom + 22), 13, Colors.TEXT_DIM, anchor="center")

    def _draw_sidebar(self, screen: pygame.Surface) -> None:
        app = self.app
        panel = pygame.Rect(900, 100, 340, 350)
        draw_panel(screen, panel)
        x, y = panel.x + 20, panel.y + 18
        cam_ok = app.camera_ready()
        status_dot(screen, (x + 6, y + 10), Colors.GREEN if cam_ok else Colors.RED, self.t)
        draw_text(screen, app.camera.status.label if app.use_camera else "Camera disabled",
                  (x + 22, y + 10), 17, Colors.TEXT, bold=True, anchor="midleft")
        y += 34
        detected = app.hand.detected
        status_dot(screen, (x + 6, y + 10), Colors.GREEN if detected else Colors.AMBER, self.t + 1)
        draw_text(screen, "Hand detected" if detected else "No hand detected", (x + 22, y + 10),
                  17, Colors.TEXT, bold=True, anchor="midleft")
        y += 34
        if app.vision is not None:
            draw_text(screen, f"Camera {app.vision.camera_fps:4.1f} FPS · tracking {app.vision.detect_ms:4.1f} ms",
                      (x, y), 14, Colors.TEXT_DIM, mono=True)
        y += 22
        draw_text(screen, f"Gesture: {app.hand.gesture.label}", (x, y), 16, Colors.CYAN, bold=True)
        y += 40
        if self.phase == Phase.PREVIEW:
            lines = [("Thumbs up", "accept & play"), ("Fist (hold)", "retake"),
                     ("Pinch", "press a button")]
        elif self.phase == Phase.COUNTDOWN:
            lines = [("Get ready!", "pose inside the frame"), ("Fist (hold)", "cancel")]
        else:
            lines = [("Open palm", "spread fingers & hold"),
                     ("Frame", "only the square is kept"),
                     ("Pinch", "press a button")]
        for a, b in lines:
            draw_text(screen, a, (x, y), 16, Colors.TEXT, bold=True)
            draw_text(screen, b, (x + 120, y), 16, Colors.TEXT_DIM)
            y += 28
        if self.message:
            draw_text(screen, self.message, (x, panel.bottom - 30), 14, Colors.AMBER)
