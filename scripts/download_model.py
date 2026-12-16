#!/usr/bin/env python3
"""Download MediaPipe's hand_landmarker.task model into assets/models/.

The game also downloads it automatically on first launch; this script is for
offline preparation or when that automatic download is blocked.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import MODEL_PATH  # noqa: E402
from vision.hand_tracker import ModelMissingError, ensure_model  # noqa: E402

if __name__ == "__main__":
    try:
        path = ensure_model(MODEL_PATH)
    except ModelMissingError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    print(f"Model ready: {path} ({path.stat().st_size / 1e6:.1f} MB)")
