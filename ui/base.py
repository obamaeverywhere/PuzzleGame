"""Screen base class and shared drawing helpers for camera views."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from config import Colors
from vision.coordinate_mapper import CoordinateMapper
from vision.gesture_recognizer import GestureEvent
from vision.landmarks import HAND_CONNECTIONS
from ui.widgets import ButtonGroup

if TYPE_CHECKING:
    from game.game_controller import App


class Screen:
    """A full-window scene. Subclasses override the hooks they need."""

    def __init__(self, app: "App"):
        self.app = app
        self.buttons = ButtonGroup()
        self.t = 0.0

    def enter(self, **kwargs) -> None:
        self.t = 0.0

    def exit(self) -> None:
        pass

    def on_key(self, key: int) -> None:
        pass

    def on_escape(self) -> None:
        pass

    def on_gesture(self, event: GestureEvent) -> bool:
        """Return True if the screen consumed the gesture."""
        return False

    def update(self, dt: float) -> None:
        self.t += dt
        self.buttons.update(self.app.pointer, dt)

    def draw(self, screen: pygame.Surface) -> None:
        pass

    # ------------------------------------------------------------------ #
    def button(self, *args, **kwargs):
        from ui.widgets import Button
        b = Button(*args, **kwargs)
        b.sound = self.app.sound
        return self.buttons.add(b)


def draw_camera_view(app: "App", screen: pygame.Surface, rect: pygame.Rect,
                     landmarks: bool = True, active_region: bool = False) -> bool:
    """Blit the live mirrored camera feed into ``rect`` (+ landmarks). False if no feed."""
    surf = app.camera_surface(rect.size)
    if surf is None:
        return False
    screen.blit(surf, rect)
    frame = app.vision
    if active_region:
        x, y, w, h = app.mapper.active_region()
        r = pygame.Rect(rect.x + x * rect.w, rect.y + y * rect.h, w * rect.w, h * rect.h)
        _dashed_rect(screen, r, (*Colors.CYAN, 120))
    if landmarks and frame is not None and app.settings.show_landmarks:
        for i, hand in enumerate(frame.hands):
            primary = i == app.hand.primary
            col = Colors.CYAN if primary else Colors.PURPLE
            pts = [CoordinateMapper.to_rect(float(lm[0]), float(lm[1]), (rect.x, rect.y, rect.w, rect.h))
                   for lm in hand.landmarks]
            for a, b in HAND_CONNECTIONS:
                pygame.draw.aaline(screen, col, pts[a], pts[b])
            for j, p in enumerate(pts):
                rad = 5 if j in (4, 8) else 3
                pygame.draw.circle(screen, Colors.WHITE if j in (4, 8) else col,
                                   (int(p[0]), int(p[1])), rad)
            if primary and app.hand.pinching:
                mid = ((pts[4][0] + pts[8][0]) / 2, (pts[4][1] + pts[8][1]) / 2)
                pygame.draw.circle(screen, Colors.PINK, (int(mid[0]), int(mid[1])), 9, 2)
    return True


def _dashed_rect(screen: pygame.Surface, r: pygame.Rect, color, dash: int = 10) -> None:
    surf = pygame.Surface(r.size, pygame.SRCALPHA)
    w, h = r.size
    for x in range(0, w, dash * 2):
        pygame.draw.line(surf, color, (x, 0), (min(x + dash, w), 0), 2)
        pygame.draw.line(surf, color, (x, h - 2), (min(x + dash, w), h - 2), 2)
    for y in range(0, h, dash * 2):
        pygame.draw.line(surf, color, (0, y), (0, min(y + dash, h)), 2)
        pygame.draw.line(surf, color, (w - 2, y), (w - 2, min(y + dash, h)), 2)
    screen.blit(surf, r)
