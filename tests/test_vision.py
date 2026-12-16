"""Pinch detection, coordinate mapping, gesture classification & state transitions."""

from types import SimpleNamespace

import pytest

from vision.coordinate_mapper import CoordinateMapper
from vision.filters import OneEuroFilter
from vision.gesture_recognizer import Gesture, GestureStabilizer, classify
from vision.hand_input import HandInput
from vision.pinch_detector import PinchDetector

from conftest import make_hand


# ------------------------------------------------------------------ pinch
def test_pinch_ratio_is_scale_invariant():
    near = make_hand(pinch=True, scale=1.6)
    far = make_hand(pinch=True, scale=0.6)
    assert PinchDetector.ratio(near) == pytest.approx(PinchDetector.ratio(far), rel=1e-4)


def test_pinch_press_requires_consecutive_frames_and_releases_with_hysteresis():
    det = PinchDetector(on_ratio=0.3, off_ratio=0.45, on_frames=2, off_frames=2)
    open_h, pinch_h = make_hand(), make_hand(pinch=True)
    assert PinchDetector.ratio(pinch_h) < 0.3 < 0.45 < PinchDetector.ratio(open_h)

    r = det.update(pinch_h)
    assert not r.pressed                       # one frame is not enough
    r = det.update(pinch_h)
    assert r.pressed and r.just_pressed
    r = det.update(pinch_h)
    assert r.pressed and not r.just_pressed    # edge fires once
    r = det.update(open_h)
    assert r.pressed                           # one open frame is not enough
    r = det.update(open_h)
    assert not r.pressed and r.just_released


def test_pinch_hysteresis_band_holds_state():
    det = PinchDetector(on_ratio=0.3, off_ratio=0.45, on_frames=1, off_frames=1)
    det.pressed = True
    # Ratio between thresholds: neither presses nor releases (no flicker).
    det.ratio = staticmethod(lambda h: 0.38)  # type: ignore[method-assign]
    for _ in range(5):
        assert det.update(make_hand()).pressed
    det.pressed = False
    for _ in range(5):
        assert not det.update(make_hand()).pressed


def test_fist_is_not_a_pinch():
    det = PinchDetector(on_frames=1)
    fist = make_hand(fingers=("curl",) * 4, thumb="tuck")
    for _ in range(4):
        assert not det.update(fist).pressed


def test_missing_hand_holds_pinch_state():
    det = PinchDetector(on_frames=1, off_frames=1)
    det.update(make_hand(pinch=True))
    assert det.update(None).pressed


# ------------------------------------------------------------------ mapping
def test_mapper_corners_and_center():
    m = CoordinateMapper(1280, 800, 0.1, 0.2)
    assert m.to_screen(0.1, 0.2) == pytest.approx((0, 0))
    assert m.to_screen(0.9, 0.8) == pytest.approx((1279, 799))
    assert m.to_screen(0.5, 0.5) == pytest.approx((639.5, 399.5))


def test_mapper_clamps_outside_active_region():
    m = CoordinateMapper(1280, 800, 0.15, 0.15)
    assert m.to_screen(0.0, 0.0) == (0, 0)
    assert m.to_screen(1.0, 1.0) == (1279, 799)


def test_mapper_roundtrip():
    m = CoordinateMapper(1280, 800, 0.12, 0.12)
    for sx, sy in [(0, 0), (100, 700), (640, 400), (1279, 799)]:
        assert m.to_screen(*m.to_normalized(sx, sy)) == pytest.approx((sx, sy))


def test_mapper_to_rect_for_preview_overlay():
    assert CoordinateMapper.to_rect(0.5, 0.25, (100, 50, 400, 200)) == (300, 100)


def test_mapper_rejects_bad_inset():
    with pytest.raises(ValueError):
        CoordinateMapper(100, 100, 0.5, 0.1)


# ------------------------------------------------------------------ classification
@pytest.mark.parametrize("kw,expected", [
    (dict(), Gesture.OPEN_PALM),
    (dict(fingers=("curl",) * 4, thumb="tuck"), Gesture.FIST),
    (dict(fingers=("ext", "ext", "curl", "curl"), thumb="tuck"), Gesture.TWO_FINGERS),
    (dict(fingers=("curl",) * 4, thumb="up"), Gesture.THUMBS_UP),
    (dict(fingers=("ext", "curl", "curl", "curl"), thumb="tuck"), Gesture.POINT),
])
def test_classify_static_poses(kw, expected):
    assert classify(make_hand(**kw)) == expected


@pytest.mark.parametrize("scale", [0.5, 1.0, 1.5])
def test_classification_is_scale_invariant(scale):
    assert classify(make_hand(scale=scale)) == Gesture.OPEN_PALM
    assert classify(make_hand(fingers=("curl",) * 4, thumb="tuck", scale=scale)) == Gesture.FIST


def test_classification_handles_mirrored_hand():
    h = make_hand(fingers=("ext", "ext", "curl", "curl"), thumb="tuck")
    h.landmarks[:, 0] = 1.0 - h.landmarks[:, 0]   # the other hand
    assert classify(h) == Gesture.TWO_FINGERS


# ------------------------------------------------------------------ state transitions
def stab():
    return GestureStabilizer(hold={"fist": 0.5, "open_palm": 0.3},
                             cooldown={"fist": 1.0, "open_palm": 0.0})


def test_gesture_fires_once_after_hold():
    s = stab()
    assert s.update(Gesture.FIST, 0.0) == []
    assert s.update(Gesture.FIST, 0.3) == []
    ev = s.update(Gesture.FIST, 0.55)
    assert [e.gesture for e in ev] == [Gesture.FIST]
    assert s.update(Gesture.FIST, 0.9) == []       # held: no repeat
    assert s.update(Gesture.FIST, 3.0) == []


def test_gesture_flicker_resets_hold():
    s = stab()
    s.update(Gesture.FIST, 0.0)
    s.update(Gesture.NONE, 0.3)
    s.update(Gesture.FIST, 0.35)
    assert s.update(Gesture.FIST, 0.6) == []       # only 0.25s since restart
    assert s.update(Gesture.FIST, 0.9) != []


def test_gesture_cooldown_blocks_quick_refire():
    s = stab()
    s.update(Gesture.FIST, 0.0)
    assert s.update(Gesture.FIST, 0.5)
    s.update(Gesture.NONE, 0.6)
    s.update(Gesture.FIST, 0.7)
    assert s.update(Gesture.FIST, 1.3) == []        # cooldown until 1.5
    s.update(Gesture.NONE, 1.6)                     # real release: other pose >= rearm_s
    s.update(Gesture.NONE, 1.95)
    s.update(Gesture.FIST, 2.0)
    assert s.update(Gesture.FIST, 2.55)


def test_long_held_gesture_with_tracking_flicker_does_not_refire():
    # Holding a fist pauses; a one-frame dropout must not let it fire again
    # (which would restart the puzzle).
    s = stab()
    s.update(Gesture.FIST, 0.0)
    assert s.update(Gesture.FIST, 0.5)
    t = 0.5
    events = []
    while t < 6.0:
        t += 1 / 30
        label = Gesture.NONE if abs(t - 2.5) < 0.02 else Gesture.FIST
        events += s.update(label, t)
    assert events == []


def test_open_palm_without_splayed_thumb():
    # Four extended fingers with the thumb relaxed but apart from the index tip.
    h = make_hand(thumb="tuck")
    h.landmarks[4, :2] = (0.40, 0.68)
    assert classify(h) == Gesture.OPEN_PALM


def test_suppression_blocks_events_and_progress():
    s = stab()
    for t in (0.0, 0.5, 1.0):
        assert s.update(Gesture.FIST, t, suppressed=True) == []
    assert s.progress(1.0) == 0.0


def test_progress_reports_hold_fraction():
    s = stab()
    s.update(Gesture.FIST, 0.0)
    s.update(Gesture.FIST, 0.25)
    assert s.progress(0.25) == pytest.approx(0.5)


# ------------------------------------------------------------------ filter
def test_one_euro_reduces_jitter_but_tracks_motion():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.0)
    vals = [f(100 + (3 if i % 2 else -3), i / 30) for i in range(60)]
    assert max(vals[30:]) - min(vals[30:]) < 3.0      # jitter of +-3 strongly damped
    f.reset()
    out = [f(i * 10.0, i / 30) for i in range(60)]
    assert out[-1] > 450                               # follows a steady ramp


# ------------------------------------------------------------------ hand input integration
def frame(fid, hands, t):
    return SimpleNamespace(frame_id=fid, hands=hands, timestamp=t)


def test_hand_input_pinch_edges_and_lost_hand_release():
    hi = HandInput(CoordinateMapper(1280, 800))
    t = 0.0
    st = None
    pressed_seen = False
    for i in range(4):
        t += 1 / 30
        st = hi.update(frame(i, [make_hand(pinch=True)], t), t, 1 / 30)
        pressed_seen |= st.just_pressed
    assert pressed_seen and st.pinching
    # Hand vanishes: held through the grace period, then released as "lost".
    t += 0.1
    st = hi.update(frame(10, [], t), t, 0.1)
    assert st.present and not st.just_released
    t += 0.5
    st = hi.update(frame(11, [], t), t, 0.5)
    assert st.just_released and st.lost and not st.present


def test_hand_input_suppresses_gestures_while_dragging():
    hi = HandInput(CoordinateMapper(1280, 800))
    hi.drag_active = True
    events = []
    for i in range(60):
        t = i / 30
        events += hi.update(frame(i, [make_hand(fingers=("curl",) * 4, thumb="tuck")], t), t, 1 / 30).events
    assert events == []


def test_hand_input_cursor_maps_pinch_point():
    m = CoordinateMapper(1280, 800, 0.12, 0.12)
    hi = HandInput(m)
    h = make_hand(pinch=True)
    st = hi.update(frame(0, [h], 0.0), 0.0, 1 / 60)
    assert st.cursor == pytest.approx(m.to_screen(*h.pinch_point()), abs=1e-3)
