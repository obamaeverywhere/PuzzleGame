"""Start screen: title, start, difficulty & mode selection, camera status."""

from __future__ import annotations

import math

import pygame

from camera.camera_manager import CameraStatus
from config import DIFFICULTIES, VISION, Colors
from game.game_state import GameState
from game.statistics import format_time
from ui.base import Screen, draw_camera_view
from ui.theme import draw_panel, draw_text, glow_text
from ui.widgets import status_dot

GESTURE_HELP = [
    ("Open palm", "Start the photo countdown"),
    ("Pinch", "Grab, drag & drop tiles · press buttons"),
    ("Fist (hold)", "Pause · again while paused: restart"),
    ("Two fingers", "Toggle the reference hint"),
    ("Thumbs up", "Celebrate / accept photo"),
]


class MainMenu(Screen):
    def enter(self, **kwargs) -> None:
        super().enter()
        self._build()

    def _build(self) -> None:
        self.buttons.clear()
        s = self.app.settings
        x, w = 120, 420
        self.button(pygame.Rect(x, 300, w, 72), "START GAME", self._start, size=30)

        cw = (w - 3 * 8) // 4
        for i, d in enumerate(DIFFICULTIES):
            self.button(pygame.Rect(x + i * (cw + 8), 430, cw, 46), d.label,
                        lambda d=d: self._set_difficulty(d.key), style="ghost", size=18,
                        selected=s.difficulty == d.key)
        mw = (w - 8) // 2
        self.button(pygame.Rect(x, 524, mw, 46), "Classic tiles", lambda: self._set_jigsaw(False),
                    style="ghost", size=18, selected=not s.jigsaw)
        self.button(pygame.Rect(x + mw + 8, 524, mw, 46), "Jigsaw", lambda: self._set_jigsaw(True),
                    style="ghost", size=18, selected=s.jigsaw)
        self.button(pygame.Rect(x, 610, mw, 52), "Settings",
                    lambda: self.app.switch(GameState.SETTINGS), style="ghost", size=20)
        self.button(pygame.Rect(x + mw + 8, 610, mw, 52), "Exit", self.app.quit, style="danger",
                    size=20, hint="ESC")

    def _start(self) -> None:
        self.app.switch(GameState.CAPTURE)

    def _set_difficulty(self, key: str) -> None:
        self.app.settings.difficulty = key
        self.app.settings.save()
        self._build()

    def _set_jigsaw(self, on: bool) -> None:
        self.app.settings.jigsaw = on
        self.app.settings.save()
        self._build()

    def on_escape(self) -> None:
        self.app.quit()

    def on_key(self, key: int) -> None:
        if key in (pygame.K_RETURN, pygame.K_SPACE):
            self._start()

    # ------------------------------------------------------------------ #
    def draw(self, screen: pygame.Surface) -> None:
        app = self.app
        # Title with a gentle float
        title = glow_text("GESTURE PUZZLE", 64, Colors.WHITE, Colors.CYAN, spacing=6)
        ty = 120 + 4 * math.sin(self.t * 1.6)
        screen.blit(title, title.get_rect(midleft=(120 - 32, ty)))
        draw_text(screen, "YOUR HANDS. YOUR PHOTO. YOUR PUZZLE.", (122, ty + 52), 20,
                  Colors.PURPLE, bold=True, spacing=3)
        draw_text(screen, "Difficulty", (122, 400), 16, Colors.TEXT_DIM, bold=True)
        draw_text(screen, "Puzzle style", (122, 494), 16, Colors.TEXT_DIM, bold=True)
        d = app.settings.difficulty_preset
        best = app.stats_store.best_time(d.key, app.settings.jigsaw)
        hints = "unlimited hints" if d.hint_limit is None else (
            "no hints" if d.hint_limit == 0 else f"{d.hint_limit} hints")
        info = f"{d.grid}×{d.grid} · {d.grid * d.grid} pieces · {hints}"
        if best is not None:
            info += f" · best {format_time(best)}"
        draw_text(screen, info, (540, 400), 14, Colors.TEXT_DIM, anchor="topright")
        self.buttons.draw(screen)

        # Right column: live camera card + gesture guide
        card = pygame.Rect(640, 220, 560, 480)
        draw_panel(screen, card, glow=(*Colors.PURPLE, 40))
        view = pygame.Rect(card.x + 20, card.y + 20, 520, 292)
        pygame.draw.rect(screen, (0, 0, 0), view, border_radius=10)
        if not draw_camera_view(app, screen, view):
            msg = app.camera.status.label if app.use_camera else "Mouse mode (camera disabled)"
            draw_text(screen, msg, view.center, 20, Colors.TEXT_DIM, anchor="center")
        pygame.draw.rect(screen, Colors.PANEL_BORDER, view, 1, border_radius=10)

        status, color = self._camera_status()
        status_dot(screen, (card.x + 32, card.y + 336), color, self.t)
        draw_text(screen, status, (card.x + 48, card.y + 336), 18, Colors.TEXT, bold=True, anchor="midleft")
        y = card.y + 362
        for name, desc in GESTURE_HELP:
            draw_text(screen, name, (card.x + 24, y), 15, Colors.CYAN, bold=True)
            draw_text(screen, desc, (card.x + 160, y), 15, Colors.TEXT_DIM)
            y += 22
        draw_text(screen, "Pinch a button to press it · mouse works too",
                  (120, 700), 14, Colors.TEXT_DIM)

    def _camera_status(self) -> tuple[str, tuple]:
        app = self.app
        if not app.use_camera:
            return "Camera disabled (--mouse)", Colors.AMBER
        st = app.camera.status
        if st != CameraStatus.RUNNING:
            return st.label, Colors.RED if st in (CameraStatus.NOT_FOUND, CameraStatus.ERROR) else Colors.AMBER
        if app.camera.error_message:
            return "Camera ready · hand tracking unavailable", Colors.AMBER
        if app.vision is not None and app.vision.brightness < VISION.dark_threshold:
            return "Camera very dark — lens covered?", Colors.AMBER
        if app.hand.detected:
            return "Camera ready · hand detected", Colors.GREEN
        return "Camera ready · show your hand", Colors.CYAN
