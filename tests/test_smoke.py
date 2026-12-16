"""End-to-end smoke tests: drive the real App headlessly through every screen.

Two input paths are exercised:
* the mouse fallback (scripted pointer), and
* the real hand pipeline: synthetic landmark frames are fed through
  HandInput -> pinch detection -> coordinate mapping -> InteractionManager,
  exactly as frames from the camera thread would be.
"""

from pathlib import Path

import numpy as np
import pygame
import pytest

from camera.camera_manager import CameraStatus, VisionFrame
from config import Settings
from game.game_state import GameState
from game.interaction_manager import Pointer
from vision.gesture_recognizer import Gesture, GestureEvent

from conftest import make_hand

SHOTS = Path(__file__).resolve().parent.parent / "screenshots"
DT = 1 / 60


class FakeCamera:
    """Stands in for CameraManager: serves scripted VisionFrames."""

    def __init__(self):
        self.status = CameraStatus.RUNNING
        self.error_message = ""
        self.frame_id = 0
        self.hands = []
        self.t = 0.0
        y, x = np.mgrid[0:540, 0:960]
        self.image = np.dstack([(x // 4) % 256, (y // 3) % 256, np.full_like(x, 120)]).astype(np.uint8)

    def push(self, hands):
        self.frame_id += 1
        self.t += 1 / 30
        self.hands = hands

    def latest(self):
        return VisionFrame(self.frame_id, self.t, self.image, list(self.hands), 30.0, 12.0, 90.0)

    def snapshot_full(self):
        return np.ascontiguousarray(np.repeat(np.repeat(self.image, 2, 0), 2, 1)[:720, :1280])

    def stop(self):
        pass

    def restart(self, *a, **k):
        pass


@pytest.fixture
def app():
    from game.game_controller import App
    a = App(use_camera=False, settings=Settings(), headless=True)
    clock = {"t": 1000.0}
    a.time_fn = lambda: clock["t"]
    a._clock = clock
    yield a
    a.camera.stop()
    pygame.quit()


def run(app, frames=1):
    for _ in range(frames):
        app._clock["t"] += DT    # simulated time: deterministic cooldowns/holds
        app.step(DT)


def scripted_pointer(app, script):
    """Replace mouse/hand routing with a scripted pointer sequence."""
    state = {"prev": False}

    def update(dt):
        x, y, down = script()
        prev = state["prev"]
        app.pointer = Pointer(x, y, down, down and not prev, prev and not down, False, True, "mouse")
        state["prev"] = down
    app._update_pointer = update


def solve_with_pointer(app):
    """Drag every misplaced tile onto its home slot with a scripted mouse."""
    gs = app.screen
    target = {"pos": (0, 0), "down": False}
    scripted_pointer(app, lambda: (*target["pos"], target["down"]))
    board = gs.board
    ox, oy = gs.board_origin
    for piece in sorted(board.pieces, key=lambda p: p.id):
        if piece.is_placed:
            continue
        sx, sy = board.slot_center(piece.slot)
        hx, hy = board.slot_center(piece.home)
        target.update(pos=(ox + sx, oy + sy), down=False)
        run(app, 2)
        target["down"] = True
        run(app, 2)
        assert gs.im.held is piece
        for k in range(1, 9):  # glide across the board
            target["pos"] = (ox + sx + (hx - sx) * k / 8, oy + sy + (hy - sy) * k / 8)
            run(app, 1)
        target["down"] = False
        run(app, 1)
        assert piece.is_placed
        run(app, 16)  # selection cooldown


def test_full_game_with_mouse_fallback(app):
    SHOTS.mkdir(exist_ok=True)
    run(app, 5)
    pygame.image.save(app.window, SHOTS / "main_menu.png")
    app.switch(GameState.CAPTURE)
    run(app, 3)
    app.screen.on_key(pygame.K_t)          # test image (no camera)
    run(app, 30)
    pygame.image.save(app.window, SHOTS / "photo_preview.png")
    app.screen.on_key(pygame.K_RETURN)
    assert app.state == GameState.PLAYING
    run(app, 40)
    gs = app.screen
    assert not gs.board.is_complete()
    pygame.image.save(app.window, SHOTS / "game_classic.png")
    solve_with_pointer(app)
    assert gs.board.is_complete()
    assert gs.im.stats.moves >= 1 and gs.im.stats.accuracy == 1.0
    run(app, 150)
    assert app.state == GameState.VICTORY
    run(app, 60)
    pygame.image.save(app.window, SHOTS / "victory.png")


def test_game_controls_pause_hint_restart(app):
    app.settings.difficulty = "hard"
    app.start_game(np.zeros((720, 720, 3), np.uint8) + 128)
    gs = app.screen
    run(app, 5)
    gs.on_key(pygame.K_h)
    assert gs.hint_on and gs.hints_left == 2
    gs.on_key(pygame.K_SPACE)
    assert gs.paused
    run(app, 3)
    pygame.image.save(app.window, SHOTS / "paused.png")
    # Gestures: open palm resumes, fist pauses, fist again restarts
    app._dispatch_gesture(GestureEvent(Gesture.OPEN_PALM, 0))
    assert not gs.paused
    app._dispatch_gesture(GestureEvent(Gesture.FIST, 0))
    assert gs.paused
    app._dispatch_gesture(GestureEvent(Gesture.FIST, 0))
    assert not gs.paused and gs.board.correct_count() == 0
    app._dispatch_gesture(GestureEvent(Gesture.TWO_FINGERS, 0))
    assert gs.hint_on
    app._dispatch_gesture(GestureEvent(Gesture.THUMBS_UP, 0))   # global celebration
    run(app, 10)
    gs.on_escape()
    assert gs.paused
    gs.on_escape()
    assert app.state == GameState.MENU


def test_expert_has_no_hints(app):
    app.settings.difficulty = "expert"
    app.start_game(np.zeros((720, 720, 3), np.uint8))
    gs = app.screen
    gs.toggle_hint()
    assert not gs.hint_on and gs.board.grid == 6


def test_jigsaw_mode_playable(app):
    app.settings.jigsaw = True
    app.settings.difficulty = "medium"
    from camera.frame_processor import test_pattern
    app.start_game(test_pattern())
    run(app, 40)
    pygame.image.save(app.window, SHOTS / "game_jigsaw.png")
    solve_with_pointer(app)
    assert app.screen.board.is_complete()


def test_settings_screen_toggles(app):
    app.switch(GameState.SETTINGS)
    run(app, 3)
    pygame.image.save(app.window, SHOTS / "settings.png")
    before = app.settings.show_landmarks
    btn = next(b for b in app.screen.buttons.buttons if b.text == ("Off" if before else "On"))
    btn.on_click()
    assert app.settings.show_landmarks != before
    app.screen.on_escape()
    assert app.state == GameState.MENU


# --------------------------------------------------------------------------- #
# Hand pipeline end-to-end (synthetic landmarks through the real code path)
# --------------------------------------------------------------------------- #
def hand_at(app, sx, sy, pinch):
    """A synthetic hand whose thumb/index midpoint maps to screen (sx, sy)."""
    nx, ny = app.mapper.to_normalized(sx, sy)
    ref = make_hand(pinch=True).pinch_point()
    h = make_hand(pinch=pinch, offset=(nx - ref[0], ny - ref[1]))
    return h


def test_hand_pinch_drag_solves_a_tile(app):
    cam = FakeCamera()
    app.camera, app.use_camera = cam, True
    app._last_mouse_activity = -1e9
    from camera.frame_processor import test_pattern
    app.start_game(test_pattern())
    gs = app.screen
    board = gs.board
    ox, oy = gs.board_origin
    piece = next(p for p in board.pieces if not p.is_placed)
    sx, sy = board.slot_center(piece.slot)
    hx, hy = board.slot_center(piece.home)

    def frame(x, y, pinch, n=2):
        for _ in range(n):
            cam.push([hand_at(app, x, y, pinch)])
            run(app, 2)   # render runs faster than the camera

    frame(ox + sx, oy + sy, False, 8)      # hover with an open hand
    assert app.pointer.source == "hand" and app.hand.present
    frame(ox + sx, oy + sy, True, 3)       # pinch -> grab
    assert gs.im.held is piece, "pinch over a tile must select it"
    for k in range(1, 13):
        frame(ox + sx + (hx - sx) * k / 12, oy + sy + (hy - sy) * k / 12, True, 1)
    frame(ox + hx, oy + hy, True, 6)       # let the smoothing settle on the target
    frame(ox + hx, oy + hy, False, 3)      # open fingers -> release
    assert gs.im.held is None
    assert piece.is_placed, "releasing over the home slot must place the tile"
    pygame.image.save(app.window, SHOTS / "game_hand_cursor.png")


def test_hand_lost_mid_drag_returns_tile(app):
    cam = FakeCamera()
    app.camera, app.use_camera = cam, True
    app._last_mouse_activity = -1e9
    app.start_game(np.zeros((720, 720, 3), np.uint8) + 60)
    gs = app.screen
    board = gs.board
    ox, oy = gs.board_origin
    piece = next(p for p in board.pieces if not p.is_placed)
    origin = piece.slot
    sx, sy = board.slot_center(piece.slot)
    for _ in range(6):
        cam.push([hand_at(app, ox + sx, oy + sy, False)])
        run(app, 2)
    for _ in range(4):
        cam.push([hand_at(app, ox + sx, oy + sy, True)])
        run(app, 2)
    assert gs.im.held is piece
    for _ in range(40):          # hand disappears for > grace period
        cam.push([])
        run(app, 1)
    assert gs.im.held is None and piece.slot == origin


def test_open_palm_capture_flow(app):
    cam = FakeCamera()
    app.camera, app.use_camera = cam, True
    app.switch(GameState.CAPTURE)
    cs = app.screen
    # Hold an open palm until the stabiliser fires and the countdown starts.
    for _ in range(40):
        cam.push([make_hand()])
        run(app, 2)
    from ui.camera_screen import Phase
    assert cs.phase in (Phase.COUNTDOWN, Phase.PREVIEW)
    for _ in range(220):
        cam.push([])
        run(app, 1)
    assert cs.phase == Phase.PREVIEW and cs.photo.shape == (720, 720, 3)
    assert cs.photo_path is not None and cs.photo_path.exists()
    cs.on_key(pygame.K_RETURN)
    assert app.state == GameState.PLAYING
