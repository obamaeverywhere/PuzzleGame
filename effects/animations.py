"""Easing, tweens and short-lived visual effects (flashes, floating text, pulses)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pygame


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def ease_in_out_sine(t: float) -> float:
    return -(math.cos(math.pi * max(0.0, min(1.0, t))) - 1) / 2


@dataclass
class Tween:
    duration: float
    t: float = 0.0
    ease: callable = ease_out_cubic

    def update(self, dt: float) -> None:
        self.t = min(self.duration, self.t + dt)

    @property
    def value(self) -> float:
        return self.ease(self.t / self.duration) if self.duration > 0 else 1.0

    @property
    def done(self) -> bool:
        return self.t >= self.duration


@dataclass
class Effect:
    """Base class for timed overlays."""

    duration: float
    age: float = 0.0

    @property
    def progress(self) -> float:
        return min(1.0, self.age / self.duration)

    @property
    def alive(self) -> bool:
        return self.age < self.duration

    def update(self, dt: float) -> None:
        self.age += dt

    def draw(self, screen: pygame.Surface) -> None:  # pragma: no cover - visual
        pass


@dataclass
class ScreenFlash(Effect):
    color: tuple[int, int, int] = (255, 255, 255)
    _surf: pygame.Surface | None = None

    def draw(self, screen: pygame.Surface) -> None:
        if self._surf is None or self._surf.get_size() != screen.get_size():
            self._surf = pygame.Surface(screen.get_size())
            self._surf.fill(self.color)
        self._surf.set_alpha(int(255 * (1 - ease_out_cubic(self.progress))))
        screen.blit(self._surf, (0, 0))


@dataclass
class FloatingText(Effect):
    text: str = ""
    pos: tuple[float, float] = (0, 0)
    color: tuple[int, int, int] = (255, 255, 255)
    font: pygame.font.Font | None = None
    rise: float = 40.0
    _img: pygame.Surface | None = None

    def draw(self, screen: pygame.Surface) -> None:
        if self.font is None:
            return
        if self._img is None:
            self._img = self.font.render(self.text, True, self.color)
        p = self.progress
        scale = 0.7 + 0.3 * ease_out_back(min(1.0, p * 3))
        img = pygame.transform.smoothscale_by(self._img, scale) if scale != 1 else self._img
        img.set_alpha(int(255 * (1 - max(0.0, p - 0.6) / 0.4)))
        x, y = self.pos
        screen.blit(img, img.get_rect(center=(x, y - self.rise * ease_out_cubic(p))))


@dataclass
class RectPulse(Effect):
    """Expanding glowing outline around a rect (tile placed / error)."""

    rect: pygame.Rect = field(default_factory=lambda: pygame.Rect(0, 0, 0, 0))
    color: tuple[int, int, int] = (60, 240, 150)
    fill: bool = True

    def draw(self, screen: pygame.Surface) -> None:
        p = ease_out_cubic(self.progress)
        grow = int(16 * p)
        r = self.rect.inflate(grow, grow)
        alpha = int(220 * (1 - p))
        surf = pygame.Surface(r.size, pygame.SRCALPHA)
        if self.fill:
            surf.fill((*self.color, alpha // 3))
        pygame.draw.rect(surf, (*self.color, alpha), surf.get_rect(), width=3, border_radius=8)
        screen.blit(surf, r.topleft)


@dataclass
class Shake:
    """Horizontal shake offset for incorrect-placement feedback."""

    duration: float = 0.35
    amplitude: float = 8.0
    age: float = 0.0

    def update(self, dt: float) -> None:
        self.age += dt

    @property
    def alive(self) -> bool:
        return self.age < self.duration

    @property
    def offset(self) -> float:
        if not self.alive:
            return 0.0
        decay = 1 - self.age / self.duration
        return math.sin(self.age * 60) * self.amplitude * decay


class EffectLayer:
    def __init__(self) -> None:
        self.effects: list[Effect] = []

    def add(self, effect: Effect) -> None:
        self.effects.append(effect)

    def update(self, dt: float) -> None:
        for e in self.effects:
            e.update(dt)
        self.effects = [e for e in self.effects if e.alive]

    def draw(self, screen: pygame.Surface) -> None:
        for e in self.effects:
            e.draw(screen)

    def clear(self) -> None:
        self.effects.clear()
