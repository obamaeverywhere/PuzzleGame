// GESTURE PUZZLE (web): app loop, input arbitration and the five screens.

import {
  W, H, BOARD_SIZE, BOARD_POS, PHOTO_SIZE, CROP_FRACTION, COLORS as C, DIFFICULTIES, VISION, GESTURES,
  difficultyByKey, loadSettings, saveSettings, lockEnabled,
} from './config.js';
import { CoordinateMapper, HandInput, HAND_CONNECTIONS, G, GESTURE_LABEL } from './vision.js';
import { PuzzleBoard, OUTCOME, PAD_RATIO } from './puzzle.js';
import { Tracker, STATUS } from './tracker.js';
import { Sound } from './audio.js';
import {
  text, glowText, panel, ring, dot, rgba, makeBackground, Button, Particles, Ambient, Effects, easeOutBack, clamp,
} from './ui.js';

const fmtTime = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const MOUSE_IDLE = 2.0;

// ------------------------------------------------------------------ stats
class Stats {
  constructor(clock) {
    this.clock = clock;
    Object.assign(this, { moves: 0, correctPlacements: 0, correctDrops: 0, attempts: 0, hints: 0 });
    this.start = clock(); this.pausedAt = null; this.pausedTotal = 0; this.finishedAt = null;
  }
  pause() { if (this.pausedAt === null && this.finishedAt === null) this.pausedAt = this.clock(); }
  resume() { if (this.pausedAt !== null) { this.pausedTotal += this.clock() - this.pausedAt; this.pausedAt = null; } }
  finish() { this.resume(); this.finishedAt ??= this.clock(); }
  get elapsed() { return Math.max(0, (this.finishedAt ?? this.pausedAt ?? this.clock()) - this.start - this.pausedTotal); }
  get accuracy() { return this.attempts ? this.correctDrops / this.attempts : 1; }
}

const BEST_KEY = 'gesture-puzzle-best';
function readBest() { try { return JSON.parse(localStorage.getItem(BEST_KEY) || '{}'); } catch { return {}; } }
function bestTime(diff, jigsaw) { return readBest()[`${diff}:${jigsaw ? 'jigsaw' : 'classic'}`] ?? null; }
function recordBest(diff, jigsaw, secs) {
  const b = readBest(), k = `${diff}:${jigsaw ? 'jigsaw' : 'classic'}`;
  const isBest = b[k] === undefined || secs < b[k];
  if (isBest) b[k] = Math.round(secs * 100) / 100;
  try { localStorage.setItem(BEST_KEY, JSON.stringify(b)); } catch { /* ignore */ }
  return isBest;
}

function testPattern(size = PHOTO_SIZE) {
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d');
  const grad = g.createLinearGradient(0, 0, size, size);
  ['#ff3d7f', '#ffb13d', '#3dffb0', '#3db6ff', '#9b3dff'].forEach((col, i) => grad.addColorStop(i / 4, col));
  g.fillStyle = grad; g.fillRect(0, 0, size, size);
  const rad = g.createRadialGradient(size * 0.3, size * 0.3, 0, size * 0.3, size * 0.3, size * 0.7);
  rad.addColorStop(0, 'rgba(255,255,255,0.55)'); rad.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = rad; g.fillRect(0, 0, size, size);
  for (let i = 1; i < 5; i++) {
    g.beginPath(); g.arc(size / 2, size / 2, (i * size) / 10, 0, 7);
    g.strokeStyle = i % 2 ? '#fff' : '#14142a'; g.lineWidth = 6; g.stroke();
  }
  g.font = `900 ${size / 7.5}px "Inter","Noto Sans",system-ui,sans-serif`;
  g.textAlign = 'center'; g.fillStyle = '#fff';
  g.fillText('GESTURE', size / 2, size * 0.44); g.fillText('PUZZLE', size / 2, size * 0.66);
  return c;
}

// ================================================================== App
class App {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.settings = loadSettings();
    this.sound = new Sound(this.settings.volume, this.settings.muted);
    this.tracker = new Tracker();
    this.mapper = new CoordinateMapper(W, H);
    this.handInput = new HandInput(this.mapper);
    this.hand = this.handInput.state;
    this.pointer = { x: 0, y: 0, pressed: false, justPressed: false, justReleased: false, cancelled: false, visible: false, source: 'none' };
    this.mouse = { x: 0, y: 0, down: false, prevDown: false, inside: false, last: -1e9 };
    this.particles = new Particles();
    this.ambient = new Ambient();
    this.fx = new Effects();
    this.bg = makeBackground();
    this.photo = null;           // canvas
    this.fps = 0; this._fpsAcc = 0; this._fpsN = 0;
    this.now = performance.now() / 1000;
    this.cameraEnabled = false;
    this.screens = { menu: new Menu(this), settings: new SettingsScreen(this), capture: new Capture(this),
      game: new Game(this), victory: new Victory(this) };
    this.screen = this.screens.menu;
    this.screen.enter();
    this.resize();
    this.bindInput();
    this.last = performance.now();
    requestAnimationFrame((t) => this.loop(t));
  }

  clock = () => performance.now() / 1000;

  switch(name, opts = {}) { this.screen.exit?.(); this.screen = this.screens[name]; this.screen.enter(opts); }

  enableCamera() { this.cameraEnabled = true; this.tracker.start(); }

  startGame(photo) { this.photo = photo; this.switch('game', { newBoard: true }); }

  toast(str, x = W / 2, y = H / 2, color = C.cyan, size = 28) { this.fx.add({ kind: 'text', dur: 1.1, text: str, x, y, color, size }); }
  flash(color = '#fff', dur = 0.45) { this.fx.add({ kind: 'flash', dur, color }); }
  celebrate(x = this.pointer.x, y = this.pointer.y) {
    this.particles.burst(x, y, { n: 60, speed: 380 });
    this.toast('Nice!', x, y - 30, C.amber, 32);
    this.sound.play('cheer');
  }

  // --------------------------------------------------------------- input
  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const scale = Math.min(window.innerWidth / W, window.innerHeight / H);
    this.canvas.style.width = `${W * scale}px`;
    this.canvas.style.height = `${H * scale}px`;
    this.canvas.width = Math.round(W * scale * dpr);
    this.canvas.height = Math.round(H * scale * dpr);
    this.pixelScale = (W * scale * dpr) / W;
  }

  toLogical(e) {
    const r = this.canvas.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * W, ((e.clientY - r.top) / r.height) * H];
  }

  bindInput() {
    window.addEventListener('resize', () => this.resize());
    const m = this.mouse;
    const move = (e) => { [m.x, m.y] = this.toLogical(e); m.inside = true; m.last = this.now; };
    this.canvas.addEventListener('pointermove', move);
    this.canvas.addEventListener('pointerdown', (e) => { move(e); m.down = true; this.canvas.setPointerCapture(e.pointerId); this.sound.unlock(); });
    this.canvas.addEventListener('pointerup', (e) => { move(e); m.down = false; });
    this.canvas.addEventListener('pointercancel', () => { m.down = false; });
    this.canvas.addEventListener('pointerleave', () => { if (!m.down) m.inside = false; });
    window.addEventListener('keydown', (e) => {
      this.sound.unlock();
      if (['Space', 'ArrowUp', 'ArrowDown'].includes(e.code)) e.preventDefault();
      if (e.repeat) return;
      if (e.code === 'Escape') this.screen.onEscape?.();
      else if (e.code === 'KeyL') { this.settings.showLandmarks = !this.settings.showLandmarks; saveSettings(this.settings); }
      else if (e.code === 'KeyM') {
        this.sound.muted = this.settings.muted = !this.settings.muted; saveSettings(this.settings);
        this.toast(this.sound.muted ? 'Muted' : 'Sound on', W / 2, H / 2, C.cyan, 22);
      } else if (e.code === 'F3') { e.preventDefault(); this.settings.showFps = !this.settings.showFps; saveSettings(this.settings); }
      else if (e.code === 'KeyF') this.toggleFullscreen();
      else this.screen.onKey?.(e.code);
    });
  }

  toggleFullscreen() {
    try { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); } catch { /* ignore */ }
  }

  updatePointer(dt) {
    const m = this.mouse;
    const mp = { x: m.x, y: m.y, pressed: m.down, justPressed: m.down && !m.prevDown, justReleased: m.prevDown && !m.down,
      cancelled: false, visible: m.inside, source: 'mouse' };
    m.prevDown = m.down;

    const frame = this.cameraEnabled ? this.tracker.poll() : null;
    this.hand = this.handInput.update(frame, this.now, dt);
    const h = this.hand, prev = this.pointer;
    const mouseActive = m.down || mp.justReleased || this.now - m.last < MOUSE_IDLE;
    // Never switch source mid-drag; hand is primary, mouse takes over while used.
    let useHand;
    if (prev.source === 'hand' && prev.pressed && h.present) useHand = true;
    else if (prev.source === 'mouse' && (prev.pressed || m.down)) useHand = false;
    else useHand = h.present && (!mouseActive || h.justPressed);

    if (useHand) {
      this.pointer = { x: h.cursor[0], y: h.cursor[1], pressed: h.pinching, justPressed: h.justPressed,
        justReleased: h.justReleased, cancelled: h.lost, visible: true, source: 'hand' };
    } else if (prev.source === 'hand' && prev.pressed) {
      this.pointer = { ...prev, pressed: false, justPressed: false, justReleased: true, cancelled: true, visible: false, source: 'none' };
    } else {
      this.pointer = mp;
    }
    this.canvas.style.cursor = this.pointer.source === 'hand' ? 'none' : 'default';
    for (const ev of h.events) if (!this.screen.onGesture?.(ev) && ev.gesture === G.THUMBS_UP) this.celebrate();
  }

  // --------------------------------------------------------------- loop
  loop(t) {
    const dt = Math.min((t - this.last) / 1000, 0.1);
    this.last = t;
    this.now = t / 1000;
    this._fpsAcc += dt; this._fpsN++;
    if (this._fpsAcc >= 0.5) { this.fps = this._fpsN / this._fpsAcc; this._fpsAcc = 0; this._fpsN = 0; }
    try {
      this.step(dt);
    } catch (e) { console.error(e); }
    requestAnimationFrame((tt) => this.loop(tt));
  }

  step(dt) {
    this.updatePointer(dt);
    this.ambient.update(dt); this.particles.update(dt); this.fx.update(dt);
    this.screen.update(dt);
    const ctx = this.ctx;
    ctx.setTransform(this.pixelScale, 0, 0, this.pixelScale, 0, 0);
    ctx.drawImage(this.bg, 0, 0);
    this.ambient.draw(ctx);
    this.screen.draw(ctx);
    this.particles.draw(ctx);
    this.fx.draw(ctx);
    this.drawCursor(ctx);
    if (this.settings.showFps) this.drawFps(ctx);
  }

  drawCursor(ctx) {
    const p = this.pointer;
    if (p.source !== 'hand' || !p.visible) return;
    const pin = this.hand.pinching, color = pin ? C.pink : C.cyan, r = pin ? 13 : 20;
    ctx.save();
    ctx.fillStyle = rgba(color, 0.18);
    ctx.beginPath(); ctx.arc(p.x, p.y, r + 10, 0, 7); ctx.fill();
    ctx.strokeStyle = color; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, 7); ctx.stroke();
    ctx.fillStyle = '#fff';
    ctx.beginPath(); ctx.arc(p.x, p.y, pin ? 6 : 3, 0, 7); ctx.fill();
    ctx.restore();
    ring(ctx, p.x, p.y, r + 9, this.hand.holdProgress, C.amber, 4);
    const g = this.hand.gesture;
    if (g !== G.NONE && g !== G.POINT) text(ctx, GESTURE_LABEL[g], p.x, p.y + r + 10, { size: 13, weight: 700, color, align: 'center' });
  }

  drawFps(ctx) {
    const parts = [`${this.fps.toFixed(0)} FPS`];
    if (this.tracker.ready) parts.push(`cam ${this.tracker.camFps.toFixed(1)}`, `track ${this.tracker.detectMs.toFixed(1)}ms ${this.tracker.delegate}`);
    if (this.hand.present) parts.push(`pinch ${this.hand.ratio.toFixed(2)} (on<${VISION.pinchOn} off>${VISION.pinchOff})`);
    text(ctx, parts.join('  ·  '), W - 12, H - 8, { size: 12, mono: true, color: C.dim, align: 'right', base: 'bottom' });
  }

  /** Live camera + landmarks inside a rect. Returns false when there is no feed. */
  cameraView(ctx, x, y, w, h, { activeRegion = false } = {}) {
    ctx.save();
    ctx.fillStyle = '#000';
    ctx.beginPath(); ctx.roundRect(x, y, w, h, 10); ctx.fill(); ctx.clip();
    const r = this.tracker.draw(ctx, x, y, w, h);
    if (!r) { ctx.restore(); return false; }
    const [dx, dy, dw, dh] = r;
    if (activeRegion) {
      ctx.setLineDash([10, 10]); ctx.strokeStyle = rgba(C.cyan, 0.5); ctx.lineWidth = 2;
      ctx.strokeRect(dx + VISION.insetX * dw, dy + VISION.insetY * dh, (1 - 2 * VISION.insetX) * dw, (1 - 2 * VISION.insetY) * dh);
      ctx.setLineDash([]);
    }
    if (this.settings.showLandmarks) {
      this.hand.hands.forEach((hand, i) => {
        const primary = i === this.hand.primary, col = primary ? C.cyan : C.purple;
        const pts = hand.lm.map(([nx, ny]) => [dx + nx * dw, dy + ny * dh]);
        ctx.strokeStyle = col; ctx.lineWidth = 2;
        ctx.beginPath();
        for (const [a, b] of HAND_CONNECTIONS) { ctx.moveTo(...pts[a]); ctx.lineTo(...pts[b]); }
        ctx.stroke();
        pts.forEach(([px, py], j) => {
          ctx.fillStyle = j === 4 || j === 8 ? '#fff' : col;
          ctx.beginPath(); ctx.arc(px, py, j === 4 || j === 8 ? 5 : 3, 0, 7); ctx.fill();
        });
        if (primary && this.hand.pinching) {
          ctx.strokeStyle = C.pink; ctx.beginPath();
          ctx.arc((pts[4][0] + pts[8][0]) / 2, (pts[4][1] + pts[8][1]) / 2, 9, 0, 7); ctx.stroke();
        }
      });
    }
    ctx.restore();
    return true;
  }

  cameraStatus() {
    const t = this.tracker;
    if (!this.cameraEnabled) return ['Camera off — mouse mode', C.amber];
    if (t.status !== 'running') return [STATUS[t.status], ['denied', 'notfound', 'error', 'unsupported'].includes(t.status) ? C.red : C.amber];
    if (t.brightness < VISION.darkThreshold) return ['Camera very dark — lens covered?', C.amber];
    if (this.hand.detected) return ['Camera ready · hand detected', C.green];
    return ['Camera ready · show your hand', C.cyan];
  }
}

// ================================================================== screens
class Screen {
  constructor(app) { this.app = app; this.buttons = []; this.t = 0; }
  enter() { this.t = 0; }
  btn(...args) { const b = new Button(...args); this.buttons.push(b); return b; }
  update(dt) {
    this.t += dt;
    for (const b of this.buttons) if (b.update(this.app.pointer, dt, this.app.sound)) break;
  }
  drawButtons(ctx) { for (const b of this.buttons) b.draw(ctx); }
}

const HELP = [
  ['Open palm', 'Start the photo countdown'], ['Pinch', 'Grab, drag & drop tiles · press buttons'],
  ['Fist (hold)', 'Pause · again while paused: restart'], ['Two fingers', 'Toggle the reference hint'],
  ['Thumbs up', 'Celebrate / accept photo'],
];

class Menu extends Screen {
  enter() { super.enter(); this.build(); }
  build() {
    const s = this.app.settings, x = 120, w = 420;
    this.buttons = [];
    this.btn(x, 300, w, 72, 'START GAME', () => this.app.switch('capture'), { size: 28 });
    const cw = (w - 24) / 4;
    DIFFICULTIES.forEach((d, i) => this.btn(x + i * (cw + 8), 430, cw, 46, d.label, () => this.set('difficulty', d.key),
      { style: 'ghost', size: 17, selected: s.difficulty === d.key }));
    const mw = (w - 8) / 2;
    this.btn(x, 524, mw, 46, 'Classic tiles', () => this.set('jigsaw', false), { style: 'ghost', size: 17, selected: !s.jigsaw });
    this.btn(x + mw + 8, 524, mw, 46, 'Jigsaw', () => this.set('jigsaw', true), { style: 'ghost', size: 17, selected: s.jigsaw });
    this.btn(x, 610, mw, 52, 'Settings', () => this.app.switch('settings'), { style: 'ghost', size: 19 });
    this.btn(x + mw + 8, 610, mw, 52, this.app.cameraEnabled ? 'Fullscreen' : 'Enable camera',
      () => (this.app.cameraEnabled ? this.app.toggleFullscreen() : (this.app.enableCamera(), this.build())), { style: 'ghost', size: 19, hint: 'F' });
  }
  set(k, v) { this.app.settings[k] = v; saveSettings(this.app.settings); this.build(); }
  onKey(code) { if (code === 'Enter') this.app.switch('capture'); }
  draw(ctx) {
    const a = this.app;
    glowText(ctx, 'GESTURE PUZZLE', 120, 120 + 4 * Math.sin(this.t * 1.6), { size: 62, spacing: 6 });
    text(ctx, 'YOUR HANDS. YOUR PHOTO. YOUR PUZZLE.', 122, 170, { size: 19, weight: 700, color: C.purple, spacing: 3 });
    text(ctx, 'Difficulty', 122, 402, { size: 15, weight: 700, color: C.dim });
    text(ctx, 'Puzzle style', 122, 496, { size: 15, weight: 700, color: C.dim });
    const d = difficultyByKey(a.settings.difficulty), best = bestTime(d.key, a.settings.jigsaw);
    const hints = d.hints === null ? 'unlimited hints' : d.hints === 0 ? 'no hints' : `${d.hints} hints`;
    text(ctx, `${d.grid}×${d.grid} · ${d.grid * d.grid} pieces · ${hints}${best !== null ? ` · best ${fmtTime(best)}` : ''}`,
      540, 404, { size: 13, color: C.dim, align: 'right' });
    this.drawButtons(ctx);

    panel(ctx, 640, 220, 560, 480, { glow: rgba(C.purple, 0.25) });
    if (!a.cameraView(ctx, 660, 240, 520, 292)) {
      text(ctx, a.cameraEnabled ? STATUS[a.tracker.status] : 'Camera off — click “Enable camera”', 920, 386,
        { size: 18, color: C.dim, align: 'center', base: 'middle' });
    }
    const [status, col] = a.cameraStatus();
    dot(ctx, 672, 556, col, this.t);
    text(ctx, status, 688, 556, { size: 17, weight: 700, base: 'middle' });
    HELP.forEach(([n, desc], i) => {
      text(ctx, n, 664, 582 + i * 22, { size: 14, weight: 700, color: C.cyan });
      text(ctx, desc, 800, 582 + i * 22, { size: 14, color: C.dim });
    });
    text(ctx, 'Pinch a button to press it · mouse and touch work too', 120, 700, { size: 13, color: C.dim });
  }
}

class SettingsScreen extends Screen {
  enter() { super.enter(); this.build(); }
  rows() {
    const s = this.app.settings, snd = this.app.sound;
    const set = (k, v) => () => { s[k] = v; if (k === 'muted') snd.muted = v; saveSettings(s); this.build(); };
    const vol = (d) => () => { snd.volume = s.volume = clamp(Math.round((snd.volume + d) * 10) / 10, 0, 1); saveSettings(s); snd.play('beep'); this.build(); };
    return [
      ['Hand landmarks', 'Draw the 21-point skeleton on camera views (L)', [['On', set('showLandmarks', true), s.showLandmarks], ['Off', set('showLandmarks', false), !s.showLandmarks]]],
      ['Performance overlay', 'Render / camera FPS, tracking time and live pinch ratio (F3)', [['On', set('showFps', true), s.showFps], ['Off', set('showFps', false), !s.showFps]]],
      ['Lock correct pieces', 'Auto follows the difficulty preset', ['auto', 'always', 'never'].map((m) => [m[0].toUpperCase() + m.slice(1), set('lockMode', m), s.lockMode === m])],
      ['Wrong drop', 'Swap the tiles, or bounce back to where it came from', [['Swap', set('placementMode', 'swap'), s.placementMode === 'swap'], ['Bounce back', set('placementMode', 'strict'), s.placementMode === 'strict']]],
      ['Sound', `Volume ${Math.round(snd.volume * 100)}%  (M toggles mute)`, [['On', set('muted', false), !s.muted], ['Off', set('muted', true), s.muted], ['−', vol(-0.1), false], ['+', vol(0.1), false]]],
    ];
  }
  build() {
    this.buttons = [];
    this.list = this.rows();
    this.list.forEach(([, , opts], i) => {
      let x = 1116;
      for (const [label, fn, sel] of [...opts].reverse()) {
        const w = Math.max(64, 24 + 11 * label.length);
        x -= w;
        this.btn(x, 180 + i * 64, w, 44, label, fn, { style: 'ghost', size: 16, selected: sel });
        x -= 8;
      }
    });
    this.btn(140, 560, 220, 52, 'Back', () => this.onEscape(), { size: 19, hint: 'ESC' });
  }
  onEscape() { this.app.switch('menu'); }
  draw(ctx) {
    glowText(ctx, 'SETTINGS', 140, 70, { size: 44, spacing: 6 });
    panel(ctx, 140, 112, 1000, 420);
    text(ctx, 'Saved in this browser automatically', 164, 136, { size: 14, color: C.dim });
    this.list.forEach(([label, desc], i) => {
      const y = 180 + i * 64;
      text(ctx, label, 164, y + 2, { size: 18, weight: 700 });
      text(ctx, desc, 164, y + 26, { size: 13, color: C.dim });
    });
    text(ctx, DIFFICULTIES.map((d) => `${d.label}: ${d.grid}×${d.grid}, snap ${Math.round(d.snap * 100)}%, ${d.lock ? 'lock' : 'no lock'}, ${d.hints === null ? 'unlimited' : d.hints} hints`).join('  ·  '),
      380, 580, { size: 12, color: C.dim });
    this.drawButtons(ctx);
  }
}

// ------------------------------------------------------------------ capture
const VIEW = [40, 100, 832, 468];

class Capture extends Screen {
  enter() {
    super.enter();
    this.phase = 'live'; this.left = 0; this.lastBeep = 0; this.photo = null; this.previewT = 0;
    if (!this.app.cameraEnabled) this.app.enableCamera();
    this.build();
  }
  build() {
    this.buttons = [];
    const x = 900, w = 340;
    if (this.phase === 'preview') {
      this.btn(x, 470, w, 64, 'ACCEPT & PLAY', () => this.accept(), { size: 22, hint: 'ENTER' });
      this.btn(x, 546, (w - 8) / 2, 50, 'Retake', () => this.retake(), { style: 'ghost', size: 18, hint: 'R' });
      this.btn(x + (w + 8) / 2, 546, (w - 8) / 2, 50, 'Save photo', () => this.save(), { style: 'ghost', size: 18 });
    } else {
      const counting = this.phase === 'countdown';
      this.manual = this.btn(x, 470, w, 52, counting ? 'Cancel countdown' : 'Capture (no gesture)',
        () => (counting ? this.cancel() : this.begin()), { style: 'ghost', size: 18, hint: 'C' });
      this.btn(x, 532, w, 52, 'Use test image', () => this.useTest(), { style: 'ghost', size: 18, hint: 'T' });
    }
    this.btn(x, 640, w, 52, 'Back to menu', () => this.onEscape(), { style: 'danger', size: 18, hint: 'ESC' });
  }
  begin() {
    if (this.phase !== 'live' || !this.app.tracker.ready) return;
    this.phase = 'countdown'; this.left = GESTURES.countdown; this.lastBeep = Math.ceil(this.left) + 1;
    this.deadline = this.app.now + GESTURES.countdown;   // wall clock: slow devices must not stretch it
    this.build();
  }
  cancel() { this.phase = 'live'; this.build(); }
  shoot() {
    const photo = this.app.tracker.capture(PHOTO_SIZE, CROP_FRACTION);
    if (!photo) { this.cancel(); return; }
    this.app.sound.play('shutter'); this.app.flash();
    this.setPhoto(photo, true);
  }
  useTest() { this.app.sound.play('shutter'); this.app.flash('#b4c8ff'); this.setPhoto(testPattern(), false); }
  setPhoto(c, real) { this.photo = c; this.real = real; this.phase = 'preview'; this.previewT = 0; this.build(); }
  accept() { if (this.photo) this.app.startGame(this.photo); }
  retake() { this.photo = null; this.phase = 'live'; this.build(); }
  save() {
    if (!this.photo) return;
    const a = document.createElement('a');
    a.href = this.photo.toDataURL('image/jpeg', 0.93);
    a.download = `gesture-puzzle-${Date.now()}.jpg`;
    a.click();
  }
  onEscape() { this.app.switch('menu'); }
  onKey(code) {
    if (code === 'KeyC') this.phase === 'live' ? this.begin() : this.phase === 'countdown' && this.cancel();
    else if (code === 'KeyT' && this.phase !== 'countdown') this.useTest();
    else if ((code === 'Enter' || code === 'Space') && this.phase === 'preview') this.accept();
    else if (code === 'KeyR' && this.phase === 'preview') this.retake();
  }
  onGesture(ev) {
    const g = ev.gesture;
    if (this.phase === 'live' && g === G.OPEN_PALM) { this.begin(); return true; }
    if (this.phase === 'countdown' && g === G.FIST) { this.cancel(); return true; }
    if (this.phase === 'preview' && g === G.THUMBS_UP) { this.app.celebrate(); this.accept(); return true; }
    if (this.phase === 'preview' && g === G.FIST) { this.retake(); return true; }
    return false;
  }
  update(dt) {
    super.update(dt);
    if (this.phase === 'countdown') {
      if (!this.app.tracker.ready) { this.cancel(); return; }
      this.left = this.deadline - this.app.now;
      const sec = Math.ceil(this.left);
      if (sec < this.lastBeep && sec > 0) { this.lastBeep = sec; this.app.sound.play('beep'); }
      if (this.left <= 0) this.shoot();
    } else if (this.phase === 'preview') this.previewT += dt;
    if (this.phase === 'live' && this.manual) this.manual.enabled = this.app.tracker.ready;
  }
  draw(ctx) {
    const a = this.app;
    const title = this.phase === 'countdown' ? 'SMILE!' : this.phase === 'preview' ? 'LOOKING GOOD?' : 'TAKE YOUR PHOTO';
    glowText(ctx, title, 40, 52, { size: 38, spacing: 4 });
    const [vx, vy, vw, vh] = VIEW;
    panel(ctx, vx - 8, vy - 8, vw + 16, vh + 16, { glow: rgba(C.blue, 0.25) });
    if (this.phase === 'preview') this.drawPreview(ctx);
    else this.drawLive(ctx);
    // sidebar
    panel(ctx, 900, 100, 340, 350);
    const st = a.tracker.ready;
    dot(ctx, 926, 128, st ? C.green : C.red, this.t);
    text(ctx, a.cameraEnabled ? STATUS[a.tracker.status] : 'Camera off', 942, 128, { size: 16, weight: 700, base: 'middle' });
    dot(ctx, 926, 162, a.hand.detected ? C.green : C.amber, this.t + 1);
    text(ctx, a.hand.detected ? 'Hand detected' : 'No hand detected', 942, 162, { size: 16, weight: 700, base: 'middle' });
    if (st) text(ctx, `Camera ${a.tracker.camFps.toFixed(1)} FPS · tracking ${a.tracker.detectMs.toFixed(1)} ms`, 920, 184, { size: 13, mono: true, color: C.dim });
    text(ctx, `Gesture: ${GESTURE_LABEL[a.hand.gesture]}`, 920, 208, { size: 15, weight: 700, color: C.cyan });
    const lines = this.phase === 'preview' ? [['Thumbs up', 'accept & play'], ['Fist (hold)', 'retake'], ['Pinch', 'press a button']]
      : this.phase === 'countdown' ? [['Get ready!', 'pose inside the frame'], ['Fist (hold)', 'cancel']]
        : [['Open palm', 'spread fingers & hold'], ['Frame', 'only the square is kept'], ['Pinch', 'press a button']];
    lines.forEach(([k, v], i) => {
      text(ctx, k, 920, 246 + i * 28, { size: 15, weight: 700 });
      text(ctx, v, 1040, 246 + i * 28, { size: 15, color: C.dim });
    });
    if (a.tracker.status === 'denied') {
      text(ctx, 'Allow camera access in the address bar,', 920, 380, { size: 13, color: C.amber });
      text(ctx, 'then reload — or use the test image.', 920, 398, { size: 13, color: C.amber });
    }
    this.drawButtons(ctx);
  }
  drawLive(ctx) {
    const a = this.app, [vx, vy, vw, vh] = VIEW;
    if (!a.cameraView(ctx, vx, vy, vw, vh)) {
      text(ctx, a.cameraEnabled ? STATUS[a.tracker.status] : 'Camera off', vx + vw / 2, vy + vh / 2 - 14, { size: 24, weight: 700, align: 'center', base: 'middle' });
      text(ctx, 'Use the test image to play without a camera', vx + vw / 2, vy + vh / 2 + 22, { size: 16, color: C.dim, align: 'center', base: 'middle' });
      return;
    }
    const side = vh * CROP_FRACTION, cx = vx + vw / 2, cy = vy + vh / 2;
    ctx.save();
    ctx.fillStyle = 'rgba(0,0,0,0.45)';
    ctx.beginPath(); ctx.rect(vx, vy, vw, vh); ctx.rect(cx - side / 2, cy - side / 2, side, side); ctx.fill('evenodd');
    const col = this.phase === 'countdown' ? C.pink : C.cyan, L = 36, x0 = cx - side / 2, y0 = cy - side / 2;
    ctx.strokeStyle = col; ctx.lineWidth = 4; ctx.beginPath();
    for (const [x, y, dx, dy] of [[x0, y0, 1, 1], [x0 + side, y0, -1, 1], [x0, y0 + side, 1, -1], [x0 + side, y0 + side, -1, -1]]) {
      ctx.moveTo(x + dx * L, y); ctx.lineTo(x, y); ctx.lineTo(x, y + dy * L);
    }
    ctx.stroke();
    ctx.restore();
    if (this.phase === 'countdown') {
      const sec = Math.max(1, Math.ceil(this.left)), frac = this.left - (sec - 1);
      glowText(ctx, String(sec), cx, cy, { size: 160, glow: C.pink, align: 'center', scale: 0.75 + 0.25 * frac });
      ring(ctx, cx, cy, 110, 1 - this.left / GESTURES.countdown, C.pink, 6);
    } else if (a.hand.gesture === G.OPEN_PALM && a.hand.holdProgress > 0) {
      ring(ctx, cx, cy, 90, a.hand.holdProgress, C.cyan, 8);
      text(ctx, 'Hold…', cx, cy, { size: 28, weight: 800, align: 'center', base: 'middle' });
    }
    if (a.tracker.brightness < VISION.darkThreshold) {
      ctx.fillStyle = 'rgba(120,60,0,0.75)'; ctx.fillRect(vx, vy + vh - 44, vw, 44);
      text(ctx, 'Image is very dark — open the camera shutter or add light', cx, vy + vh - 22, { size: 17, weight: 700, align: 'center', base: 'middle' });
    }
  }
  drawPreview(ctx) {
    const [vx, vy, vw, vh] = VIEW;
    ctx.fillStyle = '#04060e'; ctx.beginPath(); ctx.roundRect(vx, vy, vw, vh, 10); ctx.fill();
    const s = 468 * (0.85 + 0.15 * Math.min(1, this.previewT / 0.35));
    ctx.drawImage(this.photo, vx + (vw - s) / 2, vy + (vh - s) / 2, s, s);
    ctx.strokeStyle = C.cyan; ctx.lineWidth = 2; ctx.strokeRect(vx + (vw - s) / 2 - 3, vy + (vh - s) / 2 - 3, s + 6, s + 6);
    text(ctx, this.real ? 'Your photo stays in this browser — it is never uploaded' : 'Test image', vx + vw / 2, vy + vh + 14,
      { size: 13, color: C.dim, align: 'center' });
  }
}

// ------------------------------------------------------------------ game
const SIDE_X = 728, SIDE_W = 512;

class Game extends Screen {
  enter({ newBoard = false } = {}) {
    super.enter();
    if (newBoard || !this.board) this.newBoard();
    this.build();
  }

  newBoard() {
    const a = this.app, s = a.settings, d = difficultyByKey(s.difficulty);
    this.diff = d; this.jigsaw = s.jigsaw;
    const size = Math.floor(BOARD_SIZE / d.grid) * d.grid;
    this.board = new PuzzleBoard({ grid: d.grid, size, jigsaw: s.jigsaw, lockCorrect: lockEnabled(s), snap: d.snap,
      strict: s.placementMode === 'strict' });
    const off = (BOARD_SIZE - size) / 2;
    this.origin = [BOARD_POS[0] + off, BOARD_POS[1] + off];
    this.image = document.createElement('canvas');
    this.image.width = this.image.height = size;
    const g = this.image.getContext('2d');
    g.imageSmoothingQuality = 'high';
    g.drawImage(a.photo, 0, 0, size, size);
    this.sprites = s.jigsaw ? this.makeJigsawSprites() : null;
    this.thumb = this.image;
    this.stats = new Stats(a.clock);
    this.held = null; this.hover = null; this.grabOffset = [0, 0]; this.lastRelease = -1e9;
    this.paused = false; this.hintOn = false; this.hintT = 0; this.hintsLeft = d.hints;
    this.complete = null; this.shake = 0; this.newBest = false;
    a.fx.clear();
  }

  makeJigsawSprites() {
    const b = this.board, t = b.tile, pad = Math.round(t * PAD_RATIO);
    this.pad = pad;
    return b.pieces.map((p) => {
      const [r, c] = p.home;
      const cv = document.createElement('canvas');
      cv.width = cv.height = t + 2 * pad;
      const g = cv.getContext('2d');
      const path = new Path2D();
      b.layout.outline(r, c, t).forEach(([x, y], i) => {
        const px = x - c * t + pad, py = y - r * t + pad;
        i ? path.lineTo(px, py) : path.moveTo(px, py);
      });
      path.closePath();
      g.save(); g.clip(path);
      g.drawImage(this.image, c * t - pad, r * t - pad, t + 2 * pad, t + 2 * pad, 0, 0, t + 2 * pad, t + 2 * pad);
      g.restore();
      g.lineWidth = 2; g.strokeStyle = 'rgba(255,255,255,0.45)'; g.stroke(path);
      g.lineWidth = 1; g.strokeStyle = 'rgba(0,0,0,0.45)'; g.stroke(path);
      return cv;
    });
  }

  build() {
    this.buttons = [];
    if (this.paused) {
      const cx = BOARD_POS[0] + BOARD_SIZE / 2 - 140;
      this.btn(cx, 380, 280, 58, 'Resume', () => this.setPaused(false), { size: 21, hint: 'SPACE' });
      this.btn(cx, 448, 280, 50, 'Restart puzzle', () => this.restart(), { style: 'ghost', size: 18, hint: 'R' });
      this.btn(cx, 508, 280, 50, 'New photo', () => this.app.switch('capture'), { style: 'ghost', size: 18 });
      this.btn(cx, 568, 280, 50, 'Main menu', () => this.app.switch('menu'), { style: 'danger', size: 18, hint: 'ESC' });
      return;
    }
    const w = (SIDE_W - 30) / 4, x = SIDE_X, y = 700;
    this.btn(x, y, w, 52, 'Pause', () => this.setPaused(true), { style: 'ghost', size: 17, hint: 'SPC' });
    this.btn(x + w + 10, y, w, 52, 'Restart', () => this.restart(), { style: 'ghost', size: 17, hint: 'R' });
    const hb = this.btn(x + 2 * (w + 10), y, w, 52, this.hintsLeft === null ? 'Hint' : `Hint (${this.hintsLeft})`,
      () => this.toggleHint(), { style: 'ghost', size: 17, hint: 'H', selected: this.hintOn });
    hb.enabled = this.hintOn || this.hintsLeft === null || this.hintsLeft > 0;
    this.btn(x + 3 * (w + 10), y, w, 52, 'Menu', () => this.app.switch('menu'), { style: 'danger', size: 17 });
  }

  setPaused(p) {
    if (this.paused === p || this.complete !== null) return;
    this.paused = p;
    if (p) { this.cancelHeld(); this.stats.pause(); } else this.stats.resume();
    this.app.sound.play('click');
    this.build();
  }

  restart() {
    this.board.reshuffle();
    const c = this.board.size / 2 - this.board.tile / 2;
    for (const p of this.board.pieces) p.pos = [c, c];
    this.cancelHeld();
    this.stats = new Stats(this.app.clock);
    this.hintsLeft = this.diff.hints; this.hintOn = false; this.complete = null;
    this.paused = false;
    this.build();
    this.app.toast('Shuffled!', ...this.boardCenter());
    this.app.sound.play('move');
  }

  toggleHint() {
    if (this.paused) return;
    if (this.hintOn) this.hintOn = false;
    else if (this.hintsLeft === null || this.hintsLeft > 0) {
      this.hintOn = true; this.hintT = 0; this.stats.hints++;
      if (this.hintsLeft !== null) this.hintsLeft--;
    } else {
      this.app.toast('No hints on this difficulty', ...this.boardCenter(), C.amber, 22);
      this.app.sound.play('wrong', 0.5);
      return;
    }
    this.app.sound.play('click');
    this.build();
  }

  cancelHeld() { if (this.held) { this.held.selected = false; this.held = null; } }

  onEscape() { this.paused ? this.app.switch('menu') : this.setPaused(true); }
  onKey(code) {
    if (code === 'Space') this.setPaused(!this.paused);
    else if (code === 'KeyR') this.restart();
    else if (code === 'KeyH') this.toggleHint();
  }
  onGesture(ev) {
    const g = ev.gesture;
    if (g === G.FIST) { this.paused ? this.restart() : this.setPaused(true); return true; }
    if (g === G.OPEN_PALM && this.paused) { this.setPaused(false); return true; }
    if (g === G.TWO_FINGERS) { this.toggleHint(); return true; }
    return false;
  }

  boardCenter() { return [this.origin[0] + this.board.size / 2, this.origin[1] + this.board.size / 2]; }
  slotRect(s) { const [x, y] = this.board.slotOrigin(s); return [this.origin[0] + x, this.origin[1] + y, this.board.tile, this.board.tile]; }

  // ------------------------------------------------------------ interaction
  update(dt) {
    super.update(dt);
    const a = this.app, b = this.board, p = a.pointer;
    this.shake = Math.max(0, this.shake - dt);
    const bx = p.x - this.origin[0], by = p.y - this.origin[1];
    const enabled = !this.paused && this.complete === null;
    this.hover = p.visible && !this.held ? b.pieceAt(bx, by) : null;
    if (enabled) {
      if (p.justPressed && !this.held && p.visible && a.now - this.lastRelease >= VISION.selectionCooldown) {
        const piece = b.pieceAt(bx, by);
        if (piece && piece.locked) this.denied(piece);
        else if (piece) {
          this.held = piece; piece.selected = true;
          this.grabOffset = [piece.pos[0] - bx, piece.pos[1] - by];   // no jump on grab
          a.sound.play('pick');
        }
      }
      if (this.held && p.pressed && !p.justReleased) {
        this.held.pos = [bx + this.grabOffset[0], by + this.grabOffset[1]];
      }
      if (this.held && (p.justReleased || !p.pressed)) this.release(p.cancelled);
    }
    a.handInput.dragActive = !!this.held;
    // ease pieces toward their slots
    const k = 1 - Math.exp(-dt * 14);
    for (const pc of b.pieces) {
      if (pc === this.held) continue;
      const [tx, ty] = b.slotOrigin(pc.slot);
      if (Math.abs(tx - pc.pos[0]) < 0.3 && Math.abs(ty - pc.pos[1]) < 0.3) pc.pos = [tx, ty];
      else pc.pos = [pc.pos[0] + (tx - pc.pos[0]) * k, pc.pos[1] + (ty - pc.pos[1]) * k];
    }
    if (this.hintOn && this.hintsLeft !== null) {
      this.hintT += dt;
      if (this.hintT > 5) { this.hintOn = false; this.build(); }
    }
    if (this.complete === null && b.isComplete() && !this.held) this.onComplete();
    else if (this.complete !== null) {
      this.complete += dt;
      const settled = b.pieces.every((pc) => { const [tx, ty] = b.slotOrigin(pc.slot); return pc.pos[0] === tx && pc.pos[1] === ty; });
      if (this.complete > 1.6 && settled) a.switch('victory', { stats: this.stats, best: this.newBest, diff: this.diff, jigsaw: this.jigsaw });
    }
  }

  release(cancelled) {
    const a = this.app, b = this.board, piece = this.held, s = this.stats;
    this.held = null; piece.selected = false; this.lastRelease = a.now;
    if (cancelled) { a.sound.play('move', 0.5); return; }
    const t = b.tile;
    const res = b.drop(piece, piece.pos[0] + t / 2, piece.pos[1] + t / 2);
    if (res.outcome !== OUTCOME.RETURNED) s.attempts++;
    if (res.outcome === OUTCOME.CORRECT || res.outcome === OUTCOME.SWAPPED) s.moves++;
    if (res.outcome === OUTCOME.CORRECT) { s.correctPlacements++; s.correctDrops++; a.sound.play('correct'); this.celebrateSlot(piece.slot); }
    else if (res.outcome === OUTCOME.SWAPPED) {
      a.sound.play('move');
      const [x, y, w, h] = this.slotRect(piece.slot);
      a.fx.add({ kind: 'pulse', dur: 0.45, x, y, w, h, color: C.red });
    } else if (res.outcome === OUTCOME.REJECTED) {
      a.sound.play('wrong'); this.shake = 0.35;
      a.fx.add({ kind: 'text', dur: 0.8, text: 'Not there', x: this.origin[0] + piece.pos[0] + t / 2, y: this.origin[1] + piece.pos[1] + t / 2, color: C.red, size: 20, rise: 26 });
    } else a.sound.play('move', 0.5);
    if (res.displacedCorrect) { s.correctPlacements++; this.celebrateSlot(res.displaced.slot); }
  }

  denied(piece) {
    const a = this.app, [x, y, w, h] = this.slotRect(piece.slot);
    a.sound.play('wrong', 0.4);
    a.fx.add({ kind: 'pulse', dur: 0.4, x, y, w, h, color: C.green });
    a.fx.add({ kind: 'text', dur: 0.8, text: 'Locked', x: x + w / 2, y: y + h / 2, color: C.green, size: 18, rise: 24 });
  }

  celebrateSlot(slot) {
    const a = this.app, [x, y, w, h] = this.slotRect(slot);
    a.fx.add({ kind: 'pulse', dur: 0.6, x, y, w, h, color: C.green, fill: true });
    a.fx.add({ kind: 'text', dur: 0.9, text: 'Perfect!', x: x + w / 2, y: y + h / 2, color: C.green, size: 20, rise: 30 });
    a.particles.burst(x + w / 2, y + h / 2, { n: 18, speed: 200, colors: [C.green, C.cyan, C.white], gravity: 300, life: 0.8 });
  }

  onComplete() {
    const a = this.app;
    this.complete = 0; this.hintOn = false;
    this.stats.finish();
    this.newBest = recordBest(this.diff.key, this.jigsaw, this.stats.elapsed);
    a.sound.play('complete');
    const [cx, cy] = this.boardCenter();
    for (let i = 0; i < 5; i++) a.particles.burst(cx + (i - 2) * 110, cy, { n: 40, speed: 420 });
    a.flash('#a0ffdc', 0.6);
  }

  // ------------------------------------------------------------ drawing
  draw(ctx) {
    this.drawHeader(ctx);
    this.drawBoard(ctx);
    this.drawSidebar(ctx);
    if (this.paused) {
      ctx.fillStyle = 'rgba(6,8,20,0.82)';
      ctx.fillRect(BOARD_POS[0] - 20, BOARD_POS[1] - 20, BOARD_SIZE + 40, BOARD_SIZE + 40);
      glowText(ctx, 'PAUSED', BOARD_POS[0] + BOARD_SIZE / 2, 270, { size: 56, glow: C.purple, align: 'center', spacing: 8 });
      text(ctx, 'Open palm: resume  ·  Hold fist again: restart', BOARD_POS[0] + BOARD_SIZE / 2, 330, { size: 15, color: C.dim, align: 'center', base: 'middle' });
    }
    this.drawButtons(ctx);
  }

  drawHeader(ctx) {
    glowText(ctx, 'GESTURE PUZZLE', BOARD_POS[0], 36, { size: 28, spacing: 4 });
    text(ctx, `${this.diff.label.toUpperCase()} · ${this.diff.grid}×${this.diff.grid} · ${this.jigsaw ? 'JIGSAW' : 'CLASSIC'}`,
      BOARD_POS[0] + 2, 62, { size: 14, weight: 700, color: C.purple, spacing: 2 });
    const done = this.board.correctCount(), total = this.board.pieces.length;
    text(ctx, `PUZZLE COMPLETION: ${done} / ${total}`, BOARD_POS[0] + BOARD_SIZE, 62, { size: 14, weight: 700, align: 'right' });
    ctx.fillStyle = '#28325a'; ctx.beginPath(); ctx.roundRect(BOARD_POS[0], 86, BOARD_SIZE, 10, 5); ctx.fill();
    if (done) {
      ctx.fillStyle = done < total ? C.cyan : C.green;
      ctx.beginPath(); ctx.roundRect(BOARD_POS[0], 86, (BOARD_SIZE * done) / total, 10, 5); ctx.fill();
    }
  }

  drawBoard(ctx) {
    const b = this.board, t = b.tile;
    const ox = this.origin[0] + (this.shake > 0 ? Math.sin(this.shake * 60) * 7 * (this.shake / 0.35) : 0), oy = this.origin[1];
    panel(ctx, ox - 10, oy - 10, b.size + 20, b.size + 20, { r: 14, fill: 'rgba(0,10,30,0.5)', glow: rgba(C.cyan, this.complete === null ? 0.3 : 0.7) });
    const moving = (p) => { const [x, y] = b.slotOrigin(p.slot); return p.pos[0] !== x || p.pos[1] !== y; };
    const order = b.pieces.filter((p) => p !== this.held)
      .sort((p, q) => (moving(p) - moving(q)) || (b.isPlaced(q) - b.isPlaced(p)));
    const gap = this.jigsaw || this.complete !== null ? 0 : 1;
    for (const p of order) this.drawPiece(ctx, p, ox + p.pos[0], oy + p.pos[1], 1, gap, moving(p));

    if (this.hover && !this.paused && this.complete === null) {
      const [x, y] = b.slotOrigin(this.hover.slot);
      ctx.strokeStyle = this.hover.locked ? C.green : C.cyan; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.roundRect(ox + x, oy + y, t, t, 4); ctx.stroke();
    }
    if (this.hintOn) { ctx.save(); ctx.globalAlpha = 0.45; ctx.drawImage(this.image, ox, oy); ctx.restore(); }

    const h = this.held;
    if (h) {
      const tgt = b.slotAt(h.pos[0] + t / 2, h.pos[1] + t / 2);
      if (tgt) {
        const [x, y] = b.slotOrigin(tgt);
        ctx.strokeStyle = C.pink; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.roundRect(ox + x, oy + y, t, t, 4); ctx.stroke();
      }
      this.drawPiece(ctx, h, ox + h.pos[0], oy + h.pos[1], 1.08, 0, true, true);
    }
  }

  drawPiece(ctx, p, x, y, scale, gap, shadow, held = false) {
    const t = this.board.tile, [r, c] = p.home;
    ctx.save();
    ctx.translate(x + t / 2, y + t / 2);
    ctx.scale(scale, scale);
    if (shadow) { ctx.shadowColor = 'rgba(0,0,0,0.55)'; ctx.shadowBlur = held ? 22 : 12; ctx.shadowOffsetY = held ? 14 : 6; }
    if (this.jigsaw) {
      const pad = this.pad;
      ctx.drawImage(this.sprites[p.id], -t / 2 - pad, -t / 2 - pad);
    } else {
      ctx.drawImage(this.image, c * t + gap, r * t + gap, t - 2 * gap, t - 2 * gap, -t / 2 + gap, -t / 2 + gap, t - 2 * gap, t - 2 * gap);
      if (held) {
        ctx.shadowColor = 'transparent';
        const pulse = 0.5 + 0.5 * Math.sin(this.t * 8);
        ctx.strokeStyle = `rgb(${255 * pulse | 0},${80 + 150 * (1 - pulse) | 0},255)`; ctx.lineWidth = 3;
        ctx.strokeRect(-t / 2, -t / 2, t, t);
      }
    }
    ctx.restore();
  }

  drawSidebar(ctx) {
    const a = this.app, s = this.stats, x = SIDE_X, w = SIDE_W;
    panel(ctx, x, BOARD_POS[1] - 10, w, 196);
    const done = this.board.correctCount(), total = this.board.pieces.length;
    text(ctx, `${Math.round((100 * done) / total)}%`, x + 24, BOARD_POS[1] + 6, { size: 52, weight: 800, color: C.cyan });
    text(ctx, 'complete', x + 26, BOARD_POS[1] + 70, { size: 14, color: C.dim });
    [['TIME', fmtTime(s.elapsed)], ['MOVES', String(s.moves)], ['ACCURACY', `${Math.round(s.accuracy * 100)}%`], ['CORRECT', `${done}/${total}`]]
      .forEach(([k, v], i) => {
        const cx = x + 190 + (i % 2) * 160, cy = BOARD_POS[1] + 8 + Math.floor(i / 2) * 60;
        text(ctx, k, cx, cy, { size: 12, weight: 700, color: C.dim, spacing: 2 });
        text(ctx, v, cx, cy + 18, { size: 26, weight: 700, mono: true });
      });
    const best = bestTime(this.diff.key, this.jigsaw);
    text(ctx, `Best ${best !== null ? fmtTime(best) : '--:--'} · tiles ${this.board.lockCorrect ? 'locked when correct' : 'unlocked'} · wrong drops ${this.board.strict ? 'bounce' : 'swap'}`,
      x + 24, BOARD_POS[1] + 156, { size: 12, color: C.dim });

    const cy0 = BOARD_POS[1] + 200;
    panel(ctx, x, cy0, w, 330);
    const vw = w - 32, vh = Math.round(vw * 9 / 16);
    if (!a.cameraView(ctx, x + 16, cy0 + 16, vw, vh, { activeRegion: true })) {
      text(ctx, a.cameraEnabled ? STATUS[a.tracker.status] : 'Mouse mode', x + 16 + vw / 2, cy0 + 16 + vh / 2, { size: 17, color: C.dim, align: 'center', base: 'middle' });
    }
    if (this.hintOn) {
      ctx.drawImage(this.image, x + 16 + vw - 158, cy0 + 24, 150, 150);
      ctx.strokeStyle = C.amber; ctx.lineWidth = 2; ctx.strokeRect(x + 16 + vw - 158, cy0 + 24, 150, 150);
    }
    const ty = cy0 + 16 + vh + 12, src = a.pointer.source, h = a.hand;
    const [msg, col] = src === 'hand' ? (h.pinching ? ['PINCHING — drag the tile', C.pink] : ['Pinch to grab a tile', C.cyan])
      : src === 'mouse' ? ['Mouse / touch control', C.amber] : ['Show your hand to the camera', C.dim];
    text(ctx, msg, x + 16, ty, { size: 17, weight: 700, color: col });
    text(ctx, `Gesture: ${GESTURE_LABEL[h.gesture]}`, x + 16 + vw, ty + 2, { size: 14, color: C.dim, align: 'right' });
    text(ctx, 'Fist: pause · Two fingers: hint · Thumbs up: cheer', x + 16, ty + 28, { size: 12, color: C.dim });
  }
}

// ------------------------------------------------------------------ victory
const MESSAGES = ['Brilliant!', 'Masterpiece!', 'Flawless hands!', 'You nailed it!', 'Picture perfect!'];

class Victory extends Screen {
  enter({ stats, best = false, diff, jigsaw } = {}) {
    super.enter();
    Object.assign(this, { stats, best, diff, jigsaw });
    this.msg = MESSAGES[(stats.moves + Math.floor(stats.elapsed)) % MESSAGES.length];
    this.confettiT = 0;
    this.app.particles.confetti(160);
    this.buttons = [];
    this.btn(700, 560, 480, 60, 'PLAY AGAIN', () => this.app.switch('game', { newBoard: true }), { size: 22, hint: 'ENTER' });
    this.btn(700, 632, 234, 52, 'New photo', () => this.app.switch('capture'), { style: 'ghost', size: 18 });
    this.btn(946, 632, 234, 52, 'Main menu', () => this.app.switch('menu'), { style: 'danger', size: 18, hint: 'ESC' });
  }
  onEscape() { this.app.switch('menu'); }
  onKey(code) { if (code === 'Enter' || code === 'Space') this.app.switch('game', { newBoard: true }); }
  onGesture(ev) {
    if (ev.gesture === G.THUMBS_UP) { this.app.particles.confetti(120); this.app.celebrate(); return true; }
    return false;
  }
  update(dt) {
    super.update(dt);
    this.confettiT += dt;
    if (this.confettiT > 1.4 && this.t < 6) { this.confettiT = 0; this.app.particles.confetti(50); }
  }
  draw(ctx) {
    const s = 420 * easeOutBack(Math.min(1, this.t / 0.7));
    if (s > 1) {
      panel(ctx, 340 - s / 2 - 14, 420 - s / 2 - 14, s + 28, s + 28, { glow: rgba(C.green, 0.5 + 0.2 * Math.sin(this.t * 3)) });
      ctx.drawImage(this.app.photo, 340 - s / 2, 420 - s / 2, s, s);
    }
    glowText(ctx, 'PUZZLE COMPLETE!', 680, 110, { size: 50, glow: C.green, spacing: 3 });
    text(ctx, this.msg, 684, 150, { size: 26, weight: 800, color: C.cyan });
    panel(ctx, 700, 210, 480, 320);
    const st = this.stats, best = bestTime(this.diff.key, this.jigsaw);
    [['Completion time', fmtTime(st.elapsed)], ['Moves', String(st.moves)], ['Correct placements', String(st.correctPlacements)],
      ['Accuracy', `${Math.round(st.accuracy * 100)}%`], ['Hints used', String(st.hints)], ['Best time', best !== null ? fmtTime(best) : '--:--']]
      .forEach(([k, v], i) => {
        text(ctx, k, 728, 240 + i * 48, { size: 17, color: C.dim });
        text(ctx, v, 1152, 234 + i * 48, { size: 26, weight: 700, mono: true, align: 'right' });
      });
    if (this.best) glowText(ctx, 'NEW RECORD', 1070, 210, { size: 21, glow: C.amber, align: 'center', spacing: 3, scale: 1 + 0.06 * Math.sin(this.t * 6) });
    this.drawButtons(ctx);
  }
}

// ------------------------------------------------------------------ boot
export function boot(canvas) {
  const app = new App(canvas);
  window.__gesturePuzzle = app;   // handy for debugging in the console
  return app;
}
