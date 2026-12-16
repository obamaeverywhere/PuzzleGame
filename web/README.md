# Gesture Puzzle — web version

A browser port of the game: take a selfie with an open palm, then solve it by
pinching tiles in front of your webcam. Hand tracking runs locally through
MediaPipe's WebAssembly build.

Run it locally with `python3 -m http.server 8000` in this folder and open
http://localhost:8000. See the main README's **Web version** section for
deployment, and run the tests with `node --test web/tests/logic.test.mjs`.

| File | Contents |
|---|---|
| `index.html`, `style.css` | Page and start dialog |
| `js/config.js` | Tunables (thresholds, difficulty, layout) and saved settings |
| `js/vision.js` | Pinch, gestures, One Euro filter, coordinate mapping, hand input |
| `js/puzzle.js` | Derangement shuffle, board, drops, jigsaw edges |
| `js/tracker.js` | Camera + MediaPipe HandLandmarker |
| `js/audio.js` | Synthesised sound effects |
| `js/ui.js` | Canvas UI kit: panels, buttons, particles |
| `js/game.js` | App loop and screens |
| `tests/` | `node --test web/tests/logic.test.mjs` |
