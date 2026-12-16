"""Settings: visual toggles, puzzle rules, audio and camera options (persisted)."""

from __future__ import annotations

import pygame

from config import DIFFICULTIES, LOCK_MODES, PLACEMENT_MODES, Colors
from game.game_state import GameState
from ui.base import Screen
from ui.theme import draw_panel, draw_text, glow_text

PANEL = pygame.Rect(140, 110, 1000, 500)
ROW_H = 58


class SettingsScreen(Screen):
    def enter(self, **kwargs) -> None:
        super().enter()
        self._build()

    def _rows(self) -> list[tuple[str, str, list[tuple[str, callable, bool]]]]:
        s = self.app.settings
        snd = self.app.sound

        def setter(attr, value, camera=False):
            def f():
                setattr(s, attr, value)
                if attr == "muted":
                    snd.muted = value
                s.save()
                if camera:
                    self.app.apply_camera_settings()
                self._build()
            return f

        def volume(delta):
            def f():
                snd.set_volume(round(snd.volume + delta, 2))
                s.volume = snd.volume
                s.save()
                snd.play("beep")
                self._build()
            return f

        cams = [("Auto", -1), ("0", 0), ("1", 1), ("2", 2), ("3", 3)]
        return [
            ("Hand landmarks", "Draw the 21-point skeleton on camera views (L)",
             [("On", setter("show_landmarks", True), s.show_landmarks),
              ("Off", setter("show_landmarks", False), not s.show_landmarks)]),
            ("Performance overlay", "Render / camera FPS and tracking time (F3)",
             [("On", setter("show_fps", True), s.show_fps),
              ("Off", setter("show_fps", False), not s.show_fps)]),
            ("Lock correct pieces", "Auto follows the difficulty preset",
             [(m.capitalize(), setter("lock_mode", m), s.lock_mode == m) for m in LOCK_MODES]),
            ("Wrong drop", "Swap the tiles, or bounce back to where it came from",
             [("Swap" if m == "swap" else "Bounce back", setter("placement_mode", m), s.placement_mode == m)
              for m in PLACEMENT_MODES]),
            ("Sound", f"Volume {int(snd.volume * 100)}%  (M toggles mute)",
             [("On", setter("muted", False), not s.muted), ("Off", setter("muted", True), s.muted),
              ("−", volume(-0.1), False), ("+", volume(0.1), False)]),
            ("Camera device", "Auto probes /dev/video0-5; pick one if the wrong camera opens",
             [(lbl, setter("camera_index", idx, camera=True), s.camera_index == idx) for lbl, idx in cams]),
            ("Low-light FPS boost", "Stops UVC auto-exposure from dropping to ~10 FPS in dim rooms "
             "(needs v4l2-ctl; image gets darker)",
             [("On", setter("lowlight_fps_boost", True, camera=True), s.lowlight_fps_boost),
              ("Off", setter("lowlight_fps_boost", False, camera=True), not s.lowlight_fps_boost)]),
        ]

    def _build(self) -> None:
        self.buttons.clear()
        self.rows = self._rows()
        for i, (_label, _desc, options) in enumerate(self.rows):
            y = PANEL.y + 70 + i * ROW_H
            x = PANEL.right - 24
            for text, action, selected in reversed(options):
                w = max(64, 22 + 11 * len(text))
                x -= w
                self.button(pygame.Rect(x, y, w, 42), text, action, style="ghost", size=17,
                            selected=selected)
                x -= 8
        self.button(pygame.Rect(PANEL.x, PANEL.bottom + 20, 220, 52), "Back",
                    self.on_escape, style="primary", size=20, hint="ESC")

    def on_escape(self) -> None:
        self.app.switch(GameState.MENU)

    def draw(self, screen: pygame.Surface) -> None:
        screen.blit(glow_text("SETTINGS", 44, Colors.WHITE, Colors.CYAN, spacing=6), (PANEL.x - 20, 26))
        draw_panel(screen, PANEL)
        draw_text(screen, "Changes are saved automatically", (PANEL.x + 24, PANEL.y + 24), 15, Colors.TEXT_DIM)
        for i, (label, desc, _opts) in enumerate(self.rows):
            y = PANEL.y + 70 + i * ROW_H
            draw_text(screen, label, (PANEL.x + 24, y + 2), 19, Colors.TEXT, bold=True)
            draw_text(screen, desc, (PANEL.x + 24, y + 26), 13, Colors.TEXT_DIM)
            if i:
                pygame.draw.line(screen, (255, 255, 255, 20), (PANEL.x + 20, y - 8), (PANEL.right - 20, y - 8))
        # Difficulty reference
        y = PANEL.bottom + 24
        txt = "  ·  ".join(
            f"{d.label}: {d.grid}×{d.grid}, snap {int(d.snap_tolerance * 100)}%, "
            f"{'lock' if d.lock_correct else 'no lock'}, "
            f"{'unlimited' if d.hint_limit is None else d.hint_limit} hints"
            for d in DIFFICULTIES)
        draw_text(screen, "Difficulty presets", (PANEL.x + 240, y - 2), 13, Colors.TEXT, bold=True)
        draw_text(screen, txt, (PANEL.x + 240, y + 18), 12, Colors.TEXT_DIM)
        self.buttons.draw(screen)
