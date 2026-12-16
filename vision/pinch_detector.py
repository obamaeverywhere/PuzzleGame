"""Pinch detection with hand-size normalisation, hysteresis and debouncing.

ratio = |thumb_tip - index_tip| / palm_size. Normalising by palm size makes
the threshold independent of how far the hand is from the camera.

* Press when ratio < ``on_ratio`` for ``on_frames`` consecutive frames.
* Release when ratio > ``off_ratio`` for ``off_frames`` consecutive frames.
* The gap between the two thresholds (hysteresis) prevents flicker.
* A press is refused when the index finger is curled tight into the palm: in a
  fist the thumb rests against the index finger and would look like a pinch.
"""

from __future__ import annotations

from dataclasses import dataclass

from config import VISION
from vision.landmarks import INDEX_MCP, INDEX_TIP, THUMB_TIP, Hand


@dataclass
class PinchReading:
    pressed: bool
    ratio: float
    just_pressed: bool = False
    just_released: bool = False


class PinchDetector:
    def __init__(
        self,
        on_ratio: float = VISION.pinch_on_ratio,
        off_ratio: float = VISION.pinch_off_ratio,
        on_frames: int = VISION.pinch_on_frames,
        off_frames: int = VISION.pinch_off_frames,
        min_index_extension: float = VISION.pinch_min_index_extension,
    ):
        if off_ratio <= on_ratio:
            raise ValueError("off_ratio must exceed on_ratio for hysteresis")
        self.on_ratio = on_ratio
        self.off_ratio = off_ratio
        self.on_frames = on_frames
        self.off_frames = off_frames
        self.min_index_extension = min_index_extension
        self.pressed = False
        self._streak = 0
        self.last_ratio = 1.0

    def reset(self) -> None:
        self.pressed = False
        self._streak = 0

    @staticmethod
    def ratio(hand: Hand) -> float:
        return hand.norm_dist(THUMB_TIP, INDEX_TIP)

    def update(self, hand: Hand | None) -> PinchReading:
        if hand is None:
            # No observation: hold state (grace handling happens upstream).
            self._streak = 0
            return PinchReading(self.pressed, self.last_ratio)

        r = self.ratio(hand)
        self.last_ratio = r
        was = self.pressed
        if not self.pressed:
            index_ok = hand.norm_dist(INDEX_TIP, INDEX_MCP) >= self.min_index_extension
            self._streak = self._streak + 1 if (r < self.on_ratio and index_ok) else 0
            if self._streak >= self.on_frames:
                self.pressed, self._streak = True, 0
        else:
            self._streak = self._streak + 1 if r > self.off_ratio else 0
            if self._streak >= self.off_frames:
                self.pressed, self._streak = False, 0
        return PinchReading(
            self.pressed, r,
            just_pressed=self.pressed and not was,
            just_released=was and not self.pressed,
        )
