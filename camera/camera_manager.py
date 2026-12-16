"""Threaded webcam capture + hand tracking.

A single background thread owns the ``cv2.VideoCapture`` and the MediaPipe
landmarker. For each frame it mirrors, detects hands and publishes an
immutable :class:`VisionFrame` into a one-slot mailbox. The render loop reads
the newest result without ever blocking on the camera, so the UI stays at
60 FPS even if the camera delivers 10-30 FPS.

The thread also handles camera loss: after repeated failed reads it releases
the device and periodically tries to reopen it.
"""

from __future__ import annotations

import enum
import logging
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from camera import frame_processor as fp
from config import VISION, VisionConfig
from vision.landmarks import Hand

log = logging.getLogger(__name__)


class CameraStatus(str, enum.Enum):
    OFF = "off"
    STARTING = "starting"
    RUNNING = "running"
    NOT_FOUND = "not_found"
    DISCONNECTED = "disconnected"
    ERROR = "error"

    @property
    def label(self) -> str:
        return {
            "off": "Camera off", "starting": "Starting camera…",
            "running": "Camera ready", "not_found": "No camera found",
            "disconnected": "Camera disconnected — retrying",
            "error": "Camera error",
        }[self.value]


@dataclass(frozen=True)
class VisionFrame:
    """One processed frame. Arrays must be treated as read-only."""

    frame_id: int
    timestamp: float
    display_rgb: np.ndarray          # mirrored, display resolution
    hands: list[Hand] = field(default_factory=list)
    camera_fps: float = 0.0
    detect_ms: float = 0.0
    brightness: float = 0.0


class CameraManager:
    def __init__(self, camera_index: int = -1, lowlight_boost: bool = False,
                 cfg: VisionConfig = VISION, enable_tracking: bool = True):
        self.cfg = cfg
        self.camera_index = camera_index
        self.lowlight_boost = lowlight_boost
        self.enable_tracking = enable_tracking
        self.status = CameraStatus.OFF
        self.error_message = ""
        self.active_index: int | None = None
        self._lock = threading.Lock()
        self._latest: VisionFrame | None = None
        self._full_rgb: np.ndarray | None = None   # last full-res mirrored frame
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._v4l2_restore: tuple[str, int] | None = None

    # ------------------------------------------------------------------ #
    # Public API (main thread)
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.status = CameraStatus.STARTING
        self._thread = threading.Thread(target=self._run, name="vision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)
        self._thread = None
        self.status = CameraStatus.OFF
        with self._lock:
            self._latest = None
            self._full_rgb = None

    def restart(self, camera_index: int | None = None, lowlight_boost: bool | None = None) -> None:
        self.stop()
        if camera_index is not None:
            self.camera_index = camera_index
        if lowlight_boost is not None:
            self.lowlight_boost = lowlight_boost
        self.start()

    def latest(self) -> VisionFrame | None:
        with self._lock:
            return self._latest

    def snapshot_full(self) -> np.ndarray | None:
        """Copy of the most recent full-resolution mirrored RGB frame."""
        with self._lock:
            return None if self._full_rgb is None else self._full_rgb.copy()

    @property
    def available(self) -> bool:
        return self.status == CameraStatus.RUNNING

    # ------------------------------------------------------------------ #
    # Worker thread
    # ------------------------------------------------------------------ #
    def _candidate_indices(self) -> list[int]:
        if self.camera_index >= 0:
            return [self.camera_index]
        return list(range(0, 6))

    def _open(self) -> cv2.VideoCapture | None:
        for idx in self._candidate_indices():
            cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
            if not cap.isOpened():
                cap.release()
                cap = cv2.VideoCapture(idx)  # fall back to any backend
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.capture_width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.capture_height)
            cap.set(cv2.CAP_PROP_FPS, self.cfg.capture_fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok = False
            for _ in range(10):  # some devices (metadata nodes) open but never deliver
                ok, frame = cap.read()
                if ok and frame is not None and frame.size:
                    break
            if ok:
                self.active_index = idx
                log.info("Camera %d opened at %dx%d", idx, frame.shape[1], frame.shape[0])
                if self.lowlight_boost:
                    self._apply_lowlight_boost(idx)
                return cap
            cap.release()
        return None

    def _apply_lowlight_boost(self, idx: int) -> None:
        """Opt-in: stop UVC auto-exposure from dropping the frame rate in dim light."""
        tool = shutil.which("v4l2-ctl")
        if not tool:
            return
        dev = f"/dev/video{idx}"
        try:
            cur = subprocess.run([tool, "-d", dev, "--get-ctrl", "exposure_dynamic_framerate"],
                                 capture_output=True, text=True, timeout=2)
            if cur.returncode != 0 or ":" not in cur.stdout:
                return
            value = int(cur.stdout.split(":")[1])
            subprocess.run([tool, "-d", dev, "-c", "exposure_dynamic_framerate=0"],
                           capture_output=True, timeout=2)
            self._v4l2_restore = (dev, value)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    def _restore_v4l2(self) -> None:
        if not self._v4l2_restore:
            return
        dev, value = self._v4l2_restore
        self._v4l2_restore = None
        tool = shutil.which("v4l2-ctl")
        if tool:
            try:
                subprocess.run([tool, "-d", dev, "-c", f"exposure_dynamic_framerate={value}"],
                               capture_output=True, timeout=2)
            except (OSError, subprocess.SubprocessError):
                pass

    def _make_tracker(self):
        if not self.enable_tracking:
            return None
        try:
            from vision.hand_tracker import HandTracker
            return HandTracker(num_hands=self.cfg.num_hands)
        except Exception as exc:  # noqa: BLE001 - surface any init failure in the UI
            log.exception("Hand tracker failed to initialise")
            self.error_message = f"Hand tracking unavailable: {exc}"
            return None

    def _run(self) -> None:
        tracker = self._make_tracker()
        cap: cv2.VideoCapture | None = None
        frame_id = 0
        fps_t0, fps_n, fps = time.monotonic(), 0, 0.0
        failed = 0
        try:
            while not self._stop.is_set():
                if cap is None:
                    cap = self._open()
                    if cap is None:
                        if self.status not in (CameraStatus.DISCONNECTED,):
                            self.status = CameraStatus.NOT_FOUND
                        self._stop.wait(self.cfg.reconnect_interval_s)
                        continue
                    self.status = CameraStatus.RUNNING
                    failed = 0

                ok, bgr = cap.read()
                if not ok or bgr is None:
                    failed += 1
                    if failed >= self.cfg.max_failed_reads:
                        log.warning("Camera stopped delivering frames; reconnecting")
                        cap.release()
                        cap = None
                        self.status = CameraStatus.DISCONNECTED
                        with self._lock:
                            self._latest = None
                    else:
                        time.sleep(0.01)
                    continue
                failed = 0

                full_rgb = cv2.cvtColor(fp.mirror(bgr), cv2.COLOR_BGR2RGB)
                display = fp.resize_to_width(full_rgb, self.cfg.display_width)
                hands: list[Hand] = []
                detect_ms = 0.0
                if tracker is not None:
                    small = np.ascontiguousarray(fp.resize_to_width(display, self.cfg.detect_width))
                    t0 = time.perf_counter()
                    try:
                        hands = tracker.process(small, int(time.monotonic() * 1000))
                    except Exception:  # noqa: BLE001 - one bad frame must not kill the thread
                        log.exception("Hand detection failed on a frame")
                    detect_ms = (time.perf_counter() - t0) * 1000

                fps_n += 1
                now = time.monotonic()
                if now - fps_t0 >= 0.5:
                    fps, fps_t0, fps_n = fps_n / (now - fps_t0), now, 0
                frame_id += 1
                result = VisionFrame(frame_id, now, display, hands, fps, detect_ms,
                                     fp.brightness(display))
                with self._lock:
                    self._latest = result
                    self._full_rgb = full_rgb
        except Exception as exc:  # noqa: BLE001
            log.exception("Vision thread crashed")
            self.status = CameraStatus.ERROR
            self.error_message = str(exc)
        finally:
            if cap is not None:
                cap.release()
            self._restore_v4l2()
            if tracker is not None:
                tracker.close()
