"""Audio-derived mouth-opening curves for lip-sync.

The curve for each spoken line is measured from the exact trimmed WAV that is mixed into the
video's master audio track, so the rendered mouth follows the narrator's real voice (word gaps
close the mouth, loud vowels open it) instead of a decorative oscillator. Values are one
float per video frame, relative to the line's first frame.
"""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

MAX_ENVELOPE_FRAMES = 30 * 40  # sanity cap: no single spoken line is longer than 40 s


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * max(0.0, min(1.0, q))
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def _decode_samples(raw: bytes, sampwidth: int, channels: int) -> list[float]:
    """Decode PCM bytes to mono floats in [-1, 1]."""
    if not raw or sampwidth not in (1, 2, 3, 4):
        return []
    try:
        if sampwidth == 1:
            vals = [(b - 128) / 128.0 for b in raw]
        elif sampwidth == 2:
            n = len(raw) // 2
            vals = [v / 32768.0 for v in struct.unpack(f"<{n}h", raw[: n * 2])]
        elif sampwidth == 3:
            vals = []
            for i in range(0, len(raw) - 2, 3):
                v = int.from_bytes(raw[i : i + 3], "little", signed=True)
                vals.append(v / 8388608.0)
        else:
            n = len(raw) // 4
            vals = [v / 2147483648.0 for v in struct.unpack(f"<{n}i", raw[: n * 4])]
    except (struct.error, ValueError):
        return []
    if channels > 1:
        usable = (len(vals) // channels) * channels
        vals = [sum(vals[i : i + channels]) / channels for i in range(0, usable, channels)]
    return vals


def _frame_rms(samples: list[float], sr: int, fps: int, n_frames: int) -> list[float]:
    out: list[float] = []
    total = len(samples)
    for i in range(n_frames):
        a = int(round(i * sr / fps))
        b = int(round((i + 1) * sr / fps))
        if a >= total:
            out.append(0.0)
            continue
        b = min(max(b, a + 1), total)
        seg = samples[a:b]
        if not seg:
            out.append(0.0)
            continue
        out.append(math.sqrt(sum(v * v for v in seg) / len(seg)))
    return out


def mouth_envelope(wav_path: str | Path, duration: float | None = None, fps: int = 30) -> list[float]:
    """Return mouth opening 0..1 per video frame for the spoken audio in ``wav_path``.

    Returns an empty list when the file is missing, unreadable, silent, or too short to
    measure; callers then fall back to word-timing lip-sync.
    """
    path = Path(wav_path)
    if not path.is_file():
        return []
    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            nframes = wf.getnframes()
            if sr <= 0 or channels <= 0 or nframes <= 0:
                return []
            raw = wf.readframes(nframes)
    except (wave.Error, OSError, EOFError):
        return []
    samples = _decode_samples(raw, sampwidth, channels)
    if len(samples) < max(8, sr // 20):
        return []

    wav_dur = len(samples) / float(sr)
    use_dur = wav_dur if duration is None else min(wav_dur, max(0.05, float(duration)))
    n_frames = int(math.ceil(use_dur * fps))
    if n_frames <= 0:
        return []
    n_frames = min(n_frames, MAX_ENVELOPE_FRAMES)

    rms = _frame_rms(samples, sr, fps, n_frames)
    floor = _percentile(rms, 0.10)
    ref = _percentile(rms, 0.95)
    if ref < 0.004 or ref - floor < 0.002:
        return []  # silent or flat line: better to fall back than to invent motion
    span = max(1e-6, ref - floor)

    env: list[float] = []
    prev = 0.0
    for value in rms:
        x = max(0.0, min(1.0, (value - floor) / span))
        x = x**0.6  # perceptual curve: quiet consonants still move the lips a little
        # Fast attack, gentle release (keeps the mouth from chattering between frames).
        prev = max(x, prev * 0.55)
        env.append(round(prev, 3))
    return env
