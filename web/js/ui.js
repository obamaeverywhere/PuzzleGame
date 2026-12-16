// Canvas design system: background, glass panels, glow text, buttons, particles.

import { COLORS as C, W, H } from './config.js';

export const FONT = '"Inter","Noto Sans","Segoe UI",Roboto,system-ui,sans-serif';
export const MONO = 'ui-monospace,"JetBrains Mono","Cascadia Mono",Menlo,Consolas,monospace';

export const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
export const easeOutCubic = (t) => 1 - (1 - clamp(t, 0, 1)) ** 3;
export const easeOutBack = (t) => { t = clamp(t, 0, 1); return 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2; };

export function rgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
}

export function text(ctx, str, x, y, { size = 18, color = C.text, weight = 400, align = 'left', base = 'top',
  mono = false, spacing = 0, alpha = 1 } = {}) {
  ctx.save();
  ctx.font = `${weight} ${size}px ${mono ? MONO : FONT}`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = base;
  ctx.globalAlpha = alpha;
  if (spacing && 'letterSpacing' in ctx) ctx.letterSpacing = `${spacing}px`;
  ctx.fillText(str, x, y);
  const w = ctx.measureText(str).width;
  ctx.restore();
  return w;
}

export function glowText(ctx, str, x, y, { size = 48, glow = C.cyan, align = 'left', base = 'middle', spacing = 0, scale = 1 } = {}) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  ctx.font = `800 ${size}px ${FONT}`;
  ctx.textAlign = align;
  ctx.textBaseline = base;
  if (spacing && 'letterSpacing' in ctx) ctx.letterSpacing = `${spacing}px`;
  ctx.shadowColor = glow;
  ctx.fillStyle = C.white;
  ctx.shadowBlur = size * 0.45; ctx.fillText(str, 0, 0);
  ctx.shadowBlur = size * 0.15; ctx.fillText(str, 0, 0);
  ctx.restore();
}

export function panel(ctx, x, y, w, h, { r = 16, fill = 'rgba(255,255,255,0.07)', border = 'rgba(140,160,255,0.24)', glow = null } = {}) {
  ctx.save();
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  if (glow) { ctx.shadowColor = glow; ctx.shadowBlur = 26; }
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.shadowBlur = 0;
  ctx.clip();
  ctx.fillStyle = 'rgba(255,255,255,0.04)';      // glass sheen
  ctx.fillRect(x, y, w, h / 2);
  ctx.restore();
  ctx.save();
  ctx.beginPath();
  ctx.roundRect(x + 0.5, y + 0.5, w - 1, h - 1, r);
  ctx.strokeStyle = border;
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.restore();
}

export function ring(ctx, x, y, r, progress, color, width = 4) {
  if (progress <= 0) return;
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, r, -Math.PI / 2, -Math.PI / 2 + progress * Math.PI * 2);
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = 'round';
  ctx.stroke();
  ctx.restore();
}

export function dot(ctx, x, y, color, t) {
  const pulse = 0.5 + 0.5 * Math.sin(t * 4);
  ctx.save();
  ctx.fillStyle = rgba(color, 0.15 + 0.2 * pulse);
  ctx.beginPath(); ctx.arc(x, y, 11, 0, 7); ctx.fill();
  ctx.fillStyle = color;
  ctx.beginPath(); ctx.arc(x, y, 5, 0, 7); ctx.fill();
  ctx.restore();
}

/** Pre-rendered gradient background with soft light blobs and a faint grid. */
export function makeBackground() {
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const g = c.getContext('2d');
  const lin = g.createLinearGradient(0, 0, 0, H);
  lin.addColorStop(0, C.bgTop); lin.addColorStop(1, C.bgBottom);
  g.fillStyle = lin; g.fillRect(0, 0, W, H);
  g.globalCompositeOperation = 'lighter';
  for (const [x, y, r, col, a] of [[0.12, 0.15, 0.32, C.blue, 0.28], [0.88, 0.3, 0.34, C.purple, 0.26], [0.5, 1, 0.4, C.cyan, 0.1]]) {
    const rad = g.createRadialGradient(x * W, y * H, 0, x * W, y * H, r * W);
    rad.addColorStop(0, rgba(col, a)); rad.addColorStop(1, rgba(col, 0));
    g.fillStyle = rad; g.fillRect(0, 0, W, H);
  }
  g.globalCompositeOperation = 'source-over';
  g.strokeStyle = 'rgba(120,140,255,0.05)';
  g.lineWidth = 1;
  g.beginPath();
  for (let x = 0.5; x < W; x += 48) { g.moveTo(x, 0); g.lineTo(x, H); }
  for (let y = 0.5; y < H; y += 48) { g.moveTo(0, y); g.lineTo(W, y); }
  g.stroke();
  return c;
}

// ----------------------------------------------------------------- buttons
export class Button {
  constructor(x, y, w, h, label, onClick, { style = 'primary', size = 20, selected = false, enabled = true, hint = '' } = {}) {
    Object.assign(this, { x, y, w, h, label, onClick, style, size, selected, enabled, hint });
    this.hoverT = 0; this.pressT = 0; this.hovered = false;
  }
  contains(px, py) { return px >= this.x && px <= this.x + this.w && py >= this.y && py <= this.y + this.h; }
  update(p, dt, sound) {
    const was = this.hovered;
    this.hovered = this.enabled && p.visible && this.contains(p.x, p.y);
    if (this.hovered && !was) sound?.play('hover');
    this.hoverT += ((this.hovered ? 1 : 0) - this.hoverT) * Math.min(1, dt * 14);
    this.pressT = Math.max(0, this.pressT - dt * 4);
    // Press-to-activate: a pinch is the hand's "mouse down"; fingers drift on release.
    if (this.hovered && p.justPressed) {
      this.pressT = 1;
      sound?.play('click');
      this.onClick();
      return true;
    }
    return false;
  }
  draw(ctx) {
    const h = this.hoverT;
    const [base, accent] = this.style === 'danger' ? [C.red, C.pink] : this.style === 'ghost' ? [C.purple, C.cyan] : [C.blue, C.cyan];
    const lit = Math.max(h, this.selected ? 1 : 0);
    const fill = this.style === 'ghost' && !this.selected ? `rgba(255,255,255,${0.06 + 0.1 * h})` : rgba(base, 0.35 + 0.3 * h);
    const inset = 2 * this.pressT;
    panel(ctx, this.x + inset, this.y + inset, this.w - 2 * inset, this.h - 2 * inset, {
      r: 10, fill, border: lit > 0.05 ? rgba(accent, 0.35 + 0.65 * lit) : 'rgba(140,160,255,0.3)',
      glow: h > 0.05 ? rgba(accent, 0.45 * h) : null,
    });
    text(ctx, this.label, this.x + this.w / 2, this.y + this.h / 2 + 1, {
      size: this.size, weight: 700, align: 'center', base: 'middle', color: this.enabled ? C.text : C.dim,
    });
    if (this.hint) text(ctx, this.hint, this.x + this.w - 8, this.y + this.h - 4, { size: 11, mono: true, color: C.dim, align: 'right', base: 'bottom' });
    if (!this.enabled) { ctx.fillStyle = 'rgba(0,0,0,0.35)'; ctx.beginPath(); ctx.roundRect(this.x, this.y, this.w, this.h, 10); ctx.fill(); }
  }
}

// ----------------------------------------------------------------- particles
const PALETTE = [C.cyan, C.blue, C.purple, C.pink, C.green, C.amber];
const pick = (a) => a[Math.floor(Math.random() * a.length)];

export class Particles {
  constructor(cap = 800) { this.cap = cap; this.list = []; }
  add(p) { if (this.list.length >= this.cap) this.list.shift(); this.list.push(p); }
  burst(x, y, { n = 30, speed = 260, colors = PALETTE, gravity = 420, life = 1.1 } = {}) {
    for (let i = 0; i < n; i++) {
      const a = Math.random() * Math.PI * 2, s = (0.3 + 0.7 * Math.random()) * speed;
      this.add({ x, y, vx: Math.cos(a) * s, vy: Math.sin(a) * s - speed * 0.3, life: (0.6 + 0.4 * Math.random()) * life,
        max: life, size: 2.5 + 3 * Math.random(), color: pick(colors), g: gravity, rect: false, spin: 0, ang: 0 });
    }
  }
  confetti(n = 140) {
    for (let i = 0; i < n; i++) {
      this.add({ x: Math.random() * W, y: -10 - Math.random() * 200, vx: -60 + 120 * Math.random(), vy: 120 + 200 * Math.random(),
        life: 2.5 + 1.5 * Math.random(), max: 4, size: 4 + 5 * Math.random(), color: pick(PALETTE), g: 60, rect: true,
        spin: -10 + 20 * Math.random(), ang: 0 });
    }
  }
  update(dt) {
    for (const p of this.list) {
      p.life -= dt; p.vy += p.g * dt; p.vx *= 1 - 0.6 * dt; p.x += p.vx * dt; p.y += p.vy * dt; p.ang += p.spin * dt;
    }
    this.list = this.list.filter((p) => p.life > 0);
  }
  draw(ctx) {
    ctx.save();
    for (const p of this.list) {
      const fade = clamp(p.life / (p.max * 0.5), 0, 1);
      if (p.rect) {
        ctx.globalCompositeOperation = 'source-over';
        ctx.globalAlpha = 0.5 + 0.5 * fade;
        ctx.fillStyle = p.color;
        const w = p.size * Math.abs(Math.cos(p.ang)) + 1;
        ctx.fillRect(p.x - w / 2, p.y - p.size * 0.3, w, p.size * 0.6 + 1);
      } else {
        ctx.globalCompositeOperation = 'lighter';
        ctx.globalAlpha = fade * 0.35;
        ctx.fillStyle = p.color;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size * 2, 0, 7); ctx.fill();
        ctx.globalAlpha = fade;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size * 0.6, 0, 7); ctx.fill();
      }
    }
    ctx.restore();
  }
}

/** Slowly drifting, twinkling background motes. */
export class Ambient {
  constructor(n = 50) {
    this.m = Array.from({ length: n }, () => ({ x: Math.random() * W, y: Math.random() * H, vx: -8 + 16 * Math.random(),
      vy: -14 + 10 * Math.random(), r: 1 + 1.6 * Math.random(), c: pick(PALETTE.slice(0, 3)), ph: Math.random() * 7 }));
  }
  update(dt) {
    for (const m of this.m) {
      m.x = (m.x + m.vx * dt + W) % W; m.y += m.vy * dt; m.ph += dt;
      if (m.y < -10) { m.y = H + 10; m.x = Math.random() * W; }
    }
  }
  draw(ctx) {
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    for (const m of this.m) {
      ctx.globalAlpha = 0.25 + 0.2 * Math.sin(m.ph * 1.3);
      ctx.fillStyle = m.c;
      ctx.beginPath(); ctx.arc(m.x, m.y, m.r * 2.4, 0, 7); ctx.fill();
    }
    ctx.restore();
  }
}

/** Short-lived overlays: floating text, slot pulses, screen flash. */
export class Effects {
  constructor() { this.list = []; }
  add(e) { this.list.push({ age: 0, ...e }); }
  update(dt) { for (const e of this.list) e.age += dt; this.list = this.list.filter((e) => e.age < e.dur); }
  clear() { this.list = []; }
  draw(ctx) {
    for (const e of this.list) {
      const p = e.age / e.dur;
      ctx.save();
      if (e.kind === 'text') {
        ctx.globalAlpha = 1 - Math.max(0, p - 0.6) / 0.4;
        const s = 0.7 + 0.3 * easeOutBack(Math.min(1, p * 3));
        ctx.translate(e.x, e.y - (e.rise ?? 40) * easeOutCubic(p));
        ctx.scale(s, s);
        text(ctx, e.text, 0, 0, { size: e.size ?? 26, weight: 800, color: e.color, align: 'center', base: 'middle' });
      } else if (e.kind === 'pulse') {
        const g = 16 * easeOutCubic(p), a = 0.85 * (1 - easeOutCubic(p));
        ctx.beginPath();
        ctx.roundRect(e.x - g / 2, e.y - g / 2, e.w + g, e.h + g, 8);
        if (e.fill) { ctx.fillStyle = rgba(e.color, a / 3); ctx.fill(); }
        ctx.strokeStyle = rgba(e.color, a); ctx.lineWidth = 3; ctx.stroke();
      } else if (e.kind === 'flash') {
        ctx.globalAlpha = 1 - easeOutCubic(p);
        ctx.fillStyle = e.color; ctx.fillRect(0, 0, W, H);
      }
      ctx.restore();
    }
  }
}
