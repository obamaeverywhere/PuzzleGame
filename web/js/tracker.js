// Webcam + MediaPipe HandLandmarker, entirely in the browser (no video leaves
// the device). MediaPipe's runtime and model are served from this site's own
// vendor/ and models/ folders, so nothing is fetched from third parties.

import { Hand } from './vision.js';

const BASE = new URL('..', import.meta.url).href;   // site root (web/)

export const STATUS = {
  idle: 'Camera off', loading: 'Loading hand tracking…', requesting: 'Waiting for camera permission…',
  running: 'Camera ready', denied: 'Camera permission denied', notfound: 'No camera found',
  unsupported: 'Camera not available in this browser', error: 'Camera error',
};

export class Tracker {
  constructor() {
    this.status = 'idle';
    this.message = '';
    this.video = document.createElement('video');
    this.video.playsInline = true;
    this.video.muted = true;
    this.landmarker = null;
    this.frame = null;            // {id, hands, time}
    this.frameId = 0;
    this.lastVideoTime = -1;
    this.lastTs = 0;
    this.camFps = 0; this.detectMs = 0; this.brightness = 128;
    this.delegate = null;
    this._slowFrames = 0; this._checked = 0;
    this._fpsT = 0; this._fpsN = 0;
    this._probe = document.createElement('canvas');
    this._probe.width = 32; this._probe.height = 18;
  }

  get ready() { return this.status === 'running' && this.video.readyState >= 2; }
  get aspect() { return this.video.videoWidth / Math.max(1, this.video.videoHeight) || 16 / 9; }

  async start() {
    if (this.status === 'running' || this.status === 'loading' || this.status === 'requesting') return;
    if (!navigator.mediaDevices?.getUserMedia) { this.status = 'unsupported'; return; }
    try {
      this.status = 'loading';
      if (!this.landmarker) await this.loadModel();
      this.status = 'requesting';
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 }, facingMode: 'user' },
        audio: false,
      });
      this.video.srcObject = stream;
      await this.video.play();
      stream.getVideoTracks()[0].addEventListener('ended', () => { this.status = 'notfound'; });
      this.status = 'running';
    } catch (err) {
      console.error(err);
      const name = err?.name || '';
      this.status = name === 'NotAllowedError' || name === 'SecurityError' ? 'denied'
        : name === 'NotFoundError' || name === 'OverconstrainedError' ? 'notfound' : 'error';
      this.message = err?.message || String(err);
    }
  }

  async loadModel() {
    const { FilesetResolver, HandLandmarker } = await import('../vendor/mediapipe/vision_bundle.mjs');
    const fileset = await FilesetResolver.forVisionTasks(BASE + 'vendor/mediapipe/wasm');
    const opts = (delegate) => ({
      baseOptions: { modelAssetPath: BASE + 'models/hand_landmarker.task', delegate },
      runningMode: 'VIDEO', numHands: 2,
      minHandDetectionConfidence: 0.6, minHandPresenceConfidence: 0.5, minTrackingConfidence: 0.5,
    });
    this._create = (d) => HandLandmarker.createFromOptions(fileset, opts(d));
    try {
      this.landmarker = await this._create('GPU');
      this.delegate = 'GPU';
    } catch (e) {
      console.warn('GPU delegate unavailable, using CPU', e);
      this.landmarker = await this._create('CPU');
      this.delegate = 'CPU';
    }
  }

  /** Software-emulated WebGL makes the GPU delegate very slow without failing: fall back to CPU. */
  async checkSpeed() {
    if (this.delegate !== 'GPU' || this._checked > 40) return;
    this._checked++;
    if (this._checked > 5 && this.detectMs > 90) this._slowFrames++;
    if (this._slowFrames >= 8) {
      this._checked = 1e9;
      console.warn('GPU hand tracking is slow here; switching to the CPU delegate');
      const old = this.landmarker;
      this.landmarker = null;
      try { this.landmarker = await this._create('CPU'); this.delegate = 'CPU'; old.close(); }
      catch (e) { console.error(e); this.landmarker = old; }
    }
  }

  /** Call once per animation frame; detects only when the camera has a new frame. */
  poll() {
    if (!this.ready || !this.landmarker) return this.frame;
    const v = this.video;
    if (v.currentTime === this.lastVideoTime) return this.frame;
    this.lastVideoTime = v.currentTime;
    const ts = Math.max(performance.now(), this.lastTs + 1);  // strictly increasing
    this.lastTs = ts;
    const t0 = performance.now();
    let result;
    try { result = this.landmarker.detectForVideo(v, ts); } catch (e) { console.error(e); return this.frame; }
    this.detectMs = performance.now() - t0;
    this.checkSpeed();
    const aspect = this.aspect;
    const hands = (result.landmarks || []).map((pts, i) => new Hand(
      // Mirror x so landmarks match the mirrored preview the player sees.
      pts.map((p) => [1 - p.x, p.y, p.z]), aspect, result.handedness?.[i]?.[0]?.categoryName ?? 'Unknown'));
    const now = performance.now() / 1000;
    this._fpsN++;
    if (now - this._fpsT >= 0.5) { this.camFps = this._fpsN / (now - this._fpsT); this._fpsT = now; this._fpsN = 0; }
    if (this.frameId % 15 === 0) this.measureBrightness();
    this.frame = { id: ++this.frameId, hands, time: now };
    return this.frame;
  }

  measureBrightness() {
    try {
      const c = this._probe.getContext('2d', { willReadFrequently: true });
      c.drawImage(this.video, 0, 0, 32, 18);
      const d = c.getImageData(0, 0, 32, 18).data;
      let s = 0;
      for (let i = 0; i < d.length; i += 4) s += (d[i] + d[i + 1] + d[i + 2]) / 3;
      this.brightness = s / (d.length / 4);
    } catch { /* ignore */ }
  }

  /** Draw the mirrored feed into a rect, letterboxed to the camera's aspect. Returns the drawn rect. */
  draw(ctx, x, y, w, h) {
    if (!this.ready) return null;
    const a = this.aspect;
    let dw = w, dh = w / a;
    if (dh > h) { dh = h; dw = h * a; }
    const dx = x + (w - dw) / 2, dy = y + (h - dh) / 2;
    ctx.save();
    ctx.translate(dx + dw, dy);
    ctx.scale(-1, 1);
    ctx.drawImage(this.video, 0, 0, dw, dh);
    ctx.restore();
    return [dx, dy, dw, dh];
  }

  /** Mirrored centre-square photo as a canvas of `size` px. */
  capture(size, fraction) {
    if (!this.ready) return null;
    const v = this.video, vw = v.videoWidth, vh = v.videoHeight;
    const side = Math.floor(Math.min(vw, vh) * fraction);
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    g.translate(size, 0); g.scale(-1, 1);
    g.drawImage(v, (vw - side) / 2, (vh - side) / 2, side, side, 0, 0, size, size);
    return c;
  }
}
