// Procedurally synthesised sound effects (Web Audio, no audio files).
// Browsers only allow audio after a click or key press; unlock() is called
// from the start overlay's click.

export class Sound {
  constructor(volume = 0.6, muted = false) {
    this.volume = volume;
    this.muted = muted;
    this.ctx = null;
  }

  unlock() {
    try {
      this.ctx ??= new (window.AudioContext || window.webkitAudioContext)();
      if (this.ctx.state === 'suspended') this.ctx.resume();
    } catch { this.ctx = null; }
  }

  tone(freq, dur, { type = 'sine', vol = 0.3, at = 0, slideTo = null, decay = 6 } = {}) {
    const c = this.ctx;
    const t = c.currentTime + at;
    const o = c.createOscillator(), g = c.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, t);
    if (slideTo) o.frequency.exponentialRampToValueAtTime(slideTo, t + dur);
    const peak = vol * this.volume;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(Math.max(peak, 0.0002), t + 0.005);
    g.gain.exponentialRampToValueAtTime(0.0001, t + Math.min(dur, 3 / decay + 0.02));
    o.connect(g).connect(c.destination);
    o.start(t); o.stop(t + dur + 0.05);
  }

  noise(dur, vol, at = 0) {
    const c = this.ctx, n = Math.floor(c.sampleRate * dur);
    const buf = c.createBuffer(1, n, c.sampleRate), d = buf.getChannelData(0);
    for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (n / 5));
    const s = c.createBufferSource(), g = c.createGain();
    s.buffer = buf; g.gain.value = vol * this.volume;
    s.connect(g).connect(c.destination);
    s.start(c.currentTime + at);
  }

  play(name, k = 1) {
    if (this.muted || !this.ctx || this.ctx.state !== 'running') return;
    switch (name) {
      case 'click': this.tone(1200, 0.05, { vol: 0.25 * k, decay: 60 }); break;
      case 'hover': this.tone(1800, 0.03, { vol: 0.06 * k, decay: 90 }); break;
      case 'pick': this.tone(520, 0.09, { vol: 0.3 * k, slideTo: 880, decay: 25 }); break;
      case 'move': this.tone(700, 0.12, { vol: 0.22 * k, slideTo: 420, decay: 22 }); break;
      case 'correct':
        this.tone(880, 0.22, { type: 'triangle', vol: 0.3 * k, decay: 9 });
        this.tone(1318.5, 0.28, { type: 'triangle', vol: 0.3 * k, at: 0.07, decay: 8 }); break;
      case 'wrong':
        this.tone(180, 0.18, { type: 'square', vol: 0.08 * k, decay: 14 });
        this.tone(150, 0.2, { type: 'square', vol: 0.08 * k, at: 0.09, decay: 14 }); break;
      case 'shutter': this.noise(0.04, 0.5 * k); this.noise(0.06, 0.4 * k, 0.07); break;
      case 'beep': this.tone(990, 0.12, { vol: 0.25 * k, decay: 20 }); break;
      case 'cheer':
        this.tone(600, 0.25, { vol: 0.2 * k, slideTo: 1400, decay: 6 });
        this.tone(1568, 0.3, { type: 'triangle', vol: 0.18 * k, at: 0.12, decay: 8 }); break;
      case 'complete':
        [523.25, 659.25, 783.99, 1046.5, 1318.5].forEach((f, i) =>
          this.tone(f, 0.55, { type: 'triangle', vol: 0.24 * k, at: i * 0.11, decay: 4.5 }));
        this.tone(1046.5, 0.9, { vol: 0.2 * k, at: 0.55, decay: 2.5 }); break;
      default: break;
    }
  }
}
