#!/usr/bin/env python3
"""GESTURE PUZZLE — take a photo with an open palm, solve it with pinches.

Usage:
    python main.py                 # webcam + hand tracking (default)
    python main.py --mouse         # no camera: mouse fallback for testing
    python main.py --camera 2      # force /dev/video2
    python main.py --fullscreen
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

# Quieten MediaPipe/TFLite native logging before anything imports it.
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="GESTURE PUZZLE — a computer-vision puzzle game")
    p.add_argument("--mouse", action="store_true", help="disable the camera (mouse/keyboard only)")
    p.add_argument("--camera", type=int, default=None, help="camera index (default: auto-probe)")
    p.add_argument("--fullscreen", action="store_true", help="start in fullscreen (F11 toggles)")
    p.add_argument("--debug", action="store_true", help="verbose logging")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    from game.game_controller import App

    try:
        app = App(use_camera=not args.mouse, camera_index=args.camera, fullscreen=args.fullscreen)
    except Exception:  # noqa: BLE001
        logging.exception("Failed to start GESTURE PUZZLE")
        return 1
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
