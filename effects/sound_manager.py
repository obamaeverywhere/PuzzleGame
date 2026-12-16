"""Procedurally synthesised sound effects (no audio files needed).

Every sound is generated with NumPy at start-up. If the audio device cannot be
opened (headless machine, PipeWire hiccup) the game continues silently.
"""

from __future__ import annotations

import logging

import numpy as np
import pygame

log = logging.getLogger(__name__)
RATE = 44100


def _env(n: int, attack: float = 0.005, release: float = 0.08) -> np.ndarray:
    t = np.arange(n) / RATE
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    r = np.clip((n / RATE - t) / max(release, 1e-4), 0, 1)
    return a * r


def _tone(freq: float, dur: float, kind: str = "sine", decay: float = 6.0) -> np.ndarray:
    n = int(RATE * dur)
    t = np.arange(n) / RATE
    if kind == "sine":
        w = np.sin(2 * np.pi * freq * t)
    elif kind == "tri":
        w = 2 * np.abs(2 * ((freq * t) % 1) - 1) - 1
    else:  # soft square
        w = np.tanh(3 * np.sin(2 * np.pi * freq * t))
    return w * np.exp(-decay * t) * _env(n)


def _sweep(f0: float, f1: float, dur: float, decay: float = 4.0) -> np.ndarray:
    n = int(RATE * dur)
    t = np.arange(n) / RATE
    freq = np.geomspace(f0, f1, n)
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    return np.sin(phase) * np.exp(-decay * t) * _env(n)


def _noise(dur: float, decay: float = 30.0, seed: int = 0) -> np.ndarray:
    n = int(RATE * dur)
    t = np.arange(n) / RATE
    rng = np.random.default_rng(seed)
    return rng.uniform(-1, 1, n) * np.exp(-decay * t) * _env(n, 0.001, 0.01)


def _seq(*parts: tuple[float, np.ndarray]) -> np.ndarray:
    """Mix parts starting at given offsets (seconds)."""
    end = max(int(off * RATE) + len(w) for off, w in parts)
    out = np.zeros(end)
    for off, w in parts:
        s = int(off * RATE)
        out[s:s + len(w)] += w
    return out


def synthesize() -> dict[str, np.ndarray]:
    """Mono float waveforms in [-1, 1] for every game sound."""
    return {
        "click": _tone(1200, 0.05, "sine", 60) * 0.35,
        "hover": _tone(1800, 0.03, "sine", 90) * 0.12,
        "pick": _sweep(520, 880, 0.09, 25) * 0.4,
        "move": _sweep(700, 420, 0.12, 22) * 0.3,
        "correct": _seq((0, _tone(880, 0.22, "tri", 9) * 0.35),
                        (0.07, _tone(1318.5, 0.28, "tri", 8) * 0.35)),
        "wrong": _seq((0, _tone(180, 0.18, "square", 14) * 0.25),
                      (0.09, _tone(150, 0.2, "square", 14) * 0.25)),
        "shutter": _seq((0, _noise(0.04, 80, 1) * 0.6),
                        (0.07, _noise(0.06, 60, 2) * 0.5),
                        (0.0, _tone(2400, 0.03, "sine", 120) * 0.2)),
        "beep": _tone(990, 0.12, "sine", 20) * 0.3,
        "complete": _seq(*[(i * 0.11, _tone(f, 0.55, "tri", 4.5) * 0.28)
                           for i, f in enumerate([523.25, 659.25, 783.99, 1046.5, 1318.5])],
                         (0.55, _tone(1046.5, 0.9, "sine", 2.5) * 0.25)),
        "cheer": _seq((0, _sweep(600, 1400, 0.25, 6) * 0.25),
                      (0.12, _tone(1568, 0.3, "tri", 8) * 0.2)),
    }


class SoundManager:
    def __init__(self, volume: float = 0.6, muted: bool = False):
        self.volume = volume
        self.muted = muted
        self.enabled = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=RATE, size=-16, channels=2, buffer=512)
            freq, _size, channels = pygame.mixer.get_init()
            pygame.mixer.set_num_channels(16)
            for name, wave in synthesize().items():
                pcm = np.clip(wave, -1, 1)
                if freq != RATE:  # resample naively if the device forced a rate
                    idx = np.linspace(0, len(pcm) - 1, int(len(pcm) * freq / RATE))
                    pcm = np.interp(idx, np.arange(len(pcm)), pcm)
                pcm = (pcm * 32767).astype(np.int16)
                if channels > 1:
                    pcm = np.repeat(pcm[:, None], channels, axis=1)
                self.sounds[name] = pygame.sndarray.make_sound(np.ascontiguousarray(pcm))
            self.enabled = True
        except (pygame.error, ValueError, TypeError) as exc:
            log.warning("Audio disabled: %s", exc)

    def play(self, name: str, volume: float = 1.0) -> None:
        if not self.enabled or self.muted:
            return
        snd = self.sounds.get(name)
        if snd:
            snd.set_volume(max(0.0, min(1.0, self.volume * volume)))
            snd.play()

    def set_volume(self, v: float) -> None:
        self.volume = max(0.0, min(1.0, v))
