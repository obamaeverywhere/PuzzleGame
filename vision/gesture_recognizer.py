"""Static hand-pose classification plus temporal stabilisation.

Classification is handedness-independent: it only compares distances from the
wrist / palm, never left-vs-right x positions, so it works for either hand
and is unaffected by mirroring.

:class:`GestureStabilizer` turns noisy per-frame labels into discrete events:
a pose must be held for a per-gesture hold time, fires once, then needs the
pose to change (and a cooldown to expire) before it can fire again.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from config import GESTURES, VISION
from vision.landmarks import (
    FINGERS, INDEX_MCP, INDEX_TIP, MIDDLE_MCP, PINKY_MCP, THUMB_IP, THUMB_MCP, THUMB_TIP, WRIST, Hand,
)


class Gesture(str, enum.Enum):
    NONE = "none"
    OPEN_PALM = "open_palm"
    FIST = "fist"
    TWO_FINGERS = "two_fingers"
    THUMBS_UP = "thumbs_up"
    POINT = "point"
    PINCH = "pinch"

    @property
    def label(self) -> str:
        return {
            "none": "—", "open_palm": "Open palm", "fist": "Fist",
            "two_fingers": "Two fingers", "thumbs_up": "Thumbs up",
            "point": "Pointing", "pinch": "Pinch",
        }[self.value]


EXTENDED_RATIO = 1.15   # wrist->tip / wrist->pip above this = finger extended
CURLED_RATIO = 1.0      # below this = finger curled


def finger_states(hand: Hand) -> dict[str, str]:
    """'extended' / 'curled' / 'neutral' for the four fingers."""
    states = {}
    for name, (_mcp, pip, tip) in FINGERS.items():
        ratio = hand.dist(WRIST, tip) / max(hand.dist(WRIST, pip), 1e-6)
        if ratio > EXTENDED_RATIO:
            states[name] = "extended"
        elif ratio < CURLED_RATIO:
            states[name] = "curled"
        else:
            states[name] = "neutral"
    return states


def thumb_extended(hand: Hand) -> bool:
    # Thumb tip well away from the index knuckle and further out than its IP joint.
    away = hand.norm_dist(THUMB_TIP, INDEX_MCP) > 0.5
    outward = hand.dist(THUMB_TIP, PINKY_MCP) > hand.dist(THUMB_IP, PINKY_MCP)
    return away and outward


def thumb_points_up(hand: Hand) -> bool:
    lm = hand.landmarks
    palm = hand.palm_size()
    # Image y grows downward: "up" means a smaller y. Require a clear margin.
    above_knuckles = lm[THUMB_TIP][1] < min(lm[INDEX_MCP][1], lm[MIDDLE_MCP][1]) - 0.35 * palm
    above_mcp = lm[THUMB_TIP][1] < lm[THUMB_MCP][1] - 0.2 * palm
    return bool(above_knuckles and above_mcp)


def classify(hand: Hand) -> Gesture:
    """Classify a single frame's static pose (pinch is handled separately)."""
    f = finger_states(hand)
    extended = [n for n, s in f.items() if s == "extended"]
    curled = [n for n, s in f.items() if s == "curled"]
    thumb_out = thumb_extended(hand)

    # Open palm: four extended fingers and a thumb that is spread out, or at
    # least clearly apart from the index tip (people rarely splay the thumb).
    thumb_apart = hand.norm_dist(THUMB_TIP, INDEX_TIP) > VISION.pinch_off_ratio
    if len(extended) == 4 and (thumb_out or thumb_apart):
        return Gesture.OPEN_PALM
    if len(curled) == 4:
        if thumb_out and thumb_points_up(hand):
            return Gesture.THUMBS_UP
        return Gesture.FIST
    if set(extended) == {"index", "middle"} and {"ring", "pinky"} <= set(curled):
        return Gesture.TWO_FINGERS
    if extended == ["index"] and len(curled) >= 2:
        return Gesture.POINT
    return Gesture.NONE


@dataclass
class GestureEvent:
    gesture: Gesture
    time: float


@dataclass
class GestureStabilizer:
    """Debounces per-frame gesture labels into one-shot events."""

    hold: dict[str, float] = field(default_factory=lambda: dict(GESTURES.hold))
    cooldown: dict[str, float] = field(default_factory=lambda: dict(GESTURES.cooldown))
    rearm_s: float = 0.3          # a fired pose must be let go this long to re-arm
    current: Gesture = Gesture.NONE
    since: float = 0.0
    fired: bool = False
    last_fire: dict[str, float] = field(default_factory=dict)
    _blocked: Gesture | None = None   # last fired gesture, until properly released

    def reset(self) -> None:
        self.current, self.since, self.fired = Gesture.NONE, 0.0, False
        self._blocked = None

    def update(self, gesture: Gesture, t: float, suppressed: bool = False) -> list[GestureEvent]:
        """Feed this frame's label. ``suppressed`` (e.g. while dragging) blocks events."""
        if suppressed:
            gesture = Gesture.NONE
        if gesture != self.current:
            self.current, self.since, self.fired = gesture, t, False
            return []
        # One-frame tracking flickers must not re-arm a gesture that is still
        # being held (e.g. a long fist would pause, then restart).
        if self._blocked is not None and gesture != self._blocked and t - self.since >= self.rearm_s:
            self._blocked = None
        hold = self.hold.get(gesture.value)
        if hold is None or self.fired or gesture == self._blocked:
            return []
        if t - self.since < hold:
            return []
        if t - self.last_fire.get(gesture.value, -1e9) < self.cooldown.get(gesture.value, 0.0):
            return []
        self.fired = True
        self._blocked = gesture
        self.last_fire[gesture.value] = t
        return [GestureEvent(gesture, t)]

    def progress(self, t: float) -> float:
        """0..1 hold progress of the current eventful gesture (for UI rings)."""
        hold = self.hold.get(self.current.value)
        if not hold or self.fired or self.current == self._blocked:
            return 0.0
        if t - self.last_fire.get(self.current.value, -1e9) < self.cooldown.get(self.current.value, 0.0):
            return 0.0
        return max(0.0, min(1.0, (t - self.since) / hold))
