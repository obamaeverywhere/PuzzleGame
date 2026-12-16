# GESTURE PUZZLE

**YOUR HANDS. YOUR PHOTO. YOUR PUZZLE.**

A webcam puzzle game. Show an **open palm** to take a selfie. The photo is cut
into shuffled tiles, and you put it back together by **pinching** tiles with
your thumb and index finger and dragging them in mid-air. Your hand is tracked
with MediaPipe's 21-point hand landmark model.

![Main menu](screenshots/main_menu.png)
![Gameplay](screenshots/game_hand_cursor.png)

---

## Features

- **Gesture photo capture.** Hold an open palm to start a 3-second countdown,
  then the camera flashes and saves the photo. You get a preview where you
  can accept or retake it.
- **Pinch to play.**
  - The pinch threshold scales with your hand size, so it works near and far
    from the camera.
  - Hysteresis and debouncing stop the pinch from flickering on and off.
  - A tile keeps its offset from your fingers when grabbed, so it doesn't jump.
  - Cursor smoothing is time-based (One Euro filter).
  - A second hand can't steal a tile you're dragging.
  - If your hand drops out of view, the tile is held briefly before it
    returns to its slot.
- **Puzzle mechanics.**
  - Tiles swap when dropped on each other, and magnetic snapping pulls them
    into place near their correct slot.
  - Correct tiles lock in place (configurable).
  - Wrong drops get feedback: a red pulse, a shake and a sound.
  - A progress bar shows `PUZZLE COMPLETION: 5 / 9`.
- **Difficulty levels.** Easy 3×3, Medium 4×4, Hard 5×5 and Expert 6×6.
  Difficulty also sets the snap tolerance, whether correct tiles lock, and
  how many hints you get.
- **Jigsaw mode.** Pieces have real tabs and sockets cut from complementary
  masks, so neighbouring pieces fit exactly. The tests check this pixel by
  pixel.
- **Gestures.**
  - Open palm: start the capture countdown.
  - Pinch: grab and drag.
  - Fist: pause, or restart while paused.
  - Two fingers: show the hint.
  - Thumbs up: celebrate, or accept the photo.
- **Hint.** A ghost overlay of the original photo plus a thumbnail.
- **Statistics.** Time, moves, accuracy, correct placements and hints used,
  plus your best time for each difficulty and mode.
- **Audio.** Sounds are synthesised in code, so there are no audio files.
  Volume and mute are adjustable.
- **Victory screen.** Confetti, your rebuilt photo and your stats.
- **Mouse and keyboard fallback** for testing, plus a generated test image so
  you can play without a camera.

---

## Web version (play in the browser)

`web/` is a browser port of the game that anyone can play from a link. It
has no build step, no server-side code and no dependencies at runtime.

![Web version](screenshots/web_menu.png)

- **Privacy.** Hand tracking runs on the player's device, using MediaPipe's
  WebAssembly build. The camera feed and photos never leave the browser.
  Best times and settings are saved in the browser's local storage.
- **Self-contained.** The MediaPipe runtime (`web/vendor/`) and the hand model
  (`web/models/`) are served from the site itself, so nothing is loaded
  from third-party CDNs.
- **Same game.** It is the same game as the desktop version: the same gestures,
  pinch thresholds, difficulty levels, jigsaw mode, hints, stats and victory
  screen. It also supports mouse and touch, and lets you save your photo.
- **Automatic fallback.** If GPU hand tracking turns out to be slow (for
  example when WebGL is software-emulated), the game switches to the CPU
  tracker by itself.

### Run it locally

ES modules and the camera both need a web server, so opening `index.html` as
a file won't work. `localhost` counts as secure, so the camera works there.

```bash
cd web
python3 -m http.server 8000
# open http://localhost:8000
```

### Publish it (GitHub Pages)

`.github/workflows/pages.yml` runs the web tests, then deploys `web/` on
every push to `main`. One-time setup:

1. On GitHub, open the repository's **Settings → Pages**.
2. Under **Build and deployment → Source**, choose **GitHub Actions**.
3. Push to `main`, or re-run the workflow from the **Actions** tab.

The game is then live at `https://<user>.github.io/<repo>/`. Any other static
host works too (Netlify, Cloudflare Pages, Vercel): publish the `web/` folder.
It must be served over **HTTPS**, or browsers won't allow the camera.

### Web tests

```bash
node --test web/tests/logic.test.mjs   # puzzle, pinch, gestures, mapping, hand input (Node 18+)
```

Before publishing, the web version was also tested in headless Chromium.
The test fed a video of real hand photos in as a fake webcam and checked
that MediaPipe detected the hands, that the open palm started the countdown
and the capture, that the photo preview appeared, and that the puzzle could
be solved with real mouse drags through to the victory screen.

---

## Installation (Linux)

Requires **Python 3.11 or newer** (tested on 3.12 and 3.14) and a webcam.

### Arch / Manjaro / Omarchy

```bash
sudo pacman -S --needed python uv v4l-utils   # v4l-utils is optional (camera diagnostics)
cd "OpenCV Puzzle"        # the project folder
uv venv .venv
uv pip install -p .venv -r requirements.txt
.venv/bin/python main.py
```

### Ubuntu / Debian

```bash
sudo apt install python3 python3-venv v4l-utils
cd "OpenCV Puzzle"        # the project folder
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

The first launch downloads the hand model (`hand_landmarker.task`, about 7.5 MB)
into `assets/models/` if it isn't already there. To fetch it ahead of time:

```bash
.venv/bin/python scripts/download_model.py
```

### Dependency notes

- **MediaPipe Tasks API.** Recent MediaPipe releases removed the old
  `mediapipe.solutions.hands` module, so this game uses the maintained
  `HandLandmarker` Tasks API in `VIDEO` mode.
- **pygame-ce** is the actively maintained community fork of pygame and a
  drop-in replacement. It has wheels for current Python versions. Don't
  install `pygame` alongside it.
- **Use `opencv-contrib-python`, never `opencv-python`.** MediaPipe already
  depends on the contrib build, and having both packages breaks `cv2`.

---

## Running

```bash
python main.py                 # webcam + hand tracking
python main.py --mouse         # no camera: mouse/keyboard testing mode
python main.py --camera 2      # use /dev/video2
python main.py --fullscreen    # F11 toggles fullscreen at any time
python main.py --debug         # verbose logs
```

The window is 1280×800 and scales to whatever size you resize it to.

### Camera setup

1. List your cameras with `v4l2-ctl --list-devices`. The game tries
   `/dev/video0` to `/dev/video5` in order and skips devices that don't
   deliver frames, such as metadata nodes. If the wrong camera opens, choose
   one under **Settings → Camera device** or pass `--camera N`.
2. **Lighting matters.** Many UVC webcams lower their frame rate to about
   10 FPS in dim light, which makes tracking feel slow. Turn on a light that
   faces you. If you can't, enable **Settings → Low-light FPS boost**. It
   runs `v4l2-ctl -c exposure_dynamic_framerate=0`, which restores 30 FPS but
   gives a darker image. The original value is restored when the game exits.
3. If the image is almost black, the game warns *"Image is very dark — open
   the camera shutter or add light"*. Check your laptop's privacy shutter or
   camera kill switch.
4. Sit about 0.5–1.5 m from the camera so your whole hand stays in frame.
   Only the central area of the camera image (the dashed box in the game's
   preview) is mapped onto the screen. That lets you reach the screen edges
   without your hand leaving the frame.

Photos are saved to `~/.local/share/gesture-puzzle/captures/`.
`$XDG_DATA_HOME` is respected, or set `GESTURE_PUZZLE_DATA` to choose another
folder. Settings and best times are stored in the same place.

---

## How to play

1. On the main menu, pick a difficulty and a style (Classic or Jigsaw). Press
   **START GAME** by pinching it or clicking it.
2. Hold up an **open palm** until the ring fills. A 3-second countdown starts,
   so pose inside the square frame.
3. On the preview, give a **thumbs up** (or pinch **ACCEPT & PLAY**) to play.
   Hold a **fist** to retake the photo.
4. Move your hand so the cyan cursor is over a tile. **Pinch** to grab it, move
   it, and **open your fingers** to drop it.
   - Dropping a tile on or near its correct place snaps it in with a green
     flash.
   - Dropping it on another tile swaps the two. In *Bounce back* mode it
     returns to where it came from instead.
5. When every tile is in place, you get the victory screen with your time,
   moves, accuracy and best time.

### Gesture controls

| Gesture | Where | Action |
|---|---|---|
| Open palm (hold ~0.5 s) | Capture screen | Start the 3-second photo countdown |
| Open palm | Paused | Resume |
| Pinch (thumb + index) | Everywhere | Grab / drag / drop tiles; press buttons |
| Fist (hold ~0.8 s) | Playing | Pause |
| Fist (hold again) | Paused | Restart (reshuffle) |
| Fist | Countdown / preview | Cancel the countdown / retake the photo |
| Two fingers (index + middle) | Playing | Toggle the reference hint |
| Thumbs up | Preview | Accept the photo |
| Thumbs up | Anywhere else | Celebration burst |

While you hold a gesture, an amber ring around the cursor shows how long
until it triggers. Gestures are **ignored while you pinch or drag**, and for
half a second after you let go, so they can't interfere with moving tiles.

### Keyboard and mouse fallback

| Key | Action |
|---|---|
| `ESC` | Back / pause (in game) / exit (on the menu) |
| `SPACE` | Pause / resume |
| `R` | Restart puzzle (in game), retake photo (on the preview) |
| `H` | Toggle hint |
| `C` | Start or cancel the countdown without a gesture |
| `T` | Use the generated test image instead of a photo |
| `ENTER` | Start / accept / play again |
| `L` | Toggle hand landmark drawing |
| `M` | Mute |
| `F3` | Performance overlay |
| `F11` | Fullscreen |

The mouse works anywhere: click to press, drag tiles with the left button.
It takes over automatically while you use it, and the hand takes back
control two seconds after the mouse goes idle.

### Difficulty presets

| Level | Grid | Snap tolerance | Lock correct tiles | Hints |
|---|---|---|---|---|
| Easy | 3×3 | 60 % of a tile | yes | unlimited |
| Medium | 4×4 | 50 % | yes | unlimited |
| Hard | 5×5 | 40 % | no | 3 (5 s each) |
| Expert | 6×6 | 33 % | no | none |

**Settings → Lock correct pieces** overrides the preset: *Auto* follows the
table, or choose *Always* or *Never*.

---

## Architecture

```
main.py                     CLI entry point
config.py                   all tunables: paths, layout, colours, difficulty, vision thresholds, persisted Settings
camera/
  camera_manager.py         background thread: capture -> mirror -> MediaPipe -> latest-frame mailbox; reconnects
  frame_processor.py        mirror/resize/brightness/photo crop + save, generated test image
vision/
  hand_tracker.py           MediaPipe HandLandmarker (Tasks API, VIDEO mode); model download
  landmarks.py              landmark indices, Hand geometry (palm-normalised distances)
  pinch_detector.py         normalised pinch with hysteresis, debouncing and a fist guard
  gesture_recognizer.py     handedness-independent pose classifier + GestureStabilizer (hold/cooldown)
  coordinate_mapper.py      camera <-> screen mapping with active-region inset
  filters.py                One Euro filter
  hand_input.py             primary-hand choice, cursor, pinch edges, grace period, gesture events
puzzle/
  puzzle_piece.py           PuzzlePiece: id, home, slot, image, selected/locked, render position
  puzzle_generator.py       crop/resize, split, derangement shuffle
  jigsaw_generator.py       shared-edge tab curves -> exact complementary masks
  puzzle_manager.py         PuzzleBoard: slots, swap, magnetic drop, locking, completion
game/
  game_controller.py        App: window, 60 FPS loop, pointer arbitration (hand/mouse), overlays
  game_state.py             GameState + allowed transitions, Session
  interaction_manager.py    Pointer -> grab/drag/drop + slot animations + stats
  statistics.py             GameStats, persisted best times
ui/                         theme (design tokens, glass panels, glow text), widgets, one module per screen
effects/                    particles, easing/tweens/flash/pulse/shake, synthesised sounds
tests/                      pytest suite (no webcam needed)
```

### Key design decisions

- **The camera never blocks rendering.** One worker thread owns the webcam
  and the landmarker. It publishes immutable `VisionFrame`s into a one-slot
  mailbox protected by a lock. The renderer runs at 60 FPS whatever the
  camera rate (10–30 FPS) and only converts a camera frame to a texture when
  a new one arrives. Hand detection runs on a 640-pixel-wide downscaled copy;
  the full-resolution frame is kept only so the photo can be cropped from it.
- **The frame is mirrored before detection.** The landmarks then already match
  the mirrored preview, so no coordinate flipping is needed anywhere.
  Gesture classification compares distances only, never left versus right,
  so either hand works.
- **Pinch = thumb-to-index distance divided by palm size.** Palm size averages
  the wrist-to-middle-knuckle and index-to-pinky-knuckle spans, so the
  threshold doesn't change with hand distance or rotation. The pinch presses
  below 0.26 and releases above 0.33, and each change needs two consecutive
  frames. In a fist the thumb rests against the index finger, so a pinch is
  refused when the index fingertip is curled into the palm.
- **The thresholds are calibrated on real landmarks**, measured by running
  MediaPipe on photos of real hands. They have not yet been tuned on a live
  session.

  | Hand | Measured value |
  |---|---|
  | OK-sign / pinch photos | pinch ratio 0.18–0.20, index extension 0.62–0.86 |
  | Relaxed open hands | pinch ratio 0.37–0.46 |
  | Fists | index extension 0.30–0.39 (guard: 0.42) |

  Press **F3** in the game to see your live pinch ratio next to the
  thresholds, and adjust `VisionConfig` in `config.py` if needed.
- **The cursor is the midpoint between thumb and index tips.** It goes through
  a One Euro filter (time-based, so it behaves the same at any camera FPS),
  then a light render-rate interpolation for smooth 60 FPS motion.
- **Hand and mouse share one input path.** Both become a `Pointer`, so the
  mouse fallback exercises exactly the same interaction code as the hand.
  The pointer source never switches in the middle of a drag.
- **Shuffling uses a derangement.** Every piece always occupies a slot, so any
  arrangement can be solved by swaps. The shuffle therefore only needs to
  avoid a partly solved start, and a derangement guarantees **no piece starts
  in its home slot**.
- **Jigsaw edges are shared.** Each interior edge's tab curve is generated
  once, in image coordinates, and both neighbouring pieces trace that same
  curve. All outlines are rasterised into one shared label image, so every
  pixel belongs to exactly one piece, with no gaps and no overlaps.

---

## Testing

```bash
.venv/bin/python -m pytest
```

The suite has 173 tests and needs no webcam; it uses SDL's dummy video and
audio drivers. It covers:

- image splitting and reassembly
- derangement shuffles (no fixed points, bijective) for every grid size
- solvability of every grid size in both modes
- correct-position detection, swapping, magnetic snapping, strict mode, locking
- jigsaw masks partitioning the image exactly
- pinch hysteresis and debouncing, scale invariance, fist rejection
- coordinate mapping (corners, clamping, round trip)
- gesture classification on synthetic hands (including the mirrored hand)
- the gesture state machine (hold, flicker reset, cooldown, suppression)
- the One Euro filter
- **end-to-end runs of the real `App`:**
  - a full game with the mouse fallback
  - a full jigsaw game
  - pause, hint and restart through gestures
  - open-palm capture through the countdown to a saved photo
  - pinch-dragging a tile to its home slot through the complete hand pipeline
    (synthetic landmark frames → pinch detector → mapper → board)
  - a hand lost mid-drag

The end-to-end tests also write the screenshots in `screenshots/`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "No camera found" | Check `ls /dev/video*` and that your user is in the `video` group (`groups`). Close other apps using the camera. Try `--camera N`. |
| The preview is black / "very dark" | Open the privacy shutter, turn on a light, check the camera's hardware switch. |
| Tracking is laggy, the camera shows about 10 FPS | It's too dark (auto-exposure lowers the FPS). Add light, or enable *Low-light FPS boost*. |
| "Hand tracking unavailable" | Usually the model download failed. Run `scripts/download_model.py`, or download the URL in `config.py` to `assets/models/hand_landmarker.task`. |
| Pinch doesn't register | Face your palm toward the camera so the thumb and index tips are visible, and touch the fingertips together firmly. Press F3 to see the live pinch ratio: it must drop below `pinch_on_ratio`. |
| Pinch releases by itself | Keep your hand inside the frame (the dashed box in the preview is the active area). If F3 shows the ratio rising above `pinch_off_ratio` while you pinch, raise that value in `config.py`. |
| Tiles won't drop when I open my fingers | Open your fingers wider, or lower `pinch_off_ratio` slightly. |
| Open palm isn't detected | Spread all five fingers and face your palm to the camera. The amber ring fills while you hold the gesture. |
| The wrong camera opens (an IR camera, for example) | Settings → Camera device, or `--camera N`. |
| No sound | Check that PipeWire/PulseAudio is running. The game keeps running silently if audio can't start. Press `M` to toggle mute. |
| `ImportError: cv2` after installing extras | Uninstall `opencv-python` and keep only `opencv-contrib-python` (installed by MediaPipe). |
| The window is too small or too large | Resize it freely, or press F11 for fullscreen. Rendering scales automatically. |

---

## Tuning

Every threshold lives in `config.py`:

- `VisionConfig`: pinch on/off ratios, debounce frames, cursor filter,
  active-region inset, grace period
- `GestureTiming`: hold times and cooldowns for each gesture, countdown length
- `DIFFICULTIES`: grid size, snap tolerance, locking, hints

Fonts placed in `assets/fonts/` as `display.ttf`, `body.ttf` and `mono.ttf`
replace the system fonts.
