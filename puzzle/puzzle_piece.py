"""A single puzzle piece: identity, grid positions, pixels and UI state."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

Slot = tuple[int, int]  # (row, col)


@dataclass(eq=False)
class PuzzlePiece:
    id: int
    home: Slot                    # original (correct) grid coordinate
    slot: Slot                    # current grid coordinate
    image: np.ndarray             # RGB (classic) or RGBA (jigsaw) pixels
    pad: int = 0                  # jigsaw overhang around the core tile, in pixels
    selected: bool = False
    locked: bool = False
    # Board-local render position (top-left of the core tile). Animated by the
    # interaction layer; logic never depends on it.
    pos: list[float] = field(default_factory=lambda: [0.0, 0.0])

    @property
    def is_placed(self) -> bool:
        """True when the piece occupies its original grid coordinate."""
        return self.slot == self.home

    def __repr__(self) -> str:  # compact, avoids dumping pixel arrays
        return f"PuzzlePiece(id={self.id}, home={self.home}, slot={self.slot})"
