"""Image splitting and shuffling.

The board always holds every piece in some slot, so a puzzle state is just a
permutation of pieces over slots. Any permutation can be solved by swaps, so
every shuffle is solvable; the only thing to guarantee is that the shuffle is
not already (partially) solved. We use a *derangement*: no piece starts in its
home slot.
"""

from __future__ import annotations

import random

import cv2
import numpy as np

from puzzle.puzzle_piece import PuzzlePiece, Slot


def prepare_image(image: np.ndarray, board_size: int, grid: int) -> np.ndarray:
    """Center-crop to square and resize so the side divides evenly by ``grid``."""
    if image.ndim != 3 or image.shape[2] not in (3, 4):
        raise ValueError("expected an HxWx3 or HxWx4 image")
    h, w = image.shape[:2]
    side = min(h, w)
    y0, x0 = (h - side) // 2, (w - side) // 2
    square = image[y0:y0 + side, x0:x0 + side]
    target = (board_size // grid) * grid
    interp = cv2.INTER_AREA if side > target else cv2.INTER_CUBIC
    return np.ascontiguousarray(cv2.resize(square, (target, target), interpolation=interp))


def split_image(image: np.ndarray, rows: int, cols: int) -> list[np.ndarray]:
    """Split an image into ``rows * cols`` equal tiles, row-major order."""
    h, w = image.shape[:2]
    if h % rows or w % cols:
        raise ValueError(f"image {w}x{h} does not divide into {cols}x{rows} tiles")
    th, tw = h // rows, w // cols
    return [
        np.ascontiguousarray(image[r * th:(r + 1) * th, c * tw:(c + 1) * tw])
        for r in range(rows)
        for c in range(cols)
    ]


def derangement(n: int, rng: random.Random) -> list[int]:
    """Random permutation of range(n) with no fixed points (n >= 2)."""
    if n < 2:
        raise ValueError("a puzzle needs at least two pieces to be shuffled")
    perm = list(range(n))
    while True:  # expected ~e attempts; rejection sampling keeps it uniform
        rng.shuffle(perm)
        if all(i != p for i, p in enumerate(perm)):
            return perm


def generate_pieces(
    image: np.ndarray, grid: int, rng: random.Random | None = None
) -> list[PuzzlePiece]:
    """Create shuffled pieces from a prepared (evenly divisible) image."""
    rng = rng or random.Random()
    tiles = split_image(image, grid, grid)
    perm = derangement(len(tiles), rng)
    pieces = []
    for idx, tile in enumerate(tiles):
        home: Slot = divmod(idx, grid)
        slot: Slot = divmod(perm[idx], grid)
        pieces.append(PuzzlePiece(id=idx, home=home, slot=slot, image=tile))
    return pieces
