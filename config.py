"""Central configuration for GESTURE PUZZLE.

Every tunable value lives here: paths, window layout, colours, difficulty
presets, vision thresholds and gesture timings. Player-facing preferences that
can change at runtime live in :class:`Settings`, which is persisted as JSON.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# --------------------------------------------------------------------------- #
# Paths (never hardcoded: derived from this file and XDG conventions)
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parent
ASSETS_DIR = PROJECT_ROOT / "assets"
MODEL_PATH = ASSETS_DIR / "models" / "hand_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)


def _data_dir() -> Path:
    base = os.environ.get("GESTURE_PUZZLE_DATA") or os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    if os.environ.get("GESTURE_PUZZLE_DATA"):
        return root
    return root / "gesture-puzzle"


DATA_DIR = _data_dir()
CAPTURE_DIR = DATA_DIR / "captures"
STATS_FILE = DATA_DIR / "stats.json"
SETTINGS_FILE = DATA_DIR / "settings.json"

# --------------------------------------------------------------------------- #
# Window / layout (logical resolution; pygame.SCALED handles real window size)
# --------------------------------------------------------------------------- #
WINDOW_SIZE = (1280, 800)
TARGET_FPS = 60
BOARD_SIZE = 640                    # square puzzle board, in pixels
BOARD_POS = (48, 112)               # top-left of board on screen
PHOTO_SIZE = 720                    # stored photograph resolution (square)


# --------------------------------------------------------------------------- #
# Colour palette / design tokens
# --------------------------------------------------------------------------- #
class Colors:
    BG_TOP = (8, 10, 24)
    BG_BOTTOM = (22, 12, 44)
    PANEL = (255, 255, 255, 18)
    PANEL_BORDER = (140, 160, 255, 60)
    TEXT = (232, 238, 255)
    TEXT_DIM = (150, 160, 195)
    CYAN = (0, 229, 255)
    BLUE = (64, 128, 255)
    PURPLE = (170, 90, 255)
    PINK = (255, 80, 200)
    GREEN = (60, 240, 150)
    RED = (255, 80, 100)
    AMBER = (255, 190, 60)
    WHITE = (255, 255, 255)


class Spacing:
    XS = 4
    S = 8
    M = 16
    L = 24
    XL = 40
    RADIUS = 16
    RADIUS_S = 10


# --------------------------------------------------------------------------- #
# Difficulty presets
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Difficulty:
    key: str
    label: str
    grid: int                 # grid x grid pieces
    snap_tolerance: float     # magnetic snap radius, as a fraction of tile size
    lock_correct: bool        # lock correctly placed pieces (when lock mode = auto)
    hint_limit: int | None    # None = unlimited, 0 = no hints


DIFFICULTIES: list[Difficulty] = [
    Difficulty("easy", "Easy", 3, 0.60, True, None),
    Difficulty("medium", "Medium", 4, 0.50, True, None),
    Difficulty("hard", "Hard", 5, 0.40, False, 3),
    Difficulty("expert", "Expert", 6, 0.33, False, 0),
]
DIFFICULTY_BY_KEY = {d.key: d for d in DIFFICULTIES}


# --------------------------------------------------------------------------- #
# Camera & vision
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class VisionConfig:
    capture_width: int = 1280
    capture_height: int = 720
    capture_fps: int = 30
    detect_width: int = 640              # frames are downscaled for detection
    display_width: int = 960             # frame size handed to the renderer
    num_hands: int = 2
    min_detection_confidence: float = 0.6
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5
    reconnect_interval_s: float = 2.0
    max_failed_reads: int = 15
    dark_threshold: float = 22.0         # mean brightness below => "too dark"

    # Coordinate mapping: this fraction of the camera frame on each side is
    # ignored so the screen edges are reachable without leaving the frame.
    active_inset_x: float = 0.12
    active_inset_y: float = 0.12

    # Pinch, measured as thumb-index distance / palm size (hysteresis).
    # Calibrated on real MediaPipe landmarks: OK-sign / pinch photos measure
    # 0.18-0.20, relaxed open hands 0.37-0.46. Tune live with the F3 overlay.
    pinch_on_ratio: float = 0.26
    pinch_off_ratio: float = 0.33
    pinch_on_frames: int = 2             # consecutive frames required to press
    pinch_off_frames: int = 2            # consecutive frames required to release
    pinch_min_index_extension: float = 0.42  # real fists measure 0.30-0.39

    # Cursor smoothing (One Euro filter) - time based, frame-rate independent.
    filter_min_cutoff: float = 1.4
    filter_beta: float = 0.02
    filter_d_cutoff: float = 1.0

    hand_lost_grace_s: float = 0.35      # keep a dragged tile this long w/o hand
    selection_cooldown_s: float = 0.25   # min time between release and new grab


VISION = VisionConfig()


@dataclass(frozen=True)
class GestureTiming:
    """Hold times (seconds a pose must be stable) and cooldowns per gesture."""

    hold: dict[str, float] = field(default_factory=lambda: {
        "open_palm": 0.45,
        "fist": 0.8,
        "two_fingers": 0.5,
        "thumbs_up": 0.6,
    })
    cooldown: dict[str, float] = field(default_factory=lambda: {
        "open_palm": 2.0,
        "fist": 1.5,
        "two_fingers": 1.0,
        "thumbs_up": 1.5,
    })
    # After a pinch ends, other gestures are suppressed briefly.
    post_pinch_suppress_s: float = 0.5
    countdown_s: float = 3.0


GESTURES = GestureTiming()


# --------------------------------------------------------------------------- #
# Player settings (persisted)
# --------------------------------------------------------------------------- #
LOCK_MODES = ["auto", "always", "never"]
PLACEMENT_MODES = ["swap", "strict"]


@dataclass
class Settings:
    difficulty: str = "easy"
    jigsaw: bool = False
    show_landmarks: bool = True
    show_fps: bool = True
    lock_mode: str = "auto"          # auto (by difficulty) / always / never
    placement_mode: str = "swap"     # swap: wrong drops swap tiles; strict: bounce back
    volume: float = 0.6
    muted: bool = False
    camera_index: int = -1           # -1 = auto-probe
    lowlight_fps_boost: bool = False  # disable UVC dynamic framerate via v4l2-ctl

    @property
    def difficulty_preset(self) -> Difficulty:
        return DIFFICULTY_BY_KEY.get(self.difficulty, DIFFICULTIES[0])

    def lock_enabled(self) -> bool:
        if self.lock_mode == "always":
            return True
        if self.lock_mode == "never":
            return False
        return self.difficulty_preset.lock_correct

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in raw.items() if k in known})
        if settings.difficulty not in DIFFICULTY_BY_KEY:
            settings.difficulty = "easy"
        if settings.lock_mode not in LOCK_MODES:
            settings.lock_mode = "auto"
        if settings.placement_mode not in PLACEMENT_MODES:
            settings.placement_mode = "swap"
        settings.volume = min(1.0, max(0.0, float(settings.volume)))
        return settings

    def save(self, path: Path = SETTINGS_FILE) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), indent=2))
        except OSError:
            pass  # settings are a convenience; never crash over them
