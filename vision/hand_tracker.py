"""MediaPipe Tasks HandLandmarker wrapper (VIDEO running mode).

The legacy ``mediapipe.solutions`` API was removed in recent MediaPipe
releases, so this uses the maintained Tasks API with the official
``hand_landmarker.task`` model bundle.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np

from config import MODEL_PATH, MODEL_URL, VISION
from vision.landmarks import Hand

log = logging.getLogger(__name__)

# Quieten TFLite / glog chatter before mediapipe is imported.
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")


class ModelMissingError(RuntimeError):
    pass


def ensure_model(path: Path = MODEL_PATH, download: bool = True) -> Path:
    """Return the model path, downloading it once if it is missing."""
    if path.exists() and path.stat().st_size > 1_000_000:
        return path
    if not download:
        raise ModelMissingError(f"hand model not found at {path}")
    import urllib.request

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    log.info("Downloading hand landmark model to %s", path)
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp)
        tmp.replace(path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise ModelMissingError(
            f"could not download the hand model ({exc}). "
            f"Run scripts/download_model.py or fetch {MODEL_URL} to {path}"
        ) from exc
    return path


class HandTracker:
    """Detects up to ``num_hands`` hands in RGB frames with monotonic timestamps."""

    def __init__(self, num_hands: int = VISION.num_hands, model_path: Path = MODEL_PATH):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(ensure_model(model_path))),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=num_hands,
            min_hand_detection_confidence=VISION.min_detection_confidence,
            min_hand_presence_confidence=VISION.min_presence_confidence,
            min_tracking_confidence=VISION.min_tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_ts = -1

    def process(self, rgb: np.ndarray, timestamp_ms: int) -> list[Hand]:
        """Detect hands in a contiguous uint8 RGB frame."""
        # VIDEO mode requires strictly increasing timestamps.
        ts = max(int(timestamp_ms), self._last_ts + 1)
        self._last_ts = ts
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        result = self._landmarker.detect_for_video(image, ts)
        h, w = rgb.shape[:2]
        hands = []
        for lms, handed in zip(result.hand_landmarks, result.handedness):
            arr = np.array([(p.x, p.y, p.z) for p in lms], dtype=np.float32)
            cat = handed[0] if handed else None
            hands.append(Hand(
                landmarks=arr,
                handedness=cat.category_name if cat else "Unknown",
                score=float(cat.score) if cat else 0.0,
                aspect=w / h,
            ))
        return hands

    def close(self) -> None:
        try:
            self._landmarker.close()
        except Exception:  # noqa: BLE001 - best effort on shutdown
            pass
