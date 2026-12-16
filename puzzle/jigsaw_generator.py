"""Jigsaw-shaped pieces built from complementary tab/socket masks.

Every interior edge is described once, in global image coordinates, as a
polyline with a bump (tab) on one side. Each piece's outline is assembled from
the four shared edge curves of its cell, so two neighbours trace *exactly* the
same curve and fit together perfectly. Border edges are straight.
"""

from __future__ import annotations

import random

import cv2
import numpy as np

from puzzle.puzzle_generator import derangement
from puzzle.puzzle_piece import PuzzlePiece

PAD_RATIO = 0.27      # overhang around the core tile for tabs (> knob height)
_CURVE_STEPS = 28
_KNOB_CY = 0.11       # knob circle centre, as a fraction of the tile edge
_KNOB_R = 0.13        # knob radius


def _tab_profile(sign: int) -> list[tuple[float, float]]:
    """Canonical edge from (0,0) to (1,0); the tab bulges toward +y * sign.

    Shape: straight shoulder, then a round knob whose circle cuts the edge
    line (giving a narrow neck and a wider head), then straight shoulder.
    The knob reaches ``_KNOB_CY + _KNOB_R`` (= 0.24) away from the edge.
    """
    cx, cy, r = 0.5, _KNOB_CY, _KNOB_R
    # Angles where the circle crosses y = 0 (the neck).
    a0 = np.arcsin(-cy / r)                  # right crossing (negative angle)
    start, end = np.pi - a0, a0              # sweep left crossing -> over top -> right
    pts: list[tuple[float, float]] = [(0.0, 0.0)]
    for a in np.linspace(start, end, _CURVE_STEPS):
        pts.append((cx + r * np.cos(a), cy + r * np.sin(a)))
    pts.append((1.0, 0.0))
    return [(x, sign * y) for x, y in pts]


def _edge_curve(p0: np.ndarray, p1: np.ndarray, sign: int) -> np.ndarray:
    """Map the canonical profile onto the segment p0 -> p1 (global coords)."""
    d = p1 - p0
    normal = np.array([-d[1], d[0]])  # perpendicular, same length as d
    prof = np.array(_tab_profile(sign))
    return p0 + np.outer(prof[:, 0], d) + np.outer(prof[:, 1], normal)


class JigsawLayout:
    """Random tab directions for every interior edge of a grid."""

    def __init__(self, grid: int, rng: random.Random):
        self.grid = grid
        # vertical edges between (r, c) and (r, c+1): grid rows x (grid-1)
        self.v = [[rng.choice((-1, 1)) for _ in range(grid - 1)] for _ in range(grid)]
        # horizontal edges between (r, c) and (r+1, c): (grid-1) x grid
        self.h = [[rng.choice((-1, 1)) for _ in range(grid)] for _ in range(grid - 1)]

    def outline(self, r: int, c: int, tile: float) -> np.ndarray:
        """Closed clockwise polygon (global coords) of the cell's piece."""
        g = self.grid
        tl = np.array([c * tile, r * tile])
        tr = tl + [tile, 0]
        br = tl + [tile, tile]
        bl = tl + [0, tile]
        segs = []
        # Top edge (left -> right). Shared with cell above's bottom edge.
        segs.append(_edge_curve(tl, tr, self.h[r - 1][c]) if r > 0 else np.array([tl, tr]))
        # Right edge (top -> bottom).
        segs.append(_edge_curve(tr, br, self.v[r][c]) if c < g - 1 else np.array([tr, br]))
        # Bottom edge: defined left->right globally; traverse reversed.
        segs.append(
            _edge_curve(bl, br, self.h[r][c])[::-1] if r < g - 1 else np.array([br, bl])
        )
        # Left edge: defined top->bottom globally; traverse reversed.
        segs.append(
            _edge_curve(tl, bl, self.v[r][c - 1])[::-1] if c > 0 else np.array([bl, tl])
        )
        return np.concatenate(segs)


def build_masks(layout: JigsawLayout, tile: int, pad: int) -> list[np.ndarray]:
    """Binary uint8 masks (0/255), each (tile+2pad)^2, for every cell (row-major).

    All outlines are rasterised into one shared label canvas, so every image
    pixel belongs to exactly one piece: no gaps, no double-owned boundary
    pixels (``cv2.fillPoly`` alone treats edges inclusively). Pixels outside
    the image are cleared so border pieces stay flush with the frame.
    """
    g = layout.grid
    size = g * tile
    labels = np.zeros((size + 2 * pad, size + 2 * pad), np.int32)
    for idx in range(g * g):
        r, c = divmod(idx, g)
        poly = layout.outline(r, c, tile) + pad
        # Fixed-point coordinates (shift=4) give sub-pixel accurate edges.
        pts = np.round(poly * 16).astype(np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(labels, [pts], idx + 1, lineType=cv2.LINE_8, shift=4)
    inside = np.zeros_like(labels, dtype=bool)
    inside[pad:pad + size, pad:pad + size] = True
    labels[~inside] = 0
    masks = []
    span = tile + 2 * pad
    for idx in range(g * g):
        r, c = divmod(idx, g)
        crop = labels[r * tile:r * tile + span, c * tile:c * tile + span]
        masks.append(np.where(crop == idx + 1, 255, 0).astype(np.uint8))
    return masks


def generate_jigsaw_pieces(
    image: np.ndarray, grid: int, rng: random.Random | None = None
) -> list[PuzzlePiece]:
    """Create shuffled jigsaw pieces (RGBA images with alpha masks)."""
    rng = rng or random.Random()
    h, w = image.shape[:2]
    if h != w or h % grid:
        raise ValueError("jigsaw source must be square and divisible by grid")
    tile = h // grid
    pad = int(round(tile * PAD_RATIO))
    layout = JigsawLayout(grid, rng)
    padded = cv2.copyMakeBorder(image[:, :, :3], pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    perm = derangement(grid * grid, rng)
    masks = build_masks(layout, tile, pad)
    pieces = []
    for idx in range(grid * grid):
        r, c = divmod(idx, grid)
        mask = masks[idx]
        rgb = padded[r * tile:r * tile + tile + 2 * pad, c * tile:c * tile + tile + 2 * pad]
        rgba = np.dstack([rgb, mask])
        pieces.append(PuzzlePiece(
            id=idx, home=(r, c), slot=divmod(perm[idx], grid),
            image=np.ascontiguousarray(rgba), pad=pad,
        ))
    return pieces
