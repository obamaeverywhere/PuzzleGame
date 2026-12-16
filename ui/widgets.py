"""Reusable, pointer-driven UI widgets (work with both pinch and mouse).

A widget is "clicked" on a pointer press edge inside it: pinching is the
hand equivalent of a mouse press, and press-to-activate is more robust than
release-to-activate because the cursor can drift while the fingers open.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import pygame

from config import Colors, Spacing
from game.interaction_manager import Pointer
from ui.theme import draw_panel, draw_text, lerp_color


@dataclass
class Button:
    rect: pygame.Rect
    text: str
    on_click: Callable[[], None]
    style: str = "primary"          # primary | ghost | danger
    size: int = 22
    enabled: bool = True
    selected: bool = False          # for segmented / chip buttons
    hint: str = ""                  # tiny caption (e.g. keyboard shortcut)
    hovered: bool = False
    _hover_t: float = 0.0
    _press_t: float = 0.0
    sound: object = None            # SoundManager, injected by the screen

    def update(self, pointer: Pointer, dt: float) -> bool:
        """Returns True if clicked this frame."""
        was = self.hovered
        self.hovered = self.enabled and pointer.visible and self.rect.collidepoint(pointer.x, pointer.y)
        if self.hovered and not was and self.sound:
            self.sound.play("hover")
        target = 1.0 if self.hovered else 0.0
        self._hover_t += (target - self._hover_t) * min(1.0, dt * 14)
        self._press_t = max(0.0, self._press_t - dt * 4)
        if self.hovered and pointer.just_pressed:
            self._press_t = 1.0
            if self.sound:
                self.sound.play("click")
            self.on_click()
            return True
        return False

    def draw(self, screen: pygame.Surface) -> None:
        h = self._hover_t
        if self.style == "primary":
            base, accent = Colors.BLUE, Colors.CYAN
        elif self.style == "danger":
            base, accent = Colors.RED, Colors.PINK
        else:
            base, accent = Colors.PURPLE, Colors.CYAN
        active = self.selected or h > 0.05
        if self.style == "ghost" and not self.selected:
            fill = (255, 255, 255, int(14 + 26 * h))
        else:
            c = lerp_color(base, accent, h * 0.6)
            fill = (*c, int((90 if self.style != "ghost" else 70) + 70 * h))
        border = (*lerp_color(Colors.PANEL_BORDER[:3], accent, max(h, 1.0 if self.selected else 0)),
                  int(90 + 165 * max(h, 1.0 if self.selected else 0)))
        glow = (*accent, int(110 * h)) if active and h > 0.05 else None
        r = self.rect.inflate(int(-4 * self._press_t), int(-4 * self._press_t))
        draw_panel(screen, r, Spacing.RADIUS_S, fill=fill, border=border, glow=glow)
        color = Colors.TEXT if self.enabled else Colors.TEXT_DIM
        draw_text(screen, self.text, r.center, self.size, color, bold=True, anchor="center")
        if self.hint:
            draw_text(screen, self.hint, (r.right - 8, r.bottom - 4), 12, Colors.TEXT_DIM,
                      mono=True, anchor="bottomright")
        if not self.enabled:
            veil = pygame.Surface(r.size, pygame.SRCALPHA)
            veil.fill((0, 0, 0, 90))
            screen.blit(veil, r)


@dataclass
class ButtonGroup:
    buttons: list[Button] = field(default_factory=list)

    def add(self, button: Button) -> Button:
        self.buttons.append(button)
        return button

    def update(self, pointer: Pointer, dt: float) -> None:
        for b in list(self.buttons):
            if b.update(pointer, dt):
                break  # one press activates one button

    def draw(self, screen: pygame.Surface) -> None:
        for b in self.buttons:
            b.draw(screen)

    def clear(self) -> None:
        self.buttons.clear()


def status_dot(screen: pygame.Surface, center, color, t: float) -> None:
    import math
    pulse = 0.5 + 0.5 * math.sin(t * 4)
    halo = pygame.Surface((28, 28), pygame.SRCALPHA)
    pygame.draw.circle(halo, (*color, int(40 + 50 * pulse)), (14, 14), 12)
    screen.blit(halo, (center[0] - 14, center[1] - 14))
    pygame.draw.circle(screen, color, center, 5)
