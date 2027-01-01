"""Edge TTS speech synthesis with per-line word boundaries, retries and caching.

Every line is synthesized separately so that:
  * the narrator uses en-GB-RyanNeural at about +6%,
  * every other character has a distinct voice,
  * dialogue is placed precisely on the timeline and captions match the audio word-for-word.

Edge TTS clips carry noticeable leading/trailing silence (and MP3 padding), so each clip is
trimmed to the spoken words and converted to 48 kHz mono WAV for sample-accurate mixing.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import edge_tts

from .config import Config
from .logging_utils import Logger
from .media import MediaError, probe_duration, run_ffmpeg
from .story_schema import word_tokens

TTS_CONCURRENCY = 4
LEAD_PAD = 0.06
TAIL_PAD = 0.14


class TTSError(RuntimeError):
    pass


def _line_key(scene_idx: int, line_idx: int) -> str:
    return f"s{scene_idx + 1:02d}_l{line_idx + 1}"


def _cache_key(text: str, voice: str, rate: str) -> str:
    return hashlib.sha256(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:16]


def _rate_ok(rate: str) -> bool:
    return bool(re.match(r"^[+-]\d{1,2}%$", rate or ""))


def bump_rate(rate: str, bump: int) -> str:
    """Add a positive percentage bump to a rate string such as '+6%'."""
    if not _rate_ok(rate):
        rate = "+5%"
    value = int(rate[1:-1]) + int(bump)
    value = max(-50, min(60, value))
    return f"{value:+d}%"


async def _synth_async(text: str, voice: str, rate: str, out_mp3: Path) -> list[dict[str, Any]]:
    """Stream one line from Edge TTS to an MP3 file and return word boundaries (seconds)."""
    communicate = edge_tts.Communicate(
        text, voice, rate=rate, boundary="WordBoundary", max_retries=2, connect_timeout=15, receive_timeout=60
    )
    audio = bytearray()
    words: list[dict[str, Any]] = []
    async for chunk in communicate.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio.extend(chunk["data"])
        elif ctype == "WordBoundary":
            words.append(
                {
                    "text": str(chunk.get("text", "")),
                    "start": round(float(chunk.get("offset", 0)) / 1e7, 4),
                    "duration": round(float(chunk.get("duration", 0)) / 1e7, 4),
                }
            )
    if len(audio) < 1200:
        raise TTSError("Edge TTS returned no usable audio")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp3.with_suffix(".part")
    tmp.write_bytes(bytes(audio))
    tmp.replace(out_mp3)
    return words


def fallback_words(text: str, duration: float) -> list[dict[str, Any]]:
    """Estimate word timings when the service sends no word boundaries."""
    tokens = word_tokens(text)
    if not tokens:
        return []
    weights = [max(1.0, len(t) / 4.0 + 0.6) for t in tokens]
    total = sum(weights)
    cursor = 0.05
    usable = max(0.2, duration - 0.10)
    out = []
    for tok, w in zip(tokens, weights):
        d = usable * w / total
        out.append({"text": tok, "start": round(cursor, 4), "duration": round(d, 4)})
        cursor += d
    return out


def trim_and_convert(mp3: Path, wav: Path, words: list[dict[str, Any]], raw_duration: float) -> tuple[float, list[dict[str, Any]]]:
    """Trim a synthesized clip to its spoken words, convert to WAV and rebase word timings."""
    if words:
        last_end = max(w["start"] + w["duration"] for w in words)
        t0 = max(0.0, words[0]["start"] - LEAD_PAD)
        t1 = min(raw_duration, max(last_end + TAIL_PAD, t0 + 0.25))
    else:
        t0, t1 = 0.04, max(0.3, raw_duration - 0.10)
    length = max(0.2, t1 - t0)
    tmp = wav.with_suffix(".part.wav")
    run_ffmpeg(
        ["-i", str(mp3), "-ss", f"{t0:.4f}", "-t", f"{length:.4f}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp)],
        timeout=60,
    )
    new_duration = probe_duration(tmp)
    adjusted: list[dict[str, Any]] = []
    for w in words:
        s = float(w["start"]) - t0
        e = s + float(w["duration"])
        if e <= 0.0 or s >= new_duration:
            continue
        s = max(0.0, s)
        e = min(new_duration, e)
        adjusted.append({"text": w["text"], "start": round(s, 4), "duration": round(max(0.04, e - s), 4)})
    tmp.replace(wav)
    return round(new_duration, 4), adjusted


async def _run_batch(jobs: list[dict[str, Any]], logger: Logger, max_retries: int, concurrency: int = TTS_CONCURRENCY) -> dict[str, tuple[list[dict[str, Any]] | None, str | None]]:
    sem = asyncio.Semaphore(max(1, concurrency))

    async def worker(job: dict[str, Any]) -> tuple[str, list[dict[str, Any]] | None, str | None]:
        async with sem:
            last: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    words = await _synth_async(job["text"], job["voice"], job["rate"], job["mp3"])
                    return job["key"], words, None
                except Exception as exc:  # network / service errors are retried with backoff
                    last = exc
                    logger.warning(
                        "tts_retry", line=job["key"], attempt=attempt, voice=job["voice"], error=f"{type(exc).__name__}: {str(exc)[:110]}"
                    )
                    if attempt < max_retries:
                        await asyncio.sleep(min(1.2 * attempt, 5.0))
            return job["key"], None, f"{type(last).__name__}: {str(last)[:160]}"

    results = await asyncio.gather(*(worker(j) for j in jobs))
    return {key: (words, err) for key, words, err in results}


def synthesize_story(
    story: dict[str, Any],
    work_dir: Path,
    config: Config,
    logger: Logger,
    force: bool = False,
    rate_bump: int = 0,
) -> dict[str, dict[str, Any]]:
    """Synthesize every spoken line, reusing cached valid audio when text/voice/rate are unchanged."""
    cast = {c["id"]: c for c in story["characters"]}
    lines_dir = work_dir / "audio" / "lines"
    lines_dir.mkdir(parents=True, exist_ok=True)
    max_retries = int(config.get("tts.max_retries", 4))
    concurrency = int(config.get("tts.concurrency", TTS_CONCURRENCY)) if hasattr(config, "get") else TTS_CONCURRENCY

    meta: dict[str, dict[str, Any]] = {}
    jobs: list[dict[str, Any]] = []

    for si, scene in enumerate(story["scenes"]):
        for li, line in enumerate(scene["lines"]):
            key = _line_key(si, li)
            speaker = cast[line["speaker"]]
            voice = speaker["voice"]
            rate = bump_rate(speaker.get("voiceRate", "+5%"), rate_bump)
            text = line["text"].strip()
            key_hash = _cache_key(text, voice, rate)
            stem = f"{key}_{key_hash}"
            mp3 = lines_dir / f"{stem}.mp3"
            wav = lines_dir / f"{stem}.wav"
            meta_json = lines_dir / f"{stem}.json"

            if not force and wav.exists() and meta_json.exists():
                try:
                    cached = json.loads(meta_json.read_text(encoding="utf-8"))
                    if (
                        cached.get("voice") == voice
                        and cached.get("rate") == rate
                        and cached.get("text") == text
                        and cached.get("cacheKey") == key_hash
                        and abs(probe_duration(wav) - float(cached.get("duration", 0))) < 0.06
                        and cached.get("words")
                    ):
                        meta[key] = _meta_entry(key, si, li, line["speaker"], text, voice, rate, wav, mp3, cached["duration"], cached["words"], rate_bump)
                        continue
                except Exception:
                    pass
            jobs.append({"key": key, "si": si, "li": li, "speaker": line["speaker"], "text": text, "voice": voice, "rate": rate, "hash": key_hash, "stem": stem, "mp3": mp3, "wav": wav, "meta_json": meta_json})

    if jobs:
        logger.info("tts_batch_start", lines=len(jobs), rate_bump=rate_bump, cached=len(meta))
        results = asyncio.run(_run_batch(jobs, logger, max_retries, concurrency))
        failures: list[str] = []
        for job in jobs:
            words, err = results.get(job["key"], (None, "missing result"))
            if words is None:
                failures.append(f"{job['key']}: {err}")
                continue
            raw_duration = probe_duration(job["mp3"])
            if raw_duration < 0.25:
                failures.append(f"{job['key']}: audio too short ({raw_duration:.2f}s)")
                continue
            if not words:
                words = fallback_words(job["text"], raw_duration)
            duration, adjusted = trim_and_convert(job["mp3"], job["wav"], words, raw_duration)
            if not adjusted:
                adjusted = fallback_words(job["text"], duration)
            payload = {
                "text": job["text"],
                "voice": job["voice"],
                "rate": job["rate"],
                "rateBump": rate_bump,
                "cacheKey": job["hash"],
                "duration": duration,
                "rawDuration": round(raw_duration, 4),
                "words": adjusted,
            }
            job["meta_json"].write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            meta[job["key"]] = _meta_entry(job["key"], job["si"], job["li"], job["speaker"], job["text"], job["voice"], job["rate"], job["wav"], job["mp3"], duration, adjusted, rate_bump)
        if failures:
            raise TTSError("Edge TTS failed after retries: " + " | ".join(failures[:4]))
        logger.info("tts_batch_done", synthesized=len(jobs))

    ordered = {k: meta[k] for k in sorted(meta)}
    (work_dir / "audio" / "line_meta.json").write_text(json.dumps(ordered, ensure_ascii=False, indent=1), encoding="utf-8")
    return ordered


def _meta_entry(key: str, si: int, li: int, speaker: str, text: str, voice: str, rate: str, wav: Path, mp3: Path, duration: float, words: list[dict[str, Any]], rate_bump: int) -> dict[str, Any]:
    return {
        "key": key,
        "scene": si,
        "line": li,
        "speaker": speaker,
        "text": text,
        "voice": voice,
        "rate": rate,
        "rateBump": rate_bump,
        "file": str(wav),
        "mp3": str(mp3),
        "duration": float(duration),
        "words": words,
    }


def verify_tts_meta(meta: dict[str, dict[str, Any]]) -> list[str]:
    """Return a list of problems with generated TTS metadata (empty when healthy)."""
    problems: list[str] = []
    if not meta:
        return ["no synthesized lines"]
    for key, m in meta.items():
        path = Path(m.get("file", ""))
        if not path.exists():
            problems.append(f"{key}: missing audio file")
            continue
        if path.suffix.lower() != ".wav":
            problems.append(f"{key}: expected trimmed WAV clip, got {path.suffix}")
        if float(m.get("duration", 0)) < 0.25:
            problems.append(f"{key}: duration too short")
        if not m.get("words"):
            problems.append(f"{key}: no word timings")
        else:
            last = max(w["start"] + w["duration"] for w in m["words"])
            if last > float(m["duration"]) + 0.20:
                problems.append(f"{key}: word timings exceed audio duration ({last:.2f} > {m['duration']:.2f})")
    return problems
