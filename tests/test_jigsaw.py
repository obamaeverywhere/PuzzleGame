"""Jigsaw masks must tile the image exactly: tabs and sockets are complementary."""

import random

import numpy as np
import pytest

from puzzle.jigsaw_generator import PAD_RATIO, JigsawLayout, build_masks, generate_jigsaw_pieces


@pytest.mark.parametrize("grid", [3, 4, 6])
def test_masks_tile_the_image_without_gaps_or_overlaps(grid):
    tile = 120
    pad = int(round(tile * PAD_RATIO))
    layout = JigsawLayout(grid, random.Random(grid))
    size = grid * tile
    coverage = np.zeros((size + 2 * pad, size + 2 * pad), np.int32)
    masks = build_masks(layout, tile, pad)
    for r in range(grid):
        for c in range(grid):
            m = masks[r * grid + c] > 0
            y, x = r * tile, c * tile
            coverage[y:y + tile + 2 * pad, x:x + tile + 2 * pad] += m
    inner = coverage[pad:pad + size, pad:pad + size]
    outside = coverage.copy()
    outside[pad:pad + size, pad:pad + size] = 0
    assert outside.sum() == 0, "pieces must not extend past the image border"
    assert np.count_nonzero(inner != 1) == 0, "every pixel must belong to exactly one piece"


def test_tabs_actually_protrude_into_neighbours():
    layout = JigsawLayout(3, random.Random(0))
    tile, pad = 100, 27
    m = build_masks(layout, tile, pad)[4] > 0     # centre piece has 4 interior edges
    core = m[pad:pad + tile, pad:pad + tile]
    overhang = m.sum() - core.sum()
    sockets = (~core).sum()
    assert overhang > 0 or sockets > 0
    assert overhang + sockets > 0.08 * tile * tile


def test_generated_pieces_are_rgba_and_shuffled():
    img = np.random.default_rng(0).integers(0, 255, (360, 360, 3), dtype=np.uint8)
    pieces = generate_jigsaw_pieces(img, 3, random.Random(1))
    assert len(pieces) == 9
    assert all(p.image.shape[2] == 4 and p.pad > 0 for p in pieces)
    assert not any(p.is_placed for p in pieces)
    # Core pixels of each piece match the source image where the mask is set.
    for p in pieces:
        r, c = p.home
        core = p.image[p.pad:p.pad + 120, p.pad:p.pad + 120]
        src = img[r * 120:(r + 1) * 120, c * 120:(c + 1) * 120]
        sel = core[:, :, 3] > 0
        assert np.array_equal(core[:, :, :3][sel], src[sel])
