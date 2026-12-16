"""Maps normalised (mirrored) camera coordinates to screen coordinates.

Two mappings are needed:

* **Interaction** (``to_screen``): the central active region of the camera
  frame (minus ``inset`` on every side) stretches over the whole window, so
  the player can reach the screen edges without their hand leaving the frame.
* **Display** (``to_rect``): landmarks drawn on top of a camera preview map
  1:1 onto that preview rectangle.
"""

from __future__ import annotations

from dataclasses import dataclass


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


@dataclass(frozen=True)
class CoordinateMapper:
    screen_w: int
    screen_h: int
    inset_x: float = 0.12
    inset_y: float = 0.12

    def __post_init__(self) -> None:
        if not (0 <= self.inset_x < 0.5 and 0 <= self.inset_y < 0.5):
            raise ValueError("insets must be in [0, 0.5)")

    def to_screen(self, nx: float, ny: float) -> tuple[float, float]:
        """Normalised camera point -> screen pixel (clamped to the window)."""
        u = _clamp((nx - self.inset_x) / (1 - 2 * self.inset_x))
        v = _clamp((ny - self.inset_y) / (1 - 2 * self.inset_y))
        return (u * (self.screen_w - 1), v * (self.screen_h - 1))

    def to_normalized(self, sx: float, sy: float) -> tuple[float, float]:
        """Inverse of :meth:`to_screen` (for points inside the window)."""
        u = sx / (self.screen_w - 1)
        v = sy / (self.screen_h - 1)
        return (self.inset_x + u * (1 - 2 * self.inset_x),
                self.inset_y + v * (1 - 2 * self.inset_y))

    def active_region(self) -> tuple[float, float, float, float]:
        """Normalised (x, y, w, h) of the interaction region in the camera frame."""
        return (self.inset_x, self.inset_y, 1 - 2 * self.inset_x, 1 - 2 * self.inset_y)

    @staticmethod
    def to_rect(nx: float, ny: float, rect: tuple[float, float, float, float]) -> tuple[float, float]:
        """Normalised camera point -> pixel inside a display rect (x, y, w, h)."""
        x, y, w, h = rect
        return (x + nx * w, y + ny * h)
