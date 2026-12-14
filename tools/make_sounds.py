#!/usr/bin/env python3
"""Synthesize the sound effects and the background loop in ``sounds/``.

The game needs local mp3 files because a mini-app page cannot play anything it
does not carry with it, and iOS only plays audio that came from a file or a
user gesture.  These are short, hand-tuned synth hits — no samples, no
downloads, so the files are tiny and free to regenerate:

    python3 tools/make_sounds.py        # needs numpy + ffmpeg

slide  — a plastic piece skating over the board and clacking home
tap    — a soft UI click
undo   — a short reverse blip
clear  — two horn toots, then a bright rising chime for the escape
bgm    — a 19-second kalimba-and-bass loop, seamless (the tail wraps to the head)

Run ``python3 tools/make_sounds.py`` for the five effects, or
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


def tone(freq: float, n: int, kind: str = "sine", glide: float = 1.0) -> np.ndarray:
    t = np.arange(n) / RATE
    phase = 2.0 * np.pi * np.cumsum(np.linspace(freq, freq * glide, n)) / RATE
    if kind == "sine":
        return np.sin(phase)
    if kind == "square":
        return np.sign(np.sin(phase)) * 0.6 + np.sin(phase * 2) * 0.15
    if kind == "tri":
        return 2.0 * np.abs(2.0 * ((phase / (2 * np.pi)) % 1.0) - 1.0) - 1.0
    raise ValueError(kind)


def bell(freq: float, n: int, decay: float, partials=(1.0, 2.01, 3.02, 4.2)) -> np.ndarray:
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for k, p in enumerate(partials):
        amp = 1.0 / (k + 1) ** 1.4
        out += amp * np.sin(2 * np.pi * freq * p * t) * np.exp(-t / (decay / (k + 1) ** 0.6))
    return out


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


# ---------------------------------------------------------------- voices
def make_slide() -> np.ndarray:
    n = int(0.22 * RATE)
    body = onepole_lowpass(noise(n, 11), 1800.0)
    body = onepole_highpass(body, 240.0)
    body *= env(n, 0.006, 0.055, 1.6) * 0.55
    clack = bell(196.0, int(0.09 * RATE), 0.022, (1.0, 2.4, 4.1)) * 0.9
    clack += onepole_highpass(noise(int(0.09 * RATE), 3), 2600.0) * env(int(0.09 * RATE), 0.001, 0.012) * 0.35
    out = np.zeros(n)
    place(out, body, 0.0)
    place(out, clack, 0.055, 0.9)
    return normalize(out, 0.6)


def make_tap() -> np.ndarray:
    n = int(0.07 * RATE)
    out = tone(1180.0, n, "sine", 0.86) * env(n, 0.0015, 0.011, 2.2) * 0.7
    out += onepole_highpass(noise(n, 7), 3800.0) * env(n, 0.0008, 0.004) * 0.22
    return normalize(out, 0.5)


def make_undo() -> np.ndarray:
    n = int(0.19 * RATE)
    out = tone(760.0, n, "tri", 0.62) * env(n, 0.004, 0.05, 1.5) * 0.6
    out += tone(1520.0, n, "sine", 0.62) * env(n, 0.003, 0.02, 2.0) * 0.12
    return normalize(out, 0.42)


def make_clear() -> np.ndarray:
    n = int(1.45 * RATE)
    out = np.zeros(n)
    # two friendly horn toots
    for i, at in enumerate((0.0, 0.19)):
        ln = int(0.13 * RATE)
        horn = tone(392.0, ln, "square", 1.0) * 0.5 + tone(523.25, ln, "square", 1.0) * 0.35
        horn = onepole_lowpass(horn, 2600.0)
        horn *= env(ln, 0.012, 0.10, 1.2)
        place(out, horn, at, 0.55)
    # rising chime: C5 E5 G5 C6
    for k, (freq, at) in enumerate(((523.25, 0.36), (659.25, 0.46), (783.99, 0.56), (1046.5, 0.66))):
        ln = int(0.72 * RATE)
        place(out, bell(freq, ln, 0.42) * env(ln, 0.004, 0.30, 1.0), at, 0.32)
    # sparkle
    for k in range(9):
        ln = int(0.10 * RATE)
        f = 2100.0 + 260.0 * k
        place(out, tone(f, ln, "sine") * env(ln, 0.001, 0.03, 2.0), 0.70 + 0.045 * k, 0.12)
    return normalize(out, 0.7)


VOICES = {"slide": make_slide, "tap": make_tap, "undo": make_undo, "clear": make_clear}


# ---------------------------------------------------------------- music
BPM = 100.0
BEAT = 60.0 / BPM           # 0.6 s
BAR = 4 * BEAT              # 2.4 s
BARS = 8
LOOP = BAR * BARS           # 19.2 s

# C - Am - F - G, two bars each: warm, cheerful, nothing that jars on repeat.
PROGRESSION = [
    ("C",  [48, 52, 55], [60, 64, 67]),   # C  E  G
    ("Am", [45, 48, 52], [57, 60, 64]),   # A  C  E
    ("F",  [41, 45, 48], [53, 57, 60]),   # F  A  C
    ("G",  [43, 47, 50], [55, 59, 62]),   # G  B  D
]


def midi_hz(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


def pluck(freq: float, dur: float, decay: float, bright: float = 1.0) -> np.ndarray:
    """Kalimba-ish: a couple of partials, quick bloom, long soft tail."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for k, amp in enumerate((1.0, 0.42 * bright, 0.16 * bright, 0.07)):
        out += amp * np.sin(2 * np.pi * freq * (k + 1) * t + k * 0.4) * np.exp(-t * (decay + 2.4 * k))
    attack = np.clip(t / 0.006, 0, 1)
    return out * attack


def bassnote(freq: float, dur: float) -> np.ndarray:
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    env = np.clip(t / 0.02, 0, 1) * np.exp(-t * 1.9)
    return (np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)) * env


def padchord(notes, dur: float, gain: float) -> np.ndarray:
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    env = np.clip(t / 0.35, 0, 1) * np.clip((dur - t) / 0.45, 0, 1)
    out = np.zeros(n)
    for note in notes:
        f = midi_hz(note)
        out += np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2 * t + 0.7)
    return out / max(len(notes), 1) * env * gain


def shaker(dur: float, gain: float, seed: int) -> np.ndarray:
    n = int(dur * RATE)
    raw = noise(n, seed)
    body = onepole_highpass(raw, 5200.0) * 0.7 + onepole_lowpass(raw, 9000.0) * 0.3
    env = np.clip(np.arange(n) / RATE / 0.004, 0, 1) * np.exp(-np.arange(n) / RATE * 55.0)
    return body * env * gain


def make_bgm() -> np.ndarray:
    total = int(LOOP * RATE)
    tail = int(2.0 * RATE)
    buf = np.zeros(total + tail)

    # melody: 8 bars, one entry per half bar (index into the bar, in beats)
    melody = [
        (0.0, 67, 1.0), (1.0, 64, 0.5), (1.5, 62, 0.5), (2.0, 64, 1.0),
        (4.0, 72, 1.0), (5.0, 69, 0.5), (5.5, 67, 0.5), (6.0, 69, 1.0),
        (8.0, 69, 1.0), (9.0, 72, 0.5), (9.5, 76, 0.5), (10.0, 74, 1.0),
        (12.0, 72, 1.5), (13.5, 69, 0.5),
        (16.0, 65, 1.0), (17.0, 69, 0.5), (17.5, 72, 0.5), (18.0, 69, 1.0),
        (20.0, 67, 1.0), (21.0, 71, 0.5), (21.5, 74, 0.5), (22.0, 71, 1.0),
        (24.0, 76, 1.0), (25.0, 74, 0.5), (25.5, 72, 0.5), (26.0, 69, 1.0),
        (28.0, 67, 0.5), (28.5, 69, 0.5), (29.0, 72, 1.5),
    ]
    for beat, note, length in melody:
        sig = pluck(midi_hz(note), 1.9, 1.35, 1.0) * 0.30
        place(buf, sig, beat * BEAT, 1.0)

    for bar in range(BARS):
        chord = PROGRESSION[(bar // 2) % len(PROGRESSION)]
        roots, voicing = chord[1], chord[2]
        bar_at = bar * BAR
        # broken chord on eighths
        pattern = [0, 1, 2, 1, 2, 1, 0, 1]
        for i, idx in enumerate(pattern):
            note = voicing[idx] + 12
            sig = pluck(midi_hz(note), 1.2, 2.6, 0.7) * (0.15 if i % 2 else 0.20)
            place(buf, sig, bar_at + i * BEAT / 2, 1.0)
        # bass on 1 and 3
        place(buf, bassnote(midi_hz(roots[0] - 12), 1.0) * 0.24, bar_at, 1.0)
        place(buf, bassnote(midi_hz(roots[0] - 12), 0.9) * 0.19, bar_at + 2 * BEAT, 1.0)
        place(buf, bassnote(midi_hz(roots[2] - 12), 0.55) * 0.11, bar_at + 3.5 * BEAT, 1.0)
        # warm pad under the whole bar
        place(buf, padchord(voicing, BAR, 0.055), bar_at, 1.0)
        # gentle shaker
        for i in range(8):
            acc = 0.9 if i % 2 else 0.45
            place(buf, shaker(0.09, 0.05 * acc, 100 + bar * 8 + i), bar_at + i * BEAT / 2, 1.0)
        # a soft click on 2 and 4 so it feels like a groove, not a music box
        for beat in (1, 3):
            place(buf, shaker(0.05, 0.035, 900 + bar * 4 + beat), bar_at + beat * BEAT, 1.0)

    # wrap the overhang into the head so the loop point is invisible
    out = buf[:total].copy()
    out[:tail] += buf[total:total + tail]
    out = np.tanh(out * 1.15) * 0.62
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
