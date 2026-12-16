"""Puzzle board model: slots, swaps, snapping and completion.

Pure logic (NumPy only, no pygame) so it is fully unit-testable. Coordinates
passed to the board are *board-local pixels* (0..board_size).
"""

from __future__ import annotations

import enum
import math
import random
from dataclasses import dataclass

import numpy as np

from puzzle.jigsaw_generator import generate_jigsaw_pieces
from puzzle.puzzle_generator import generate_pieces, prepare_image
from puzzle.puzzle_piece import PuzzlePiece, Slot


class DropOutcome(enum.Enum):
    CORRECT = "correct"      # piece landed on its home slot
    SWAPPED = "swapped"      # piece moved to a wrong slot (swap mode)
    REJECTED = "rejected"    # wrong slot in strict mode / locked target: bounced back
    RETURNED = "returned"    # dropped off-board or on its own slot: no move


@dataclass
class DropResult:
    outcome: DropOutcome
    piece: PuzzlePiece
    displaced: PuzzlePiece | None = None   # piece swapped into the origin slot
    displaced_correct: bool = False        # the displaced piece landed home

    @property
    def is_move(self) -> bool:
        return self.outcome in (DropOutcome.CORRECT, DropOutcome.SWAPPED)


class PuzzleBoard:
    """A square grid of slots, each holding exactly one piece."""

    def __init__(
        self,
        image: np.ndarray,
        grid: int,
        board_size: int,
        jigsaw: bool = False,
        lock_correct: bool = True,
        snap_tolerance: float = 0.5,
        strict: bool = False,
        rng: random.Random | None = None,
    ):
        self.grid = grid
        self.jigsaw = jigsaw
        self.lock_correct = lock_correct
        self.snap_tolerance = snap_tolerance
        self.strict = strict
        self.image = prepare_image(image, board_size, grid)
        self.size = self.image.shape[0]
        self.tile = self.size // grid
        rng = rng or random.Random()
        maker = generate_jigsaw_pieces if jigsaw else generate_pieces
        self.pieces: list[PuzzlePiece] = maker(self.image, grid, rng)
        self._slots: dict[Slot, PuzzlePiece] = {}
        self._rebuild_slot_map()
        for p in self.pieces:
            p.pos = list(self.slot_origin(p.slot))

    # ------------------------------------------------------------------ #
    # Geometry
    # ------------------------------------------------------------------ #
    def slot_origin(self, slot: Slot) -> tuple[float, float]:
        r, c = slot
        return (c * self.tile, r * self.tile)

    def slot_center(self, slot: Slot) -> tuple[float, float]:
        x, y = self.slot_origin(slot)
        return (x + self.tile / 2, y + self.tile / 2)

    def slot_at(self, x: float, y: float) -> Slot | None:
        """Slot under a board-local point, or None if outside the board."""
        if not (0 <= x < self.size and 0 <= y < self.size):
            return None
        return (int(y // self.tile), int(x // self.tile))

    # ------------------------------------------------------------------ #
    # State queries
    # ------------------------------------------------------------------ #
    def _rebuild_slot_map(self) -> None:
        self._slots = {p.slot: p for p in self.pieces}
        if len(self._slots) != len(self.pieces):
            raise RuntimeError("two pieces share a slot")
        for p in self.pieces:
            p.locked = self.lock_correct and p.is_placed

    def piece_at_slot(self, slot: Slot) -> PuzzlePiece | None:
        return self._slots.get(slot)

    def piece_at(self, x: float, y: float) -> PuzzlePiece | None:
        slot = self.slot_at(x, y)
        return self._slots.get(slot) if slot else None

    def correct_count(self) -> int:
        return sum(p.is_placed for p in self.pieces)

    def is_complete(self) -> bool:
        return all(p.is_placed for p in self.pieces)

    def can_pick(self, piece: PuzzlePiece) -> bool:
        return not piece.locked

    # ------------------------------------------------------------------ #
    # Mutations
    # ------------------------------------------------------------------ #
    def swap(self, a: Slot, b: Slot) -> None:
        """Exchange the pieces occupying slots ``a`` and ``b``."""
        pa, pb = self._slots[a], self._slots[b]
        pa.slot, pb.slot = b, a
        self._slots[a], self._slots[b] = pb, pa
        for p in (pa, pb):
            p.locked = self.lock_correct and p.is_placed

    def drop(self, piece: PuzzlePiece, center_x: float, center_y: float) -> DropResult:
        """Resolve dropping ``piece`` with its centre at a board-local point.

        Magnetic snapping: if the centre is within ``snap_tolerance * tile`` of
        the piece's home slot centre it goes home, even if it is slightly over a
        neighbouring slot. Otherwise the slot under the centre is the target.
        """
        origin = piece.slot
        hx, hy = self.slot_center(piece.home)
        near_home = math.hypot(center_x - hx, center_y - hy) <= self.snap_tolerance * self.tile
        target = piece.home if near_home else self.slot_at(center_x, center_y)

        if target is None or target == origin:
            return DropResult(DropOutcome.RETURNED, piece)
        occupant = self._slots[target]
        if occupant.locked:
            return DropResult(DropOutcome.REJECTED, piece)
        if target != piece.home and self.strict:
            return DropResult(DropOutcome.REJECTED, piece)

        self.swap(origin, target)
        outcome = DropOutcome.CORRECT if piece.is_placed else DropOutcome.SWAPPED
        return DropResult(outcome, piece, displaced=occupant,
                          displaced_correct=occupant.is_placed)

    def reshuffle(self, rng: random.Random | None = None) -> None:
        """Re-randomise positions (derangement), keeping the same pieces."""
        from puzzle.puzzle_generator import derangement

        rng = rng or random.Random()
        perm = derangement(len(self.pieces), rng)
        for piece, target in zip(self.pieces, perm):
            piece.slot = divmod(target, self.grid)
            piece.selected = False
        self._rebuild_slot_map()
