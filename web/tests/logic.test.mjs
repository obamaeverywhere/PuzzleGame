// Unit tests for the browser game's pure logic: `node --test web/tests`
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { derangement, makeRng, OUTCOME, PuzzleBoard, JigsawLayout } from '../js/puzzle.js';
import {
  Hand, PinchDetector, classify, G, GestureStabilizer, CoordinateMapper, HandInput, OneEuro,
} from '../js/vision.js';

// ---------------------------------------------------------------- synthetic hands
const MCPS = { index: [0.44, 0.60], middle: [0.50, 0.58], ring: [0.55, 0.60], pinky: [0.60, 0.63] };
const BASE = { index: 5, middle: 9, ring: 13, pinky: 17 };
function makeHand({ fingers = ['ext', 'ext', 'ext', 'ext'], thumb = 'out', pinch = false, offset = [0, 0], scale = 1 } = {}) {
  const lm = Array.from({ length: 21 }, () => [0, 0, 0]);
  lm[0] = [0.5, 0.8, 0];
  Object.entries(MCPS).forEach(([name, [mx, my]], i) => {
    const b = BASE[name];
    lm[b] = [mx, my, 0];
    const ys = fingers[i] === 'ext' ? [-0.08, -0.13, -0.17] : [-0.06, -0.02, 0.03];
    ys.forEach((dy, k) => { lm[b + 1 + k] = [mx, my + dy, 0]; });
  });
  const thumbs = {
    out: [[0.42, 0.76], [0.37, 0.71], [0.33, 0.66], [0.29, 0.62]],
    up: [[0.43, 0.72], [0.40, 0.62], [0.40, 0.52], [0.40, 0.44]],
    tuck: [[0.44, 0.76], [0.42, 0.70], [0.45, 0.66], [0.48, 0.64]],
  }[thumb];
  thumbs.forEach((p, i) => { lm[i + 1] = [...p, 0]; });
  if (pinch) { lm[8] = [0.32, 0.55, 0]; lm[7] = [0.36, 0.52, 0]; lm[6] = [0.41, 0.53, 0]; lm[4] = [0.325, 0.565, 0]; }
  for (const p of lm) { p[0] = (p[0] - 0.5) * scale + 0.5 + offset[0]; p[1] = (p[1] - 0.5) * scale + 0.5 + offset[1]; }
  return new Hand(lm, 1);
}

// ---------------------------------------------------------------- puzzle
test('derangement: permutation with no fixed points', () => {
  const rng = makeRng(1);
  for (const n of [4, 9, 16, 25, 36]) for (let i = 0; i < 200; i++) {
    const p = derangement(n, rng);
    assert.deepEqual([...p].sort((a, b) => a - b), [...Array(n).keys()]);
    assert.ok(p.every((v, j) => v !== j));
  }
  assert.throws(() => derangement(1, rng));
});

test('every grid size starts unsolved and is solvable by drops', () => {
  for (const jigsaw of [false, true]) for (const grid of [3, 4, 5, 6]) for (let seed = 0; seed < 10; seed++) {
    const b = new PuzzleBoard({ grid, size: grid * 100, jigsaw, rng: makeRng(seed) });
    assert.equal(b.correctCount(), 0);
    assert.equal(new Set(b.pieces.map((p) => p.slot.join())).size, grid * grid);
    for (const p of b.pieces) if (!b.isPlaced(p)) assert.equal(b.drop(p, ...b.slotCenter(p.home)).outcome, OUTCOME.CORRECT);
    assert.ok(b.isComplete());
  }
});

test('swap, magnetic snap, strict mode, locking, off-board return', () => {
  const b = new PuzzleBoard({ grid: 3, size: 600, snap: 0.6, rng: makeRng(7) });
  const p4 = b.pieces[4];                       // home (1,1), centre (300,300)
  assert.equal(b.drop(p4, 410, 300).outcome, OUTCOME.CORRECT); // over (1,2) but magnetic
  assert.ok(p4.locked);
  const other = b.pieces.find((p) => !b.isPlaced(p) && !(p.home[0] === 1 && p.home[1] === 1));
  const origin = other.slot;
  assert.equal(b.drop(other, 300, 300).outcome, OUTCOME.REJECTED); // locked occupant
  assert.deepEqual(other.slot, origin);
  assert.equal(b.drop(other, -10, -10).outcome, OUTCOME.RETURNED);

  const s = new PuzzleBoard({ grid: 3, size: 600, snap: 0.2, strict: true, rng: makeRng(3) });
  const q = s.pieces.find((p) => !(p.slot[0] === 0 && p.slot[1] === 0) && !(p.home[0] === 0 && p.home[1] === 0));
  assert.equal(s.drop(q, 100, 100).outcome, OUTCOME.REJECTED);

  const w = new PuzzleBoard({ grid: 3, size: 600, snap: 0.2, rng: makeRng(5) });
  const r = w.pieces.find((p) => !(p.slot[0] === 0 && p.slot[1] === 0) && !(p.home[0] === 0 && p.home[1] === 0));
  const occ = w.pieceAtSlot([0, 0]), from = r.slot;
  const res = w.drop(r, 100, 100);
  assert.equal(res.outcome, OUTCOME.SWAPPED);
  assert.deepEqual(r.slot, [0, 0]); assert.deepEqual(occ.slot, from);
});

test('reshuffle is unsolved again', () => {
  const b = new PuzzleBoard({ grid: 4, size: 400, rng: makeRng(2) });
  for (const p of b.pieces) if (!b.isPlaced(p)) b.swap(p.slot, p.home);
  assert.ok(b.isComplete());
  b.reshuffle(makeRng(9));
  assert.equal(b.correctCount(), 0);
});

test('jigsaw neighbours share identical edge curves', () => {
  const lay = new JigsawLayout(4, makeRng(4));
  const t = 100;
  const a = lay.outline(1, 1, t), right = lay.outline(1, 2, t);
  const onLine = (pts, x) => pts.filter(([px, py]) => Math.abs(py - 150) < 50 && Math.abs(px - x) < 30);
  // Points of the shared vertical edge x≈200 must coincide exactly.
  const keyOf = ([x, y]) => `${x.toFixed(6)},${y.toFixed(6)}`;
  const ka = new Set(onLine(a, 200).map(keyOf));
  const shared = onLine(right, 200).map(keyOf).filter((k) => ka.has(k));
  assert.ok(shared.length >= 20, `only ${shared.length} shared points`);
});

// ---------------------------------------------------------------- vision
test('pinch ratio is scale invariant; hysteresis + debounce', () => {
  assert.ok(Math.abs(PinchDetector.ratio(makeHand({ pinch: true, scale: 1.6 })) -
    PinchDetector.ratio(makeHand({ pinch: true, scale: 0.6 }))) < 1e-6);
  const d = new PinchDetector({ on: 0.26, off: 0.33 });
  const open = makeHand(), pin = makeHand({ pinch: true });
  assert.ok(!d.update(pin).pressed);
  assert.ok(d.update(pin).justPressed);
  assert.ok(d.update(open).pressed);
  assert.ok(d.update(open).justReleased);
});

test('fist is never a pinch', () => {
  const d = new PinchDetector({ onFrames: 1 });
  const fist = makeHand({ fingers: ['curl', 'curl', 'curl', 'curl'], thumb: 'tuck' });
  for (let i = 0; i < 4; i++) assert.ok(!d.update(fist).pressed);
});

test('pose classification', () => {
  assert.equal(classify(makeHand()), G.OPEN_PALM);
  assert.equal(classify(makeHand({ fingers: ['curl', 'curl', 'curl', 'curl'], thumb: 'tuck' })), G.FIST);
  assert.equal(classify(makeHand({ fingers: ['ext', 'ext', 'curl', 'curl'], thumb: 'tuck' })), G.TWO_FINGERS);
  assert.equal(classify(makeHand({ fingers: ['curl', 'curl', 'curl', 'curl'], thumb: 'up' })), G.THUMBS_UP);
  assert.equal(classify(makeHand({ fingers: ['ext', 'curl', 'curl', 'curl'], thumb: 'tuck' })), G.POINT);
  const mirrored = makeHand({ fingers: ['ext', 'ext', 'curl', 'curl'], thumb: 'tuck' });
  for (const p of mirrored.lm) p[0] = 1 - p[0];
  assert.equal(classify(mirrored), G.TWO_FINGERS);
});

test('stabiliser: hold, single fire, cooldown, flicker cannot re-arm', () => {
  const s = new GestureStabilizer({ fist: 0.5 }, { fist: 1.0 }, 0.3);
  s.update(G.FIST, 0);
  assert.equal(s.update(G.FIST, 0.3).length, 0);
  assert.equal(s.update(G.FIST, 0.55).length, 1);
  let events = 0;
  for (let t = 0.6; t < 6; t += 1 / 30) events += s.update(Math.abs(t - 2.5) < 0.02 ? G.NONE : G.FIST, t).length;
  assert.equal(events, 0);
});

test('mapper corners, clamping, round trip', () => {
  const m = new CoordinateMapper(1280, 800, 0.1, 0.2);
  assert.deepEqual(m.toScreen(0.1, 0.2), [0, 0]);
  assert.deepEqual(m.toScreen(0, 0), [0, 0]);
  const [x, y] = m.toScreen(...m.toNormalized(640, 300));
  assert.ok(Math.abs(x - 640) < 1e-6 && Math.abs(y - 300) < 1e-6);
});

test('One Euro damps jitter', () => {
  const f = new OneEuro(1, 0);
  const v = [];
  for (let i = 0; i < 60; i++) v.push(f.filter(100 + (i % 2 ? 3 : -3), i / 30));
  assert.ok(Math.max(...v.slice(30)) - Math.min(...v.slice(30)) < 3);
});

test('hand input: pinch edges and release when the hand is lost', () => {
  const hi = new HandInput(new CoordinateMapper(1280, 800));
  let t = 0, pressed = false, st;
  for (let i = 0; i < 4; i++) { t += 1 / 30; st = hi.update({ id: i, hands: [makeHand({ pinch: true })], time: t }, t, 1 / 30); pressed ||= st.justPressed; }
  assert.ok(pressed && st.pinching);
  t += 0.1; st = hi.update({ id: 10, hands: [], time: t }, t, 0.1);
  assert.ok(st.present && !st.justReleased);
  t += 0.5; st = hi.update({ id: 11, hands: [], time: t }, t, 0.5);
  assert.ok(st.justReleased && st.lost && !st.present);
});

export { makeHand };
