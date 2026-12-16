// Hand geometry, pinch detection, gesture recognition, cursor mapping and
// smoothing. A direct port of the tested Python modules; no DOM access, so it
// runs under Node for the unit tests.

import { VISION, GESTURES } from './config.js';

export const L = {
  WRIST: 0, THUMB_MCP: 2, THUMB_IP: 3, THUMB_TIP: 4,
  INDEX_MCP: 5, INDEX_PIP: 6, INDEX_TIP: 8, MIDDLE_MCP: 9, PINKY_MCP: 17,
};
const FINGERS = { index: [5, 6, 8], middle: [9, 10, 12], ring: [13, 14, 16], pinky: [17, 18, 20] };

export const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11],
  [11, 12], [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17],
];

/** A detected hand: 21 normalised [x, y, z] points in the *mirrored* frame. */
export class Hand {
  constructor(landmarks, aspect = 16 / 9, handedness = 'Unknown') {
    this.lm = landmarks;
    this.aspect = aspect;       // frame width / height, so distances are isotropic
    this.handedness = handedness;
  }
  dist(a, b) {
    const p = this.lm[a], q = this.lm[b];
    return Math.hypot((p[0] - q[0]) * this.aspect, p[1] - q[1]);
  }
  palmSize() {
    return Math.max(1e-6, 0.5 * (this.dist(0, 9) + this.dist(5, 17) * 1.6));
  }
  nd(a, b) { return this.dist(a, b) / this.palmSize(); }
  pinchPoint() {
    const t = this.lm[4], i = this.lm[8];
    return [(t[0] + i[0]) / 2, (t[1] + i[1]) / 2];
  }
  bboxArea() {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const [x, y] of this.lm) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    return (x1 - x0) * (y1 - y0);
  }
}

// --------------------------------------------------------------- filters
class LowPass {
  constructor() { this.v = null; }
  apply(x, a) { this.v = this.v === null ? x : a * x + (1 - a) * this.v; return this.v; }
}
const alpha = (cutoff, dt) => 1 / (1 + 1 / (2 * Math.PI * cutoff) / dt);

/** One Euro filter: smooth when slow, responsive when fast; time based. */
export class OneEuro {
  constructor(minCutoff = 1, beta = 0, dCutoff = 1) {
    Object.assign(this, { minCutoff, beta, dCutoff });
    this.reset();
  }
  reset() { this.x = new LowPass(); this.dx = new LowPass(); this.t = null; this.prev = null; }
  filter(x, t) {
    if (this.t === null) { this.t = t; this.prev = x; this.dx.apply(0, 1); return this.x.apply(x, 1); }
    const dt = Math.max(t - this.t, 1e-4);
    this.t = t;
    const edx = this.dx.apply((x - this.prev) / dt, alpha(this.dCutoff, dt));
    this.prev = x;
    return this.x.apply(x, alpha(this.minCutoff + this.beta * Math.abs(edx), dt));
  }
}

// --------------------------------------------------------------- pinch
export class PinchDetector {
  constructor(o = {}) {
    this.on = o.on ?? VISION.pinchOn;
    this.off = o.off ?? VISION.pinchOff;
    this.onFrames = o.onFrames ?? VISION.pinchOnFrames;
    this.offFrames = o.offFrames ?? VISION.pinchOffFrames;
    this.minIndex = o.minIndex ?? VISION.pinchMinIndexExtension;
    if (this.off <= this.on) throw new Error('off must exceed on (hysteresis)');
    this.pressed = false; this.streak = 0; this.lastRatio = 1;
  }
  reset() { this.pressed = false; this.streak = 0; }
  static ratio(hand) { return hand.nd(L.THUMB_TIP, L.INDEX_TIP); }
  update(hand) {
    if (!hand) { this.streak = 0; return { pressed: this.pressed, ratio: this.lastRatio }; }
    const r = PinchDetector.ratio(hand);
    this.lastRatio = r;
    const was = this.pressed;
    if (!this.pressed) {
      // A fist rests the thumb on the index finger: refuse when the index is curled tight.
      const indexOk = hand.nd(L.INDEX_TIP, L.INDEX_MCP) >= this.minIndex;
      this.streak = r < this.on && indexOk ? this.streak + 1 : 0;
      if (this.streak >= this.onFrames) { this.pressed = true; this.streak = 0; }
    } else {
      this.streak = r > this.off ? this.streak + 1 : 0;
      if (this.streak >= this.offFrames) { this.pressed = false; this.streak = 0; }
    }
    return { pressed: this.pressed, ratio: r, justPressed: this.pressed && !was, justReleased: was && !this.pressed };
  }
}

// --------------------------------------------------------------- gestures
export const G = {
  NONE: 'none', OPEN_PALM: 'open_palm', FIST: 'fist', TWO_FINGERS: 'two_fingers',
  THUMBS_UP: 'thumbs_up', POINT: 'point', PINCH: 'pinch',
};
export const GESTURE_LABEL = {
  none: '—', open_palm: 'Open palm', fist: 'Fist', two_fingers: 'Two fingers',
  thumbs_up: 'Thumbs up', point: 'Pointing', pinch: 'Pinch',
};

export function fingerStates(hand) {
  const out = {};
  for (const [name, [, pip, tip]] of Object.entries(FINGERS)) {
    const r = hand.dist(0, tip) / Math.max(hand.dist(0, pip), 1e-6);
    out[name] = r > 1.15 ? 'extended' : r < 1.0 ? 'curled' : 'neutral';
  }
  return out;
}
const thumbExtended = (h) =>
  h.nd(L.THUMB_TIP, L.INDEX_MCP) > 0.5 && h.dist(L.THUMB_TIP, L.PINKY_MCP) > h.dist(L.THUMB_IP, L.PINKY_MCP);
function thumbPointsUp(h) {
  const lm = h.lm, palm = h.palmSize();
  return lm[4][1] < Math.min(lm[5][1], lm[9][1]) - 0.35 * palm && lm[4][1] < lm[2][1] - 0.2 * palm;
}

/** Static pose of one frame. Handedness independent: distances only. */
export function classify(hand) {
  const f = fingerStates(hand);
  const ext = Object.keys(f).filter((k) => f[k] === 'extended');
  const curl = Object.keys(f).filter((k) => f[k] === 'curled');
  const thumbOut = thumbExtended(hand);
  const thumbApart = hand.nd(L.THUMB_TIP, L.INDEX_TIP) > VISION.pinchOff;
  if (ext.length === 4 && (thumbOut || thumbApart)) return G.OPEN_PALM;
  if (curl.length === 4) return thumbOut && thumbPointsUp(hand) ? G.THUMBS_UP : G.FIST;
  if (ext.length === 2 && ext.includes('index') && ext.includes('middle') &&
      curl.includes('ring') && curl.includes('pinky')) return G.TWO_FINGERS;
  if (ext.length === 1 && ext[0] === 'index' && curl.length >= 2) return G.POINT;
  return G.NONE;
}

/** Turns per-frame labels into one-shot events (hold time, cooldown, re-arm). */
export class GestureStabilizer {
  constructor(hold = GESTURES.hold, cooldown = GESTURES.cooldown, rearm = GESTURES.rearm) {
    Object.assign(this, { hold, cooldown, rearm });
    this.lastFire = {};
    this.reset();
  }
  reset() { this.current = G.NONE; this.since = 0; this.fired = false; this.blocked = null; }
  update(g, t, suppressed = false) {
    if (suppressed) g = G.NONE;
    if (g !== this.current) { this.current = g; this.since = t; this.fired = false; return []; }
    // A one-frame tracking dropout must not re-arm a gesture still being held.
    if (this.blocked && g !== this.blocked && t - this.since >= this.rearm) this.blocked = null;
    const hold = this.hold[g];
    if (hold === undefined || this.fired || g === this.blocked) return [];
    if (t - this.since < hold) return [];
    if (t - (this.lastFire[g] ?? -1e9) < (this.cooldown[g] ?? 0)) return [];
    this.fired = true; this.blocked = g; this.lastFire[g] = t;
    return [{ gesture: g, time: t }];
  }
  progress(t) {
    const hold = this.hold[this.current];
    if (!hold || this.fired || this.current === this.blocked) return 0;
    if (t - (this.lastFire[this.current] ?? -1e9) < (this.cooldown[this.current] ?? 0)) return 0;
    return Math.max(0, Math.min(1, (t - this.since) / hold));
  }
}

// --------------------------------------------------------------- mapping
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

/** Normalised camera point <-> screen. The central active region fills the screen. */
export class CoordinateMapper {
  constructor(w, h, insetX = VISION.insetX, insetY = VISION.insetY) {
    if (!(insetX >= 0 && insetX < 0.5 && insetY >= 0 && insetY < 0.5)) throw new Error('bad inset');
    Object.assign(this, { w, h, insetX, insetY });
  }
  toScreen(nx, ny) {
    const u = clamp01((nx - this.insetX) / (1 - 2 * this.insetX));
    const v = clamp01((ny - this.insetY) / (1 - 2 * this.insetY));
    return [u * (this.w - 1), v * (this.h - 1)];
  }
  toNormalized(sx, sy) {
    return [this.insetX + (sx / (this.w - 1)) * (1 - 2 * this.insetX),
            this.insetY + (sy / (this.h - 1)) * (1 - 2 * this.insetY)];
  }
}

// --------------------------------------------------------------- hand input
/**
 * Per render frame: choose the primary hand (sticky), pinch edges, filtered
 * cursor, stabilised gesture events and the hand-lost grace period.
 */
export class HandInput {
  constructor(mapper) {
    this.mapper = mapper;
    this.pinch = new PinchDetector();
    this.fx = new OneEuro(VISION.filterMinCutoff, VISION.filterBeta, VISION.filterDCutoff);
    this.fy = new OneEuro(VISION.filterMinCutoff, VISION.filterBeta, VISION.filterDCutoff);
    this.stab = new GestureStabilizer();
    this.dragActive = false;
    this.lastFrameId = -1; this.lastSeen = -1e9; this.lastPinchEnd = -1e9;
    this.target = [0, 0]; this.render = null;
    this.state = { present: false, detected: false, cursor: [0, 0], pinching: false, justPressed: false,
      justReleased: false, lost: false, gesture: G.NONE, events: [], holdProgress: 0, hands: [], primary: -1, ratio: 1 };
  }

  choosePrimary(hands) {
    if (!hands.length) return -1;
    if (this.state.present || this.pinch.pressed || this.dragActive) {
      const [cx, cy] = this.target;
      let best = 0, bd = Infinity;
      hands.forEach((h, i) => {
        const [sx, sy] = this.mapper.toScreen(...h.pinchPoint());
        const d = Math.hypot(sx - cx, sy - cy);
        if (d < bd) { bd = d; best = i; }
      });
      return best;
    }
    let best = 0;
    hands.forEach((h, i) => { if (h.bboxArea() > hands[best].bboxArea()) best = i; });
    return best;
  }

  /** frame: {id, hands, time} or null. now, dt in seconds. */
  update(frame, now, dt) {
    const st = this.state;
    st.justPressed = st.justReleased = st.lost = false;
    st.events = [];
    if (frame && frame.id !== this.lastFrameId) {
      this.lastFrameId = frame.id;
      this.onFrame(frame.hands, frame.time, now);
    } else if (!frame) { st.hands = []; st.detected = false; }

    if (!st.detected && now - this.lastSeen > VISION.handLostGrace) {
      if (this.pinch.pressed) {
        this.pinch.reset();
        st.justReleased = st.lost = true;
        this.lastPinchEnd = now;
      }
      st.present = false; st.pinching = false; st.gesture = G.NONE;
      this.fx.reset(); this.fy.reset(); this.stab.reset();
    }
    st.holdProgress = st.present ? this.stab.progress(now) : 0;
    if (!this.render) this.render = [...this.target];
    const k = 1 - Math.exp(-dt * 30);
    this.render = [this.render[0] + (this.target[0] - this.render[0]) * k,
                   this.render[1] + (this.target[1] - this.render[1]) * k];
    st.cursor = this.render;
    return st;
  }

  onFrame(hands, ts, now) {
    const st = this.state;
    st.hands = hands;
    const idx = this.choosePrimary(hands);
    st.primary = idx;
    if (idx < 0) { st.detected = false; this.pinch.update(null); return; }
    const hand = hands[idx];
    const wasPresent = st.present;
    st.detected = st.present = true;
    this.lastSeen = now;

    const r = this.pinch.update(hand);
    st.ratio = r.ratio; st.pinching = r.pressed;
    st.justPressed ||= !!r.justPressed;
    st.justReleased ||= !!r.justReleased;
    if (r.justReleased) this.lastPinchEnd = now;

    const [sx, sy] = this.mapper.toScreen(...hand.pinchPoint());
    this.target = [this.fx.filter(sx, ts), this.fy.filter(sy, ts)];
    if (!this.render || !wasPresent) this.render = [...this.target];

    const pose = r.pressed ? G.PINCH : classify(hand);
    const suppressed = r.pressed || this.dragActive || now - this.lastPinchEnd < GESTURES.postPinchSuppress;
    st.gesture = pose;
    st.events.push(...this.stab.update(pose, now, suppressed));
  }
}
