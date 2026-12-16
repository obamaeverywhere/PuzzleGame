"""Pointer-driven puzzle interaction: grab, drag, drop, animate.

The same code path serves the hand (pinch) and the mouse fallback: both are
reduced to a :class:`Pointer` (position + pressed edges). No pygame here.

Rules:
* A grab happens only on a press *edge*, so one pinch selects at most one tile.
* The tile keeps its offset from the cursor at grab time (no jump).
* After a release, new grabs are blocked for ``selection_cooldown`` seconds.
* If the hand is lost mid-drag, the tile flies back to where it came from.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from config import VISION
from game.statistics import GameStats
from puzzle.puzzle_manager import DropOutcome, DropResult, PuzzleBoard
from puzzle.puzzle_piece import PuzzlePiece


@dataclass
class Pointer:
    x: float = 0.0
    y: float = 0.0
    pressed: bool = False
    just_pressed: bool = False
    just_released: bool = False
    cancelled: bool = False      # release caused by tracking loss
    visible: bool = False
    source: str = "none"         # "hand" / "mouse" / "none"


@dataclass
class InteractionEvent:
    kind: str                    # "grab", "drop", "denied"
    piece: PuzzlePiece | None = None
    result: DropResult | None = None


@dataclass
class InteractionManager:
    board: PuzzleBoard
    origin: tuple[float, float]              # screen position of the board's top-left
    stats: GameStats = field(default_factory=GameStats)
    selection_cooldown: float = VISION.selection_cooldown_s
    held: PuzzlePiece | None = None
    hover: PuzzlePiece | None = None
    enabled: bool = True
    _grab_offset: tuple[float, float] = (0.0, 0.0)
    _last_release: float = -1e9

    # ------------------------------------------------------------------ #
    def to_board(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.origin[0], y - self.origin[1])

    @property
    def dragging(self) -> bool:
        return self.held is not None

    def cancel(self) -> None:
        """Drop whatever is held back into its slot (e.g. when pausing)."""
        if self.held:
            self.held.selected = False
            self.held = None

    def update(self, p: Pointer, now: float, dt: float) -> list[InteractionEvent]:
        events: list[InteractionEvent] = []
        bx, by = self.to_board(p.x, p.y)
        self.hover = self.board.piece_at(bx, by) if p.visible and not self.held else None

        if self.enabled:
            if p.just_pressed and not self.held and p.visible:
                events += self._try_grab(bx, by, now)
            if self.held and p.pressed and not p.just_released:
                self.held.pos[0] = bx + self._grab_offset[0]
                self.held.pos[1] = by + self._grab_offset[1]
            if self.held and (p.just_released or not p.pressed):
                events += self._release(cancel=p.cancelled, now=now)

        self._animate(dt)
        return events

    def _try_grab(self, bx: float, by: float, now: float) -> list[InteractionEvent]:
        if now - self._last_release < self.selection_cooldown:
            return []
        piece = self.board.piece_at(bx, by)
        if piece is None:
            return []
        if not self.board.can_pick(piece):
            return [InteractionEvent("denied", piece)]
        self.held = piece
        piece.selected = True
        self._grab_offset = (piece.pos[0] - bx, piece.pos[1] - by)
        return [InteractionEvent("grab", piece)]

    def _release(self, cancel: bool, now: float) -> list[InteractionEvent]:
        piece = self.held
        assert piece is not None
        self.held = None
        piece.selected = False
        self._last_release = now
        if cancel:
            return [InteractionEvent("drop", piece, DropResult(DropOutcome.RETURNED, piece))]
        t = self.board.tile
        result = self.board.drop(piece, piece.pos[0] + t / 2, piece.pos[1] + t / 2)
        s = self.stats
        if result.outcome != DropOutcome.RETURNED:
            s.attempts += 1
        if result.is_move:
            s.moves += 1
        if result.outcome == DropOutcome.CORRECT:
            s.correct_placements += 1
            s.correct_drops += 1
        if result.displaced_correct:
            s.correct_placements += 1
        return [InteractionEvent("drop", piece, result)]

    def _animate(self, dt: float) -> None:
        """Ease every non-held piece toward its slot (critically damped lerp)."""
        k = 1.0 - math.exp(-dt * 14.0)
        for piece in self.board.pieces:
            if piece is self.held:
                continue
            tx, ty = self.board.slot_origin(piece.slot)
            px, py = piece.pos
            if abs(tx - px) < 0.3 and abs(ty - py) < 0.3:
                piece.pos[0], piece.pos[1] = tx, ty
            else:
                piece.pos[0] = px + (tx - px) * k
                piece.pos[1] = py + (ty - py) * k

    def settled(self) -> bool:
        return all(
            tuple(p.pos) == self.board.slot_origin(p.slot) for p in self.board.pieces
        ) and self.held is None
