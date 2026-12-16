"""Hand landmark indices and geometry helpers shared by vision modules.

Landmarks are an (21, 3) float array of normalised (x, y, z) coordinates in
the *mirrored* camera frame (we flip before detection, so x matches what the
player sees on screen).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

WRIST = 0
THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP = 1, 2, 3, 4
INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP = 5, 6, 7, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP = 9, 10, 11, 12
RING_MCP, RING_PIP, RING_DIP, RING_TIP = 13, 14, 15, 16
PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP = 17, 18, 19, 20

# (MCP, PIP, TIP) for the four non-thumb fingers
FINGERS = {
    "index": (INDEX_MCP, INDEX_PIP, INDEX_TIP),
    "middle": (MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP),
    "ring": (RING_MCP, RING_PIP, RING_TIP),
    "pinky": (PINKY_MCP, PINKY_PIP, PINKY_TIP),
}

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
]


@dataclass
class Hand:
    landmarks: np.ndarray        # (21, 3) normalised, mirrored frame
    handedness: str = "Unknown"  # "Left" / "Right" as reported by MediaPipe
    score: float = 1.0
    aspect: float = 16 / 9       # frame width / height, to make distances isotropic

    def point(self, idx: int) -> np.ndarray:
        """2-D point with x scaled by aspect so distances are in true proportion."""
        lm = self.landmarks[idx]
        return np.array([lm[0] * self.aspect, lm[1]])

    def dist(self, a: int, b: int) -> float:
        return float(np.linalg.norm(self.point(a) - self.point(b)))

    def palm_size(self) -> float:
        """Scale reference: robust to rotation since it averages two spans."""
        return max(1e-6, 0.5 * (self.dist(WRIST, MIDDLE_MCP) + self.dist(INDEX_MCP, PINKY_MCP) * 1.6))

    def norm_dist(self, a: int, b: int) -> float:
        return self.dist(a, b) / self.palm_size()

    def pinch_point(self) -> tuple[float, float]:
        """Normalised midpoint of thumb tip and index tip (unscaled x)."""
        t, i = self.landmarks[THUMB_TIP], self.landmarks[INDEX_TIP]
        return (float((t[0] + i[0]) / 2), float((t[1] + i[1]) / 2))

    def bbox_area(self) -> float:
        xy = self.landmarks[:, :2]
        span = xy.max(axis=0) - xy.min(axis=0)
        return float(span[0] * span[1])
