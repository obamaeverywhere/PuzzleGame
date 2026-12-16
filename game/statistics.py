"""Per-game statistics and persisted best times."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from config import STATS_FILE


@dataclass
class GameStats:
    moves: int = 0                 # drops that changed the board
    correct_placements: int = 0    # pieces that landed home (incl. via a swap)
    correct_drops: int = 0         # drops that put the *dropped* piece home
    attempts: int = 0              # drops onto another slot (incl. rejected)
    hints_used: int = 0
    _start: float = field(default_factory=time.monotonic)
    _paused_at: float | None = None
    _paused_total: float = 0.0
    _finished_at: float | None = None

    def pause(self) -> None:
        if self._paused_at is None and self._finished_at is None:
            self._paused_at = time.monotonic()

    def resume(self) -> None:
        if self._paused_at is not None:
            self._paused_total += time.monotonic() - self._paused_at
            self._paused_at = None

    def finish(self) -> None:
        self.resume()
        if self._finished_at is None:
            self._finished_at = time.monotonic()

    @property
    def elapsed(self) -> float:
        end = self._finished_at or self._paused_at or time.monotonic()
        return max(0.0, end - self._start - self._paused_total)

    @property
    def accuracy(self) -> float:
        """Share of placement attempts where the dropped piece went home."""
        return self.correct_drops / self.attempts if self.attempts else 1.0


def format_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


class StatsStore:
    """Best completion times per difficulty/mode, persisted as JSON."""

    def __init__(self, path: Path = STATS_FILE):
        self.path = path
        self.data: dict = {"best_times": {}, "games_completed": 0}
        try:
            loaded = json.loads(path.read_text())
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass

    @staticmethod
    def key(difficulty: str, jigsaw: bool) -> str:
        return f"{difficulty}:{'jigsaw' if jigsaw else 'classic'}"

    def best_time(self, difficulty: str, jigsaw: bool) -> float | None:
        return self.data["best_times"].get(self.key(difficulty, jigsaw))

    def record(self, difficulty: str, jigsaw: bool, seconds: float) -> bool:
        """Store a finished game. Returns True if it is a new best time."""
        k = self.key(difficulty, jigsaw)
        best = self.data["best_times"].get(k)
        is_best = best is None or seconds < best
        if is_best:
            self.data["best_times"][k] = round(seconds, 2)
        self.data["games_completed"] = int(self.data.get("games_completed", 0)) + 1
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2))
        except OSError:
            pass
        return is_best
