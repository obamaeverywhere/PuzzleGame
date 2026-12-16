"""High-level game states and the data that flows between screens."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class GameState(str, enum.Enum):
    MENU = "menu"
    SETTINGS = "settings"
    CAPTURE = "capture"       # live camera, countdown and photo preview
    PLAYING = "playing"       # includes the paused sub-state
    VICTORY = "victory"


# Allowed transitions; the controller refuses anything else (catches UI bugs early).
TRANSITIONS: dict[GameState, set[GameState]] = {
    GameState.MENU: {GameState.SETTINGS, GameState.CAPTURE, GameState.PLAYING},
    GameState.SETTINGS: {GameState.MENU},
    GameState.CAPTURE: {GameState.MENU, GameState.PLAYING},
    GameState.PLAYING: {GameState.MENU, GameState.VICTORY, GameState.CAPTURE},
    GameState.VICTORY: {GameState.MENU, GameState.PLAYING, GameState.CAPTURE},
}


def can_transition(a: GameState, b: GameState) -> bool:
    return a == b or b in TRANSITIONS.get(a, set())


@dataclass
class Session:
    """The photo being played and how it is being played."""

    photo: np.ndarray                # RGB square image
    photo_path: Path | None = None
    difficulty: str = "easy"
    jigsaw: bool = False
