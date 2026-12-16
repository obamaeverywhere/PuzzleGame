"""Turns raw vision frames into a stable pointer + gesture events.

Responsibilities:

* pick the *primary* hand (sticky while dragging, so a second hand entering
  the frame never steals the tile),
* pinch state with hysteresis (:mod:`vision.pinch_detector`),
* cursor = thumb/index midpoint -> One Euro filter -> screen coordinates,
* static gestures, stabilised and suppressed while pinching,
* grace period when the hand briefly disappears.

Pure logic: takes :class:`VisionFrame`-like inputs and time, no pygame.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from config import GESTURES, VISION, VisionConfig
from vision.coordinate_mapper import CoordinateMapper
from vision.filters import PointFilter
from vision.gesture_recognizer import Gesture, GestureEvent, GestureStabilizer, classify
from vision.landmarks import Hand
from vision.pinch_detector import PinchDetector


@dataclass
class HandState:
    present: bool = False                  # a hand is tracked (incl. grace period)
    detected: bool = False                 # a hand is in the latest frame
    cursor: tuple[float, float] = (0.0, 0.0)
    pinching: bool = False
    just_pressed: bool = False
    just_released: bool = False
    lost: bool = False                     # the pinch ended because the hand vanished
    gesture: Gesture = Gesture.NONE
    events: list[GestureEvent] = field(default_factory=list)
    hold_progress: float = 0.0
    hands: list[Hand] = field(default_factory=list)
    primary: int = -1
    pinch_ratio: float = 1.0


class HandInput:
    def __init__(self, mapper: CoordinateMapper, cfg: VisionConfig = VISION):
        self.cfg = cfg
        self.mapper = mapper
        self.pinch = PinchDetector()
        self.filter = PointFilter(cfg.filter_min_cutoff, cfg.filter_beta, cfg.filter_d_cutoff)
        self.stabilizer = GestureStabilizer()
        self.state = HandState()
        self._last_frame_id = -1
        self._last_seen = -1e9
        self._last_pinch_end = -1e9
        self._target = (0.0, 0.0)
        self._render_cursor: tuple[float, float] | None = None
        self.drag_active = False   # set by the interaction layer: suppresses gestures

    def reset(self) -> None:
        self.pinch.reset()
        self.filter.reset()
        self.stabilizer.reset()
        self.state = HandState()
        self._render_cursor = None

    # ------------------------------------------------------------------ #
    def _choose_primary(self, hands: list[Hand]) -> int:
        if not hands:
            return -1
        if self.state.present or self.pinch.pressed or self.drag_active:
            # Stick with the hand nearest the current cursor so a second hand
            # entering the frame never makes the cursor jump.
            cx, cy = self._target
            def dist(h: Hand) -> float:
                sx, sy = self.mapper.to_screen(*h.pinch_point())
                return math.hypot(sx - cx, sy - cy)
            return min(range(len(hands)), key=lambda i: dist(hands[i]))
        # Otherwise prefer the biggest (closest) hand.
        return max(range(len(hands)), key=lambda i: hands[i].bbox_area())

    def update(self, frame, now: float, dt: float) -> HandState:
        """Advance with the newest vision frame (may be the same as last call)."""
        st = self.state
        st.just_pressed = st.just_released = st.lost = False
        st.events = []

        if frame is not None and frame.frame_id != self._last_frame_id:
            self._last_frame_id = frame.frame_id
            self._on_new_frame(frame.hands, frame.timestamp, now)
        elif frame is None:
            st.hands, st.detected = [], False

        # Grace period: keep "present" briefly after the hand disappears.
        if not st.detected:
            if now - self._last_seen > self.cfg.hand_lost_grace_s:
                if self.pinch.pressed:
                    self.pinch.reset()
                    st.just_released = st.lost = True
                    self._last_pinch_end = now
                st.present = False
                st.pinching = False
                self.filter.reset()
                self.stabilizer.reset()
                st.gesture = Gesture.NONE
        st.hold_progress = self.stabilizer.progress(now) if st.present else 0.0

        # Render-rate smoothing between camera updates (frame-rate independent).
        if self._render_cursor is None:
            self._render_cursor = self._target
        k = 1.0 - math.exp(-dt * 30.0)
        rx, ry = self._render_cursor
        tx, ty = self._target
        self._render_cursor = (rx + (tx - rx) * k, ry + (ty - ry) * k)
        st.cursor = self._render_cursor
        return st

    def _on_new_frame(self, hands: list[Hand], ts: float, now: float) -> None:
        st = self.state
        st.hands = hands
        idx = self._choose_primary(hands)
        st.primary = idx
        if idx < 0:
            st.detected = False
            self.pinch.update(None)
            return
        hand = hands[idx]
        was_present = st.present
        st.detected = st.present = True
        self._last_seen = now

        reading = self.pinch.update(hand)
        st.pinch_ratio = reading.ratio
        st.pinching = reading.pressed
        st.just_pressed |= reading.just_pressed
        st.just_released |= reading.just_released
        if reading.just_released:
            self._last_pinch_end = now

        nx, ny = hand.pinch_point()
        sx, sy = self.mapper.to_screen(nx, ny)
        fx, fy = self.filter(sx, sy, ts)
        first = self._render_cursor is None or not was_present
        self._target = (fx, fy)
        if first:
            self._render_cursor = self._target

        pose = Gesture.PINCH if reading.pressed else classify(hand)
        suppressed = (
            reading.pressed or self.drag_active
            or now - self._last_pinch_end < GESTURES.post_pinch_suppress_s
        )
        st.gesture = pose
        st.events.extend(self.stabilizer.update(pose, now, suppressed))
