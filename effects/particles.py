"""Lightweight particle systems: ambient background motes and confetti bursts."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from config import Colors

PALETTE = [Colors.CYAN, Colors.BLUE, Colors.PURPLE, Colors.PINK, Colors.GREEN, Colors.AMBER]


def additive_dot(color, radius: int, intensity: float) -> pygame.Surface:
    """Soft glowing dot for additive blending (pre-multiplied, black = transparent)."""
    size = radius * 4
    surf = pygame.Surface((size, size))
    surf.fill((0, 0, 0))
    c = size // 2
    for i in range(4, 0, -1):  # concentric halo, brighter toward the centre
        k = intensity * (0.10 + 0.12 * (4 - i))
        pygame.draw.circle(surf, tuple(int(ch * k) for ch in color), (c, c), radius * i // 2 + 1)
    pygame.draw.circle(surf, tuple(int(ch * intensity) for ch in color), (c, c), max(1, radius // 2))
    return surf


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color: tuple[int, int, int]
    gravity: float = 0.0
    spin: float = 0.0
    angle: float = 0.0
    shape: str = "dot"   # "dot" or "rect"


class ParticleSystem:
    """Fixed-cap particle pool (oldest are dropped first) for stable FPS."""

    def __init__(self, cap: int = 900):
        self.cap = cap
        self.particles: list[Particle] = []
        self._glow_cache: dict[tuple, pygame.Surface] = {}

    def _add(self, p: Particle) -> None:
        if len(self.particles) >= self.cap:
            self.particles.pop(0)
        self.particles.append(p)

    def burst(self, x: float, y: float, n: int = 30, speed: float = 260,
              colors=None, gravity: float = 420, life: float = 1.1, shape: str = "dot") -> None:
        colors = colors or PALETTE
        for _ in range(n):
            a = random.uniform(0, math.tau)
            s = random.uniform(0.3, 1.0) * speed
            self._add(Particle(
                x, y, math.cos(a) * s, math.sin(a) * s - speed * 0.3,
                life=random.uniform(0.6, 1.0) * life, max_life=life,
                size=random.uniform(2.5, 5.5), color=random.choice(colors),
                gravity=gravity, spin=random.uniform(-8, 8), shape=shape,
            ))

    def confetti(self, width: int, n: int = 140) -> None:
        for _ in range(n):
            self._add(Particle(
                random.uniform(0, width), random.uniform(-200, -10),
                random.uniform(-60, 60), random.uniform(120, 320),
                life=random.uniform(2.5, 4.0), max_life=4.0,
                size=random.uniform(4, 9), color=random.choice(PALETTE),
                gravity=60, spin=random.uniform(-10, 10), shape="rect",
            ))

    def update(self, dt: float) -> None:
        alive = []
        for p in self.particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.vy += p.gravity * dt
            p.vx *= 1.0 - 0.6 * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.angle += p.spin * dt
            alive.append(p)
        self.particles = alive

    def _glow(self, color, radius: int, level: int) -> pygame.Surface:
        """Additive glow sprite. BLEND_ADD ignores alpha, so colours are
        pre-multiplied on black; ``level`` (0..8) is a quantised fade."""
        key = (color, radius, level)
        surf = self._glow_cache.get(key)
        if surf is None:
            surf = additive_dot(color, radius, level / 8)
            self._glow_cache[key] = surf
        return surf

    def draw(self, screen: pygame.Surface) -> None:
        for p in self.particles:
            fade = max(0.0, min(1.0, p.life / (p.max_life * 0.5)))
            if p.shape == "rect":
                w = p.size * abs(math.cos(p.angle)) + 1
                rect = pygame.Rect(0, 0, int(w), int(p.size * 0.6) + 1)
                rect.center = (int(p.x), int(p.y))
                c = tuple(int(ch * (0.5 + 0.5 * fade)) for ch in p.color)
                pygame.draw.rect(screen, c, rect)
            else:
                level = int(round(fade * 8))
                if level == 0:
                    continue
                g = self._glow(p.color, max(2, int(p.size)), level)
                screen.blit(g, (p.x - g.get_width() / 2, p.y - g.get_height() / 2),
                            special_flags=pygame.BLEND_ADD)


class AmbientField:
    """Slow drifting motes for the futuristic background."""

    def __init__(self, width: int, height: int, n: int = 55):
        self.w, self.h = width, height
        self.motes = [
            [random.uniform(0, width), random.uniform(0, height),
             random.uniform(-8, 8), random.uniform(-14, -4),
             random.uniform(1.0, 2.6), random.choice(PALETTE[:3]), random.uniform(0, math.tau)]
            for _ in range(n)
        ]
        self._dot_cache: dict = {}

    def update(self, dt: float) -> None:
        for m in self.motes:
            m[0] += m[2] * dt
            m[1] += m[3] * dt
            m[6] += dt
            if m[1] < -10:
                m[1] = self.h + 10
                m[0] = random.uniform(0, self.w)
            m[0] %= self.w

    def draw(self, screen: pygame.Surface) -> None:
        for x, y, _vx, _vy, r, color, phase in self.motes:
            level = 3 + int(round(2 * (1 + math.sin(phase * 1.3))))   # 3..7 of 8: twinkle
            key = (color, int(r * 2), level)
            dot = self._dot_cache.get(key)
            if dot is None:
                dot = additive_dot(color, int(r * 2) + 1, level / 8 * 0.6)
                self._dot_cache[key] = dot
            screen.blit(dot, (x - dot.get_width() / 2, y - dot.get_height() / 2),
                        special_flags=pygame.BLEND_ADD)
