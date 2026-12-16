import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Headless pygame for any test that touches it; never open a real window/audio.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
# Never touch the player's real settings/stats/captures from tests.
import tempfile  # noqa: E402

os.environ["GESTURE_PUZZLE_DATA"] = tempfile.mkdtemp(prefix="gesture-puzzle-test-")

from vision.landmarks import Hand  # noqa: E402

# --------------------------------------------------------------------------- #
# Synthetic hand builder (normalised coords, aspect 1 for easy reasoning)
# --------------------------------------------------------------------------- #
WRIST = (0.50, 0.80)
MCPS = {"index": (0.44, 0.60), "middle": (0.50, 0.58), "ring": (0.55, 0.60), "pinky": (0.60, 0.63)}
BASE = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}


def make_hand(fingers=("ext", "ext", "ext", "ext"), thumb="out", pinch=False,
              offset=(0.0, 0.0), scale=1.0) -> Hand:
    """fingers: index, middle, ring, pinky each 'ext' or 'curl'.
    thumb: 'out' (extended sideways), 'tuck' (across palm), 'up' (thumbs up)."""
    lm = np.zeros((21, 3), np.float32)
    lm[0, :2] = WRIST
    for (name, mcp), state in zip(MCPS.items(), fingers):
        b = BASE[name]
        mx, my = mcp
        lm[b, :2] = (mx, my)
        if state == "ext":
            lm[b + 1, :2] = (mx, my - 0.08)
            lm[b + 2, :2] = (mx, my - 0.13)
            lm[b + 3, :2] = (mx, my - 0.17)
        else:  # curled: tip folds back toward the palm
            lm[b + 1, :2] = (mx, my - 0.06)
            lm[b + 2, :2] = (mx, my - 0.02)
            lm[b + 3, :2] = (mx, my + 0.03)
    if thumb == "out":
        pts = [(0.42, 0.76), (0.37, 0.71), (0.33, 0.66), (0.29, 0.62)]
    elif thumb == "up":
        pts = [(0.43, 0.72), (0.40, 0.62), (0.40, 0.52), (0.40, 0.44)]
    else:  # tucked across the palm
        pts = [(0.44, 0.76), (0.42, 0.70), (0.45, 0.66), (0.48, 0.64)]
    for i, p in enumerate(pts, start=1):
        lm[i, :2] = p
    if pinch:
        lm[8, :2] = (0.32, 0.55)
        lm[7, :2] = (0.36, 0.52)
        lm[6, :2] = (0.41, 0.53)
        lm[4, :2] = (0.325, 0.565)
    lm[:, :2] = (lm[:, :2] - 0.5) * scale + 0.5 + np.array(offset)
    return Hand(landmarks=lm, handedness="Right", score=0.99, aspect=1.0)


@pytest.fixture
def hand_factory():
    return make_hand
