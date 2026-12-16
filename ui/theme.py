"""Design system: fonts, text rendering, glass panels, glow, backgrounds.

All expensive surfaces (panels, glows, gradients, rendered text) are cached so
the per-frame cost of the UI stays tiny.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pygame

from config import ASSETS_DIR, Colors, Spacing

_SANS = ["inter", "montserrat", "notosans", "adwaitasans", "liberationsans", "dejavusans"]
_MONO = ["jetbrainsmononerdfont", "firacodenerdfont", "adwaitamono", "liberationmono", "dejavusansmono"]


def _bundled(kind: str) -> Path | None:
    """Fonts dropped into assets/fonts override system fonts (display/body/mono.ttf)."""
    for ext in ("ttf", "otf"):
        p = ASSETS_DIR / "fonts" / f"{kind}.{ext}"
        if p.exists():
            return p
    return None


class Fonts:
    _cache: dict[tuple, pygame.font.Font] = {}

    @classmethod
    def get(cls, size: int, bold: bool = False, mono: bool = False) -> pygame.font.Font:
        key = (size, bold, mono)
        font = cls._cache.get(key)
        if font is None:
            bundled = _bundled("mono" if mono else ("display" if bold else "body"))
            path = str(bundled) if bundled else pygame.font.match_font(_MONO if mono else _SANS, bold=bold)
            try:
                font = pygame.font.Font(path, size)
            except (OSError, pygame.error, TypeError):
                font = pygame.font.Font(None, int(size * 1.3))
            if bold and not bundled and path and "Bold" not in path and "SemiBold" not in path:
                font.set_bold(True)
            cls._cache[key] = font
        return font


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #
_text_cache: dict[tuple, pygame.Surface] = {}


def render_text(text: str, size: int, color=Colors.TEXT, bold: bool = False,
                mono: bool = False, spacing: int = 0) -> pygame.Surface:
    key = (text, size, color, bold, mono, spacing)
    surf = _text_cache.get(key)
    if surf is not None:
        return surf
    font = Fonts.get(size, bold, mono)
    if spacing <= 0:
        surf = font.render(text, True, color)
    else:  # manual letter spacing for the futuristic display style
        glyphs = [font.render(ch, True, color) for ch in text]
        w = sum(g.get_width() for g in glyphs) + spacing * max(0, len(glyphs) - 1)
        surf = pygame.Surface((max(1, w), font.get_height()), pygame.SRCALPHA)
        x = 0
        for g in glyphs:
            surf.blit(g, (x, 0))
            x += g.get_width() + spacing
    if len(_text_cache) > 600:
        _text_cache.clear()
    _text_cache[key] = surf
    return surf


def draw_text(screen: pygame.Surface, text: str, pos, size: int = 20, color=Colors.TEXT,
              bold: bool = False, mono: bool = False, anchor: str = "topleft",
              spacing: int = 0, alpha: int = 255) -> pygame.Rect:
    surf = render_text(text, size, color, bold, mono, spacing)
    rect = surf.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    if alpha < 255:
        surf = surf.copy()
        surf.set_alpha(alpha)
    screen.blit(surf, rect)
    return rect


# --------------------------------------------------------------------------- #
# Glow & panels
# --------------------------------------------------------------------------- #
def blur(surf: pygame.Surface, amount: int = 4) -> pygame.Surface:
    """Cheap blur: downscale then upscale with smoothing."""
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(1, w // amount), max(1, h // amount)))
    return pygame.transform.smoothscale(small, (w, h))


_glow_text_cache: dict[tuple, pygame.Surface] = {}


def glow_text(text: str, size: int, color, glow_color, spacing: int = 0) -> pygame.Surface:
    key = (text, size, color, glow_color, spacing)
    if key in _glow_text_cache:
        return _glow_text_cache[key]
    core = render_text(text, size, color, bold=True, spacing=spacing)
    halo_src = render_text(text, size, glow_color, bold=True, spacing=spacing)
    m = size // 2
    canvas = pygame.Surface((core.get_width() + 2 * m, core.get_height() + 2 * m), pygame.SRCALPHA)
    canvas.blit(halo_src, (m, m))
    halo = blur(canvas, 6)
    out = pygame.Surface(canvas.get_size(), pygame.SRCALPHA)
    for _ in range(2):
        out.blit(halo, (0, 0))
    out.blit(core, (m, m))
    _glow_text_cache[key] = out
    return out


@lru_cache(maxsize=128)
def _panel_surface(w: int, h: int, radius: int, fill: tuple, border: tuple,
                   glow: tuple | None) -> pygame.Surface:
    pad = 14 if glow else 0
    surf = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
    if glow:
        g = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.rect(g, glow, g.get_rect().inflate(-pad, -pad), border_radius=radius + 4)
        surf.blit(blur(g, 5), (0, 0))
    r = pygame.Rect(pad, pad, w, h)
    body = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(body, fill, body.get_rect(), border_radius=radius)
    # subtle top sheen for the glass look
    sheen = pygame.Surface((w, h // 2), pygame.SRCALPHA)
    pygame.draw.rect(sheen, (255, 255, 255, 10), sheen.get_rect(),
                     border_top_left_radius=radius, border_top_right_radius=radius)
    body.blit(sheen, (0, 0))
    surf.blit(body, r)
    pygame.draw.rect(surf, border, r, width=1, border_radius=radius)
    return surf


def draw_panel(screen: pygame.Surface, rect: pygame.Rect, radius: int = Spacing.RADIUS,
               fill=Colors.PANEL, border=Colors.PANEL_BORDER, glow=None) -> None:
    """Glassmorphism panel: translucent fill, sheen, hairline border, optional glow."""
    surf = _panel_surface(rect.w, rect.h, radius, tuple(fill), tuple(border),
                          tuple(glow) if glow else None)
    pad = (surf.get_width() - rect.w) // 2
    screen.blit(surf, (rect.x - pad, rect.y - pad))


@lru_cache(maxsize=8)
def background(w: int, h: int) -> pygame.Surface:
    """Vertical gradient with soft coloured light blobs and a faint grid."""
    surf = pygame.Surface((w, h))
    top, bot = Colors.BG_TOP, Colors.BG_BOTTOM
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        pygame.draw.line(surf, c, (0, y), (w, y))
    # Soft gaussian light blobs, computed at quarter resolution then upscaled.
    import numpy as np
    qw, qh = w // 4, h // 4
    yy, xx = np.mgrid[0:qh, 0:qw].astype(np.float32)
    light = np.zeros((qh, qw, 3), np.float32)
    for (cx, cy, r, col, k) in [(0.12, 0.15, 0.30, Colors.BLUE, 0.30),
                                (0.88, 0.30, 0.32, Colors.PURPLE, 0.28),
                                (0.50, 1.00, 0.38, Colors.CYAN, 0.12)]:
        d2 = ((xx - cx * qw) ** 2 + (yy - cy * qh) ** 2) / (r * qw) ** 2
        light += np.exp(-d2 * 2.2)[..., None] * np.array(col, np.float32) * k
    light = np.clip(light, 0, 255).astype(np.uint8)
    glow = pygame.image.frombuffer(np.ascontiguousarray(light.transpose(0, 1, 2)).tobytes(), (qw, qh), "RGB")
    surf.blit(pygame.transform.smoothscale(glow, (w, h)), (0, 0), special_flags=pygame.BLEND_ADD)
    grid = pygame.Surface((w, h), pygame.SRCALPHA)
    for x in range(0, w, 48):
        pygame.draw.line(grid, (120, 140, 255, 10), (x, 0), (x, h))
    for y in range(0, h, 48):
        pygame.draw.line(grid, (120, 140, 255, 10), (0, y), (w, y))
    surf.blit(grid, (0, 0))
    return surf.convert() if pygame.display.get_surface() else surf


def reset_caches() -> None:
    """Drop every cached font/surface (needed after pygame.quit() + re-init)."""
    Fonts._cache.clear()
    _text_cache.clear()
    _glow_text_cache.clear()
    _panel_surface.cache_clear()
    background.cache_clear()


def lerp_color(a, b, t: float):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_ring(screen: pygame.Surface, center, radius: int, progress: float, color,
              width: int = 4) -> None:
    """Circular progress arc starting at 12 o'clock."""
    import math
    if progress <= 0:
        return
    rect = pygame.Rect(0, 0, radius * 2, radius * 2)
    rect.center = (int(center[0]), int(center[1]))
    start = math.pi / 2 - progress * math.tau
    pygame.draw.arc(screen, color, rect, start, math.pi / 2, width)
