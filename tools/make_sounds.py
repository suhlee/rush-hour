#!/usr/bin/env python3
"""Synthesize the sound effects and the background loop in ``sounds/``.

The game needs local mp3 files because a mini-app page cannot play anything it
does not carry with it, and iOS only plays audio that came from a file or a
user gesture.  These are short, hand-tuned synth hits — no samples, no
downloads, so the files are tiny and free to regenerate:

    python3 tools/make_sounds.py        # needs numpy + ffmpeg

slide  — a plastic piece skating over the tray, clacking into its pocket
tap    — a crisp plastic UI click
undo   — a short reverse blip
horn   — "빵~빵!" a cheerful two-tone toy car horn (two blasts)
clear  — two happy honks, an engine rev, then a bright rising chime
bgm    — a 29-second 132 BPM funky arcade loop, seamless (tail wraps to head)

Run ``python3 tools/make_sounds.py`` for everything, or
``python3 tools/make_sounds.py bgm`` to rebuild only the loop.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "sounds"


# ------------------------------------------------------------------ helpers
def env(n: int, attack: float, decay: float, power: float = 2.0) -> np.ndarray:
    """Attack/decay envelope in seconds."""
    t = np.arange(n) / RATE
    a = max(attack, 1e-4)
    d = max(decay, 1e-4)
    rise = np.clip(t / a, 0.0, 1.0)
    fall = np.exp(-((t - a).clip(min=0.0) / d) ** 1.0 * power)
    return rise * fall


def noise(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal(n)


def onepole_lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    a = np.exp(-2.0 * np.pi * cutoff / RATE)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = (1.0 - a) * v + a * acc
        y[i] = acc
    return y


def onepole_highpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    return x - onepole_lowpass(x, cutoff)


def bandpass(x: np.ndarray, freq: float, q: float = 2.0) -> np.ndarray:
    """Two-pole resonator — a plastic part rings at these frequencies."""
    w0 = 2.0 * np.pi * freq / RATE
    alpha = np.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = alpha / a0
    b2 = -alpha / a0
    a1 = -2.0 * np.cos(w0) / a0
    a2 = (1.0 - alpha) / a0
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i in range(len(x)):
        v = x[i]
        out = b0 * v + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, v
        y2, y1 = y1, out
        y[i] = out
    return y


def bright_noise(n: int, seed: int, taps: int = 1) -> np.ndarray:
    """Noise tilted up — cheap high pass by difference, no sample loop."""
    x = noise(n, seed)
    for _ in range(taps):
        x = np.diff(x, prepend=0.0)
    return x


def tone(freq: float, n: int, kind: str = "sine", glide: float = 1.0) -> np.ndarray:
    t = np.arange(n) / RATE
    phase = 2.0 * np.pi * np.cumsum(np.linspace(freq, freq * glide, n)) / RATE
    if kind == "sine":
        return np.sin(phase)
    if kind == "square":
        return np.sign(np.sin(phase)) * 0.6 + np.sin(phase * 2) * 0.15
    if kind == "tri":
        return 2.0 * np.abs(2.0 * ((phase / (2 * np.pi)) % 1.0) - 1.0) - 1.0
    if kind == "saw":
        return 2.0 * ((phase / (2 * np.pi)) % 1.0) - 1.0
    raise ValueError(kind)


def bell(freq: float, n: int, decay: float, partials=(1.0, 2.01, 3.02, 4.2)) -> np.ndarray:
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for k, p in enumerate(partials):
        amp = 1.0 / (k + 1) ** 1.4
        out += amp * np.sin(2 * np.pi * freq * p * t) * np.exp(-t / (decay / (k + 1) ** 0.6))
    return out


def highpass_fft(x: np.ndarray, cutoff: float, order: int = 4) -> np.ndarray:
    """Fourth-order high pass in the frequency domain — exact for a loop."""
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / RATE)
    gain = 1.0 / (1.0 + (cutoff / np.maximum(freqs, 1e-9)) ** order)
    return np.fft.irfft(spec * gain, len(x))


def place(buf: np.ndarray, sig: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * RATE)
    end = min(len(buf), start + len(sig))
    if end > start:
        buf[start:end] += sig[: end - start] * gain


def normalize(x: np.ndarray, peak: float = 0.72) -> np.ndarray:
    m = float(np.max(np.abs(x))) or 1.0
    x = x / m * peak
    # 4 ms fade in/out so nothing clicks
    fade = int(0.004 * RATE)
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x


# ------------------------------------------------------------------ voices
def make_slide() -> np.ndarray:
    """A chunky plastic piece skating, then snapping into its pocket."""
    n = int(0.20 * RATE)

    # the skate: mid-band noise with a soft swell
    rub = bright_noise(n, 11, 1)
    rub = onepole_lowpass(rub, 4200.0)
    rub = bandpass(rub, 1500.0, 1.1)
    rub *= env(n, 0.004, 0.045, 1.4)
    # a little rumble so the piece has weight
    rub += onepole_lowpass(noise(n, 12), 380.0) * env(n, 0.004, 0.05, 1.6) * 0.5

    out = np.zeros(n + int(0.10 * RATE))
    place(out, rub * 0.55, 0.0)

    # the clack: two plasticky partials plus a dry click
    clack_n = int(0.10 * RATE)
    clack = bandpass(noise(clack_n, 3), 1250.0, 7.0) * 1.6
    clack += bandpass(noise(clack_n, 4), 2600.0, 9.0) * 1.0
    clack += bandpass(noise(clack_n, 5), 640.0, 5.0) * 0.6
    clack *= env(clack_n, 0.0008, 0.014, 1.0)
    clack += bright_noise(clack_n, 6, 2) * env(clack_n, 0.0004, 0.004) * 0.45
    place(out, clack, 0.062, 0.95)

    # the settle: softer, a touch later
    settle_n = int(0.08 * RATE)
    settle = bandpass(noise(settle_n, 9), 1750.0, 6.0) * env(settle_n, 0.0008, 0.012)
    place(out, settle, 0.098, 0.40)
    return normalize(out, 0.74)


def make_tap() -> np.ndarray:
    """A crisp, hollow plastic click."""
    n = int(0.075 * RATE)
    out = tone(1320.0, n, "sine", 0.82) * env(n, 0.0012, 0.010, 2.2) * 0.55
    out += tone(2640.0, n, "sine", 0.9) * env(n, 0.001, 0.005, 2.4) * 0.18
    out += bandpass(noise(n, 7), 3200.0, 5.0) * env(n, 0.0006, 0.005) * 1.1
    return normalize(out, 0.5)


def make_undo() -> np.ndarray:
    """A short plastic blip that falls away."""
    n = int(0.17 * RATE)
    out = tone(720.0, n, "tri", 0.58) * env(n, 0.004, 0.045, 1.5) * 0.6
    out += tone(1440.0, n, "sine", 0.58) * env(n, 0.003, 0.018, 2.0) * 0.1
    out += bandpass(noise(n, 13), 2100.0, 4.0) * env(n, 0.001, 0.008) * 0.3
    return normalize(out, 0.44)


def horn_blast(dur: float, lift: float = 1.0) -> np.ndarray:
    """One "빵" — two reeds a major third apart, buzzy like a toy car horn."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    sig = np.zeros(n)
    for f in (392.0 * lift, 494.0 * lift, 784.0 * lift * 0.5):
        ph = 2.0 * np.pi * f * t
        # a reed-ish stack of harmonics, gently detuned against its partner
        sig += (np.sin(ph + 0.3)
                + 0.55 * np.sin(2 * ph)
                + 0.30 * np.sin(3 * ph + 0.9)
                + 0.16 * np.sin(4 * ph)
                + 0.09 * np.sin(5 * ph + 1.2))
    sig = np.tanh(sig * 0.55)                      # brass-like saturation
    sig *= 1.0 + 0.05 * np.sin(2 * np.pi * 31.0 * t)   # a breath of tremolo
    rise = np.clip(t / 0.012, 0, 1)
    fall = np.clip((dur - t) / 0.05, 0, 1)
    return sig * rise * fall


def make_horn() -> np.ndarray:
    """빵~빵! — a long blast then a brighter, shorter one."""
    out = np.zeros(int(0.46 * RATE))
    place(out, horn_blast(0.17, 1.0), 0.0, 0.85)
    place(out, horn_blast(0.14, 1.06), 0.20, 0.80)
    # a dab of air after the second blast so it does not stop dead
    place(out, bandpass(noise(int(0.09 * RATE), 21), 900.0, 1.2)
          * env(int(0.09 * RATE), 0.002, 0.03) * 0.10, 0.20)
    return normalize(out, 0.72)


def make_clear() -> np.ndarray:
    """Escape: happy honks, an engine revving away, then the victory chime."""
    out = np.zeros(int(1.85 * RATE))

    # two quick celebratory honks
    place(out, horn_blast(0.16, 1.0), 0.0, 0.62)
    place(out, horn_blast(0.13, 1.12), 0.19, 0.56)

    # the engine rev: a saw that climbs, wobbling, then fades into the distance
    rev_n = int(0.72 * RATE)
    t = np.arange(rev_n) / RATE
    curve = 96.0 + 210.0 * (t / 0.72) ** 1.35
    phase = 2.0 * np.pi * np.cumsum(curve) / RATE
    saw = np.zeros(rev_n)
    for k in range(1, 9):
        saw += (1.0 / k) * np.sin(k * phase + k * 0.4)
    saw = np.tanh(saw * 0.7)
    saw += bright_noise(rev_n, 31, 1) * 0.10
    rev_env = np.clip(t / 0.05, 0, 1) * np.exp(-t * 3.1)
    place(out, saw * rev_env * 0.55, 0.34)

    # rising chime: C5 E5 G5 C6
    for freq, at in ((523.25, 0.62), (659.25, 0.70), (783.99, 0.78), (1046.5, 0.86)):
        ln = int(0.80 * RATE)
        place(out, bell(freq, ln, 0.44) * env(ln, 0.004, 0.32), at, 0.30)
    # a burst of arcade sparkle
    for k in range(10):
        ln = int(0.09 * RATE)
        freq = 2000.0 + 240.0 * k
        place(out, tone(freq, ln, "sine") * env(ln, 0.001, 0.028, 2.0), 0.90 + 0.036 * k, 0.11)
    return normalize(out, 0.74)


VOICES = {
    "slide": make_slide,
    "tap": make_tap,
    "undo": make_undo,
    "horn": make_horn,
    "clear": make_clear,
}


# ------------------------------------------------------------------ music
BPM = 132.0
BEAT = 60.0 / BPM           # 0.4545 s
STEP = BEAT / 4.0           # sixteenth note
BAR = 4 * BEAT              # 1.818 s
BARS = 16
LOOP = BAR * BARS           # 29.09 s


def midi_hz(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


# i - VI - III - VII, twice, with a iv - V turnaround that pulls back to i.
CHORDS = [
    ("Am", 45, [57, 60, 64, 67]),
    ("Am", 45, [57, 60, 64, 67]),
    ("F",  41, [53, 57, 60, 64]),
    ("F",  41, [53, 57, 60, 64]),
    ("C",  48, [55, 60, 64, 67]),
    ("C",  48, [55, 60, 64, 67]),
    ("G",  43, [55, 59, 62, 64]),
    ("G",  43, [55, 59, 62, 64]),
    ("Am", 45, [57, 60, 64, 67]),
    ("Am", 45, [57, 60, 64, 67]),
    ("F",  41, [53, 57, 60, 64]),
    ("F",  41, [53, 57, 60, 64]),
    ("Dm", 38, [50, 57, 60, 62]),
    ("Dm", 38, [50, 57, 60, 62]),
    ("E7", 40, [52, 56, 59, 62]),
    ("E7", 40, [52, 56, 59, 62]),
]


# ---- percussion
def drum_kick(seed: int = 1) -> np.ndarray:
    n = int(0.30 * RATE)
    t = np.arange(n) / RATE
    freq = 58.0 + 150.0 * np.exp(-t * 30.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / RATE
    body = np.sin(phase) * np.exp(-t * 7.5)
    click = bright_noise(n, seed, 1) * np.exp(-t * 260.0) * 0.30
    return body + click


def drum_snare(seed: int = 2) -> np.ndarray:
    n = int(0.20 * RATE)
    t = np.arange(n) / RATE
    body = (np.sin(2 * np.pi * 186.0 * t) * 0.35 + np.sin(2 * np.pi * 279.0 * t) * 0.18)
    body *= np.exp(-t * 26.0)
    rattle = bright_noise(n, seed, 1) * np.exp(-t * 17.0)
    return body + rattle * 0.75


def drum_clap(seed: int = 3) -> np.ndarray:
    n = int(0.20 * RATE)
    out = np.zeros(n)
    for k, at in enumerate((0.0, 0.011, 0.023)):
        ln = int(0.16 * RATE)
        burst = bandpass(bright_noise(ln, seed + k, 1), 1700.0, 1.0)
        burst *= env(ln, 0.0006, 0.030 if k < 2 else 0.055)
        place(out, burst, at, 0.9 - 0.18 * k)
    return out


def drum_hat(seed: int = 4, length: float = 0.045) -> np.ndarray:
    n = int(length * RATE)
    x = bright_noise(n, seed, 1)
    return x * env(n, 0.0004, length * 0.22, 1.0) * 0.9


def drum_shaker(seed: int = 5) -> np.ndarray:
    n = int(0.06 * RATE)
    x = bright_noise(n, seed, 1) * 0.7 + bright_noise(n, seed + 40, 0) * 0.3
    return x * env(n, 0.001, 0.012, 1.2)


# ---- pitched voices
def bass_note(freq: float, dur: float, vel: float = 1.0) -> np.ndarray:
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for k in range(1, 9):
        out += (1.0 / k) * np.sin(2 * np.pi * freq * k * t + k * 0.25)
    out = np.tanh(out * 0.8)
    e = np.clip(t / 0.006, 0, 1) * np.exp(-t * 8.5) * np.clip((dur - t) / 0.03, 0, 1)
    return out * e * vel


def stab_note(freqs, dur: float, vel: float = 1.0) -> np.ndarray:
    """A short funky clav/rhodes chord stab."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for f in freqs:
        out += np.sin(2 * np.pi * f * t) * 0.8
        out += np.sin(2 * np.pi * f * 2.0 * t + 0.6) * 0.22
        out += np.sin(2 * np.pi * f * 1.004 * t) * 0.3      # slight chorus
    e = np.clip(t / 0.004, 0, 1) * np.exp(-t * 13.0)
    return out * e * vel / max(len(freqs), 1)


def lead_note(freq: float, dur: float, vel: float = 1.0) -> np.ndarray:
    """Punchy arcade lead: starts a hair sharp and settles, with sparkle."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    bend = 1.0 + 0.012 * np.exp(-t * 40.0)
    phase = 2.0 * np.pi * freq * np.cumsum(bend) / RATE
    out = (np.sin(phase) + 0.42 * np.sin(2 * phase + 0.3)
           + 0.18 * np.sin(3 * phase) + 0.08 * np.sin(4 * phase))
    out += np.sin(2 * np.pi * freq * 1.003 * np.cumsum(bend) / RATE) * 0.25
    e = np.clip(t / 0.006, 0, 1) * np.exp(-t * 3.4) * np.clip((dur - t) / 0.04, 0, 1)
    return out * e * vel


def pad_note(freqs, dur: float, gain: float) -> np.ndarray:
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    e = np.clip(t / 0.25, 0, 1) * np.clip((dur - t) / 0.35, 0, 1)
    out = np.zeros(n)
    for f in freqs:
        out += np.sin(2 * np.pi * f * t) + 0.28 * np.sin(2 * np.pi * f * 2 * t + 0.8)
    return out / max(len(freqs), 1) * e * gain


# 16-step funk bass line: (sixteenth, semitones above the root, velocity)
BASS_LINE = [
    (0, 0, 1.0), (2, 0, 0.62), (3, 12, 0.80), (6, 0, 0.66),
    (7, 7, 0.55), (8, 0, 0.95), (10, 0, 0.58), (11, 12, 0.72),
    (13, 10, 0.50), (14, 0, 0.62),
]

# The hook, 8 bars; (bar index, sixteenth, midi, length in sixteenths, velocity)
MELODY_A = [
    (0, 0, 76, 3, 1.00), (0, 3, 74, 1, 0.62), (0, 4, 72, 3, 0.86), (0, 7, 69, 1, 0.58),
    (0, 8, 69, 3, 0.92), (0, 12, 71, 1, 0.55), (0, 13, 72, 3, 0.70),
    (1, 0, 76, 3, 0.98), (1, 3, 79, 1, 0.60), (1, 4, 76, 3, 0.84), (1, 7, 74, 1, 0.56),
    (1, 8, 72, 4, 0.88), (1, 12, 69, 4, 0.72),
    (2, 0, 72, 3, 0.96), (2, 3, 69, 1, 0.58), (2, 4, 67, 3, 0.82), (2, 7, 69, 1, 0.55),
    (2, 8, 72, 3, 0.90), (2, 11, 76, 2, 0.66), (2, 13, 74, 3, 0.70),
    (3, 0, 72, 3, 0.94), (3, 3, 76, 1, 0.60), (3, 4, 77, 3, 0.86), (3, 7, 76, 1, 0.55),
    (3, 8, 72, 5, 0.88), (3, 13, 69, 3, 0.62),
    (4, 0, 67, 3, 0.95), (4, 3, 72, 1, 0.58), (4, 4, 76, 3, 0.84), (4, 7, 79, 1, 0.60),
    (4, 8, 76, 3, 0.88), (4, 11, 72, 2, 0.62), (4, 13, 74, 3, 0.70),
    (5, 0, 79, 3, 0.96), (5, 3, 76, 1, 0.58), (5, 4, 74, 3, 0.82), (5, 7, 72, 1, 0.54),
    (5, 8, 71, 4, 0.86), (5, 12, 67, 4, 0.68),
    (6, 0, 74, 3, 0.94), (6, 3, 71, 1, 0.56), (6, 4, 67, 3, 0.80), (6, 7, 71, 1, 0.54),
    (6, 8, 74, 3, 0.90), (6, 11, 79, 2, 0.66), (6, 13, 77, 3, 0.68),
    (7, 0, 74, 3, 0.92), (7, 3, 76, 1, 0.58), (7, 4, 79, 4, 0.88), (7, 9, 83, 5, 0.80),
]

MELODY_B = [
    (8, 0, 81, 3, 0.98), (8, 3, 79, 1, 0.60), (8, 4, 76, 3, 0.86), (8, 7, 72, 1, 0.56),
    (8, 8, 76, 3, 0.90), (8, 11, 79, 2, 0.64), (8, 13, 81, 3, 0.72),
    (9, 0, 84, 3, 1.00), (9, 3, 81, 1, 0.62), (9, 4, 79, 3, 0.86), (9, 7, 76, 1, 0.56),
    (9, 8, 72, 5, 0.88), (9, 13, 74, 3, 0.64),
    (10, 0, 72, 3, 0.96), (10, 3, 76, 1, 0.58), (10, 4, 77, 3, 0.84), (10, 7, 76, 1, 0.55),
    (10, 8, 72, 3, 0.88), (10, 11, 69, 2, 0.62), (10, 13, 72, 3, 0.70),
    (11, 0, 77, 3, 0.94), (11, 3, 76, 1, 0.56), (11, 4, 72, 3, 0.82), (11, 7, 69, 1, 0.54),
    (11, 8, 76, 5, 0.86), (11, 13, 72, 3, 0.62),
    (12, 0, 74, 3, 0.95), (12, 3, 72, 1, 0.58), (12, 4, 69, 3, 0.82), (12, 7, 74, 1, 0.56),
    (12, 8, 77, 3, 0.90), (12, 11, 81, 2, 0.66), (12, 13, 79, 3, 0.70),
    (13, 0, 77, 3, 0.94), (13, 3, 74, 1, 0.56), (13, 4, 72, 3, 0.80), (13, 7, 69, 1, 0.54),
    (13, 8, 74, 5, 0.86), (13, 13, 77, 3, 0.62),
    (14, 0, 76, 3, 0.96), (14, 3, 74, 1, 0.58), (14, 4, 71, 3, 0.84), (14, 7, 69, 1, 0.56),
    (14, 8, 71, 3, 0.90), (14, 11, 74, 2, 0.66), (14, 13, 76, 3, 0.70),
    (15, 0, 80, 3, 0.98), (15, 3, 76, 1, 0.60), (15, 4, 74, 3, 0.86), (15, 7, 71, 1, 0.55),
    (15, 8, 68, 4, 0.84), (15, 12, 71, 4, 0.70),
]


def make_bgm() -> np.ndarray:
    total = int(round(LOOP * RATE))
    tail = int(2.0 * RATE)
    buf = np.zeros(total + tail)
    kick = drum_kick()
    snare = drum_snare()
    clap = drum_clap()
    hat = drum_hat()
    hat_open = drum_hat(seed=8, length=0.13)
    shaker = drum_shaker()

    for bar in range(BARS):
        name, root, voicing = CHORDS[bar]
        at = bar * BAR
        step = lambda k: at + k * STEP

        # --- drums
        for k in (0, 8, 14):
            place(buf, kick, step(k), 0.90 if k == 0 else 0.74)
        if bar % 4 == 3:
            place(buf, kick, step(11), 0.50)
        place(buf, snare, step(4), 0.62)
        place(buf, clap, step(12), 0.46)
        for k in range(16):
            acc = 0.9 if k % 4 == 2 else (0.55 if k % 2 == 0 else 0.34)
            place(buf, hat, step(k), 0.20 * acc)
        if bar % 4 == 2:
            place(buf, hat_open, step(14), 0.16)
        for k in (2, 6, 10, 14):
            place(buf, shaker, step(k), 0.10)

        # --- bass
        for k, off, vel in BASS_LINE:
            note = root - 12 + off
            place(buf, bass_note(midi_hz(note), 0.26), step(k), 0.60 * vel)

        # --- chord stabs on the up-beats (the funk in the loop)
        chord = [midi_hz(n) for n in voicing]
        for k, vel in ((2, 0.55), (6, 0.42), (10, 0.58), (14, 0.46)):
            place(buf, stab_note(chord, 0.13), step(k), 0.29 * vel)

        # --- a warm pad to glue the bar together
        place(buf, pad_note(chord, BAR, 0.055), at)

        # --- arpeggio sparkle every four bars
        if bar % 4 == 3:
            for i in range(6):
                note = voicing[i % 3] + 24
                place(buf, lead_note(midi_hz(note), 0.16, 0.32), step(9 + i), 0.13)

    for bar, k, note, length, vel in MELODY_A + MELODY_B:
        place(buf, lead_note(midi_hz(note), length * STEP * 1.05, vel),
              bar * BAR + k * STEP, 0.34)

    # wrap the overhang into the head so the loop point is invisible
    out = buf[:total].copy()
    out[:tail] += buf[total:total + tail]
    # clear the sub-bass that a phone speaker cannot play anyway, so the kick
    # and the bassline keep their punch instead of eating the headroom
    out = highpass_fft(out, 42.0)
    out = np.tanh(out * 0.95) * 0.63
    return out


def write_mp3(name: str, audio: np.ndarray) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / f"{name}.wav"
        pcm = np.clip(audio, -1.0, 1.0)
        data = (pcm * 32767.0).astype(np.int16)
        with wave.open(str(wav), "w") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(RATE)
            fh.writeframes(data.tobytes())
        target = OUT / f"{name}.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
             "-codec:a", "libmp3lame", "-b:a", "96k", "-ar", "44100", "-ac", "1",
             "-metadata", "title=" + name, str(target)],
            check=True,
        )
        return target


def main(argv=None) -> int:
    wanted = argv or []
    voices = {k: v for k, v in VOICES.items() if not wanted or k in wanted}
    if not wanted or "bgm" in wanted:
        audio = make_bgm()
        path = write_mp3("bgm", audio)
        print(f"{path.name:10s} {len(audio) / RATE:.2f}s  {path.stat().st_size / 1024:.1f} KB  (loops)")
    for name, make in voices.items():
        audio = make()
        path = write_mp3(name, audio)
        print(f"{path.name:10s} {len(audio) / RATE:.2f}s  {path.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
