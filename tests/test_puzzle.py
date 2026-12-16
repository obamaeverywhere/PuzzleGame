"""Image splitting, shuffling, solvability, swapping, snapping and completion."""

import random

import numpy as np
import pytest

from puzzle.puzzle_generator import derangement, generate_pieces, prepare_image, split_image
from puzzle.puzzle_manager import DropOutcome, PuzzleBoard


def gradient_image(size=600):
    y, x = np.mgrid[0:size, 0:size]
    return np.dstack([x % 256, y % 256, (x + y) % 256]).astype(np.uint8)


# ------------------------------------------------------------------ split
@pytest.mark.parametrize("grid", [3, 4, 5, 6])
def test_split_reassembles_exactly(grid):
    img = prepare_image(gradient_image(700), 640, grid)
    assert img.shape[0] == img.shape[1] and img.shape[0] % grid == 0
    tiles = split_image(img, grid, grid)
    assert len(tiles) == grid * grid
    t = img.shape[0] // grid
    rebuilt = np.zeros_like(img)
    for i, tile in enumerate(tiles):
        r, c = divmod(i, grid)
        assert tile.shape == (t, t, 3)
        rebuilt[r * t:(r + 1) * t, c * t:(c + 1) * t] = tile
    assert np.array_equal(rebuilt, img)


def test_split_rejects_uneven():
    with pytest.raises(ValueError):
        split_image(np.zeros((100, 100, 3), np.uint8), 3, 3)


def test_prepare_center_crops_non_square():
    img = np.zeros((480, 640, 3), np.uint8)
    img[:, 80:560] = 255  # the centred square is all white
    out = prepare_image(img, 300, 3)
    assert out.shape == (300, 300, 3)
    assert out.min() == 255


# ------------------------------------------------------------------ shuffle
@pytest.mark.parametrize("n", [4, 9, 16, 25, 36])
def test_derangement_has_no_fixed_points(n):
    rng = random.Random(1234)
    for _ in range(300):
        perm = derangement(n, rng)
        assert sorted(perm) == list(range(n))
        assert all(i != p for i, p in enumerate(perm))


def test_derangement_rejects_single_piece():
    with pytest.raises(ValueError):
        derangement(1, random.Random())


@pytest.mark.parametrize("grid", [3, 4, 5, 6])
@pytest.mark.parametrize("seed", range(25))
def test_shuffle_never_starts_solved_and_is_a_permutation(grid, seed):
    img = prepare_image(gradient_image(), 640, grid)
    pieces = generate_pieces(img, grid, random.Random(seed))
    slots = {p.slot for p in pieces}
    assert len(slots) == grid * grid                      # bijection onto slots
    assert sum(p.is_placed for p in pieces) == 0          # nothing starts home
    assert len({p.id for p in pieces}) == grid * grid     # unique ids


@pytest.mark.parametrize("jigsaw", [False, True])
@pytest.mark.parametrize("grid", [3, 4, 5, 6])
def test_every_shuffle_is_solvable_by_swaps(grid, jigsaw):
    board = PuzzleBoard(gradient_image(), grid, 640, jigsaw=jigsaw,
                        lock_correct=True, rng=random.Random(grid))
    assert not board.is_complete()
    moves = 0
    # Greedy solve exactly as a player would: drop each piece onto its home slot.
    for piece in sorted(board.pieces, key=lambda p: p.id):
        if not piece.is_placed:
            res = board.drop(piece, *board.slot_center(piece.home))
            assert res.outcome == DropOutcome.CORRECT
            moves += 1
    assert board.is_complete()
    assert board.correct_count() == grid * grid
    assert moves <= grid * grid - 1


# ------------------------------------------------------------------ board mechanics
def make_board(**kw):
    kw.setdefault("rng", random.Random(7))
    return PuzzleBoard(gradient_image(), 3, 600, **kw)


def test_piece_retains_identity_and_image():
    board = make_board()
    img, t = board.image, board.tile
    for p in board.pieces:
        r, c = p.home
        assert np.array_equal(p.image, img[r * t:(r + 1) * t, c * t:(c + 1) * t])
        assert board.piece_at_slot(p.slot) is p


def test_swap_exchanges_slots():
    board = make_board()
    a, b = (0, 0), (2, 1)
    pa, pb = board.piece_at_slot(a), board.piece_at_slot(b)
    board.swap(a, b)
    assert pa.slot == b and pb.slot == a
    assert board.piece_at_slot(a) is pb and board.piece_at_slot(b) is pa


def test_correct_position_detection_and_completion():
    board = make_board(lock_correct=False)
    assert board.correct_count() == 0
    for p in board.pieces:
        if not p.is_placed:
            board.swap(p.slot, p.home)
    assert board.is_complete() and board.correct_count() == 9


def test_drop_on_home_is_correct_and_locks():
    board = make_board(lock_correct=True)
    p = board.pieces[0]
    res = board.drop(p, *board.slot_center(p.home))
    assert res.outcome == DropOutcome.CORRECT and res.is_move
    assert p.is_placed and p.locked and not board.can_pick(p)


def test_magnetic_snap_within_tolerance_of_home():
    board = make_board(snap_tolerance=0.6)
    p = board.pieces[4]            # home (1, 1), centre (300, 300) with tile 200
    # 110px right of home centre: physically over slot (1, 2) but within 0.6*200
    res = board.drop(p, 410, 300)
    assert res.outcome == DropOutcome.CORRECT and p.slot == (1, 1)


def test_drop_on_wrong_slot_swaps_in_swap_mode():
    board = make_board(snap_tolerance=0.3)
    p = next(p for p in board.pieces if p.slot != (0, 0) and p.home != (0, 0))
    origin = p.slot
    occupant = board.piece_at_slot((0, 0))
    res = board.drop(p, *board.slot_center((0, 0)))
    assert res.outcome in (DropOutcome.SWAPPED, DropOutcome.CORRECT)
    assert p.slot == (0, 0) and occupant.slot == origin and res.displaced is occupant


def test_strict_mode_rejects_wrong_slot():
    board = make_board(strict=True, snap_tolerance=0.3)
    p = next(p for p in board.pieces if p.slot != (0, 0) and p.home != (0, 0))
    origin = p.slot
    res = board.drop(p, *board.slot_center((0, 0)))
    assert res.outcome == DropOutcome.REJECTED and p.slot == origin


def test_drop_off_board_or_on_origin_returns():
    board = make_board()
    p = board.pieces[0]
    origin = p.slot
    assert board.drop(p, -50, -50).outcome == DropOutcome.RETURNED
    if p.home != origin:
        cx, cy = board.slot_center(origin)
        # only RETURNED if origin isn't within snap tolerance of home
        res = board.drop(p, cx, cy)
        assert res.outcome in (DropOutcome.RETURNED, DropOutcome.CORRECT)
    assert p.slot in (origin, p.home)


def test_locked_target_cannot_be_displaced():
    board = make_board(lock_correct=True, snap_tolerance=0.2)
    p = board.pieces[0]
    board.drop(p, *board.slot_center(p.home))          # lock piece 0 at (0, 0)
    other = next(q for q in board.pieces if not q.is_placed and q.home != (0, 0))
    origin = other.slot
    res = board.drop(other, *board.slot_center((0, 0)))
    assert res.outcome == DropOutcome.REJECTED and other.slot == origin and p.slot == (0, 0)


def test_reshuffle_is_again_unsolved():
    board = make_board()
    for p in board.pieces:
        if not p.is_placed:
            board.swap(p.slot, p.home)
    assert board.is_complete()
    board.reshuffle(random.Random(3))
    assert board.correct_count() == 0 and not any(p.locked for p in board.pieces)
