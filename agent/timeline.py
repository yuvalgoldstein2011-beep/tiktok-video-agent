"""Turn a validated story + TTS word timings into the render timeline and caption cues."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .lip_sync import mouth_envelope
from .story_schema import word_tokens


class TimelineError(ValueError):
    """Raised when spoken audio cannot be laid out inside the 80-90 second contract."""


@dataclass
class LayoutParams:
    lead: float
    line_gap: float
    scene_tail: float
    hold: float
    endcard: float
    tail_hold: float = 0.0


def _layout(scene_line_durations: list[list[float]], p: LayoutParams, min_scene: float = 2.1) -> tuple[list[dict[str, Any]], float, float]:
    """Place scenes and lines back-to-back. Returns (placements, content_end, total).

    Scenes always last at least ``min_scene`` seconds, so a one-word line still gets a
    readable beat (and the camera a moment to land the reaction) before the next cut.
    """
    placements: list[dict[str, Any]] = []
    t = 0.0
    for si, durations in enumerate(scene_line_durations):
        scene_start = t
        cursor = t + (p.lead if si == 0 else 0.0)
        lines = []
        for li, d in enumerate(durations):
            if li > 0:
                cursor += p.line_gap
            lines.append({"start": cursor, "end": cursor + d})
            cursor += d
        scene_end = max(cursor + p.scene_tail, scene_start + min_scene)
        placements.append({"start": scene_start, "end": scene_end, "lines": lines})
        t = scene_end
    content_end = t + p.tail_hold
    return placements, content_end, content_end + p.hold + p.endcard


# Pacing tiers from most generous to tightest. The first tier whose total runtime fits
# inside the hard maximum is used (keeping breathing room whenever the speech allows it).
LAYOUT_TIERS: list[LayoutParams] = [
    LayoutParams(lead=0.34, line_gap=0.15, scene_tail=0.28, hold=0.40, endcard=2.4),
    LayoutParams(lead=0.22, line_gap=0.09, scene_tail=0.16, hold=0.18, endcard=2.0),
    LayoutParams(lead=0.12, line_gap=0.05, scene_tail=0.11, hold=0.10, endcard=2.0),
]
FIT_MARGIN = 0.12  # keep this far below the hard maximum, to absorb encoder rounding


def _fit_layout(scene_line_durations: list[list[float]], min_seconds: float, max_seconds: float, min_scene: float = 2.1) -> tuple[LayoutParams, list[dict[str, Any]], float, float, float]:
    """Find layout parameters that put the finished video inside [min_seconds, max_seconds]."""
    base: LayoutParams | None = None
    placements: list[dict[str, Any]] = []
    content_end = total = 0.0
    for tier in LAYOUT_TIERS:
        p = LayoutParams(**vars(tier))
        placements, content_end, total = _layout(scene_line_durations, p, min_scene)
        if total <= max_seconds - FIT_MARGIN:
            base = p
            break
    if base is None:
        tight = LayoutParams(**vars(LAYOUT_TIERS[-1]))
        _, _, tight_total = _layout(scene_line_durations, tight, min_scene)
        raise TimelineError(
            f"Speech is too long: even with tight pacing the video is {tight_total:.2f}s (max {max_seconds:.0f}s); re-synthesize faster or shorten the script"
        )

    target = min_seconds + 0.35
    n_scenes = max(1, len(scene_line_durations))

    if total < target:
        need = target - total
        # 1) breathe between scenes (also holds the final shot a little)
        add = min(0.55, need / n_scenes)
        base.scene_tail += add
        need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 2) slightly longer lead-in
        if need > 0:
            add = min(0.35, need / n_scenes)
            base.lead += add
            need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 3) longer end card (nice, intentional outro)
        if need > 0:
            add = min(0.9, need)
            base.endcard += add
            need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 4) dialogue pauses
        if need > 0:
            n_gaps = max(1, sum(max(0, len(d) - 1) for d in scene_line_durations))
            add = min(0.20, need / n_gaps)
            base.line_gap += add
            need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 5) final hold before the end card
        if need > 0:
            add = min(1.5, need)
            base.hold += add
            need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 6) extended scene tails
        if need > 0:
            add = min(1.0, need / n_scenes)
            base.scene_tail += add
            need = target - _layout(scene_line_durations, base, min_scene)[2]
        # 7) tail hold on the last shot
        if need > 0:
            base.tail_hold += need
        placements, content_end, total = _layout(scene_line_durations, base, min_scene)

    if total < min_seconds or total > max_seconds:
        raise TimelineError(f"Could not fit video into {min_seconds:.0f}-{max_seconds:.0f}s (got {total:.2f}s)")
    return base, placements, content_end, total, base.endcard


# ----------------------------------------------------------------- captions
def _ends_sentence(token: str) -> bool:
    t = token.strip()
    return bool(t) and t[-1] in ".!?"


def _ends_clause(token: str) -> bool:
    t = token.strip()
    return bool(t) and (t[-1] in ",;:—" or t.endswith("..."))


def _norm_word(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalnum() or ch == "'")


def _mark_highlights(words: list[dict[str, Any]], phrases: list[str]) -> None:
    tokens = [_norm_word(w["text"]) for w in words]
    for w in words:
        w["highlight"] = False
    for phrase in phrases or []:
        target = [_norm_word(t) for t in word_tokens(phrase)]
        target = [t for t in target if t]
        if not target:
            continue
        n = len(target)
        matched = False
        for i in range(0, len(tokens) - n + 1):
            if tokens[i : i + n] == target:
                for j in range(i, i + n):
                    words[j]["highlight"] = True
                matched = True
        if not matched and n == 1:
            for i, t in enumerate(tokens):
                if t.startswith(target[0]) or target[0].startswith(t) and len(t) >= 3:
                    words[i]["highlight"] = True


def _split_sentences(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        if _ends_sentence(w["text"]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _split_clauses(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        if _ends_clause(w["text"]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


BREAK_BEFORE = {"but", "because", "so", "then", "who", "what", "when", "where", "why", "how", "if", "or", "in", "at", "on", "with", "for", "to", "of", "from"}
AUXILIARIES = {"is", "are", "was", "were", "be", "been", "will", "would", "can", "could", "should", "has", "have", "had", "did", "does"}


def _chunk_text(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Split a sentence into short phrases that read well as punchy burned-in captions."""
    if not words:
        return []

    def char_len(ws: list[dict[str, Any]]) -> int:
        return len(" ".join(w["text"] for w in ws))

    if len(words) <= 6 and char_len(words) <= 30:
        return [words]

    clauses = _split_clauses(words)
    merged: list[list[dict[str, Any]]] = []
    for clause in clauses:
        if merged and len(merged[-1]) + len(clause) <= 4 and char_len(merged[-1] + clause) <= 26:
            merged[-1] = merged[-1] + clause
        else:
            merged.append(clause)

    result: list[list[dict[str, Any]]] = []
    for part in merged:
        if len(part) <= 5 and char_len(part) <= 30:
            result.append(part)
            continue
        cur: list[dict[str, Any]] = []
        for w in part:
            if cur:
                low = _norm_word(w["text"])
                needs_break = (low in BREAK_BEFORE and len(cur) >= 3) or (low in AUXILIARIES and len(cur) >= 3)
                if len(cur) + 1 > 5 or char_len(cur + [w]) > 26 or needs_break:
                    result.append(cur)
                    cur = []
            cur.append(w)
        if cur:
            result.append(cur)

    # Avoid lonely one-word tails by pulling the previous word down.
    i = 1
    while i < len(result):
        if len(result[i]) == 1 and len(result[i - 1]) >= 3 and char_len(result[i - 1][:-1]) >= 8:
            result[i].insert(0, result[i - 1].pop())
            if len(result[i]) <= 2 and char_len(result[i]) <= 14 and len(result[i - 1]) >= 2:
                result[i - 1].extend(result[i])
                result.pop(i)
                continue
        i += 1

    # Fold tiny fragments (like "Wait.") into a neighbour when they still fit.
    folded: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(result):
        cur = result[i]
        if len(cur) == 1:
            if i + 1 < len(result) and len(cur) + len(result[i + 1]) <= 6 and char_len(cur + result[i + 1]) <= 32:
                folded.append(cur + result[i + 1])
                i += 2
                continue
            if folded and len(folded[-1]) + 1 <= 6 and char_len(folded[-1] + cur) <= 32:
                folded[-1] = folded[-1] + cur
                i += 1
                continue
        folded.append(cur)
        i += 1
    return folded or [words]


def _norm_loose(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum() or ch in ("'", "\u2019"))


def align_display_words(text: str, words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put punctuation/capitalisation from the script back onto Edge TTS word timings.

    Edge word boundaries arrive without punctuation ("work" instead of "work."). This maps
    them back onto the tokens of the original line, merging timings when the service splits
    a single display word (for example a hyphenated word) into several boundaries.
    """
    display = re.findall(r"\S+", text or "")
    if not display or not words:
        return [dict(w) for w in words]
    chars: list[str] = []
    char_to_tok: list[int] = []
    for ti, tok in enumerate(display):
        for ch in tok:
            low = ch.lower()
            if low.isalnum() or low in ("'", "\u2019"):
                chars.append(low)
                char_to_tok.append(ti)
    stream = "".join(chars)
    groups: list[tuple[int | None, int | None, dict[str, Any]]] = []
    cursor = 0
    for w in words:
        core = _norm_loose(w["text"])
        if not core:
            continue
        q = stream.find(core, cursor)
        if q == -1:
            q = stream.find(core)
        if q == -1 or not char_to_tok:
            groups.append((None, None, dict(w)))
            continue
        cursor = q + len(core)
        ts = char_to_tok[q]
        te = char_to_tok[min(q + len(core) - 1, len(char_to_tok) - 1)]
        if groups and groups[-1][1] is not None and ts <= groups[-1][1]:
            gs, ge, gw = groups[-1]
            new_end = max(float(w["start"]) + float(w["duration"]), float(gw.get("end", 0.0)))
            groups[-1] = (gs, max(ge, te), {**gw, "end": round(new_end, 4)})
        else:
            groups.append((ts, te, dict(w)))
    out: list[dict[str, Any]] = []
    for ts, te, w in groups:
        txt = w["text"] if ts is None or te is None else " ".join(display[ts : te + 1])
        out.append({**w, "text": txt})
    return out


def build_line_cues(line: dict[str, Any], abs_words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    words = [dict(w) for w in abs_words]
    _mark_highlights(words, line.get("highlight", []))
    cues: list[dict[str, Any]] = []
    for sentence in _split_sentences(words):
        for chunk in _chunk_text(sentence):
            if not chunk:
                continue
            cues.append(
                {
                    "text": " ".join(w["text"] for w in chunk),
                    "start": float(chunk[0]["start"]),
                    "end": float(chunk[-1]["end"]),
                    "speaker": line["speaker"],
                    "highlight": any(w.get("highlight") for w in chunk),
                    "words": [{"text": w["text"], "start": round(w["start"], 3), "end": round(w["end"], 3), "highlight": bool(w.get("highlight"))} for w in chunk],
                }
            )
    # Display timing: small lead-in, tail, minimum readable time, no overlaps.
    for i, cue in enumerate(cues):
        cue["start"] = max(line["start"] - 0.06, cue["start"] - 0.06)
        cue["end"] = min(line["end"] + 0.12, cue["end"] + 0.16)
        if cue["end"] - cue["start"] < 0.55:
            cue["end"] = min(line["end"] + 0.18, cue["start"] + 0.55)
        if i + 1 < len(cues):
            cue["end"] = min(cue["end"], max(cue["start"] + 0.2, cues[i + 1]["start"] - 0.02))
        cue["start"] = round(cue["start"], 3)
        cue["end"] = round(max(cue["end"], cue["start"] + 0.2), 3)
    return cues


# ----------------------------------------------------------------- timeline
def build_timeline(story: dict[str, Any], meta: dict[str, dict[str, Any]], config: Config, audio_src: str = "audio/master.wav") -> dict[str, Any]:
    """Create the complete frame-accurate timeline consumed by the Remotion composition."""
    fps = int(config.get("video.fps", 30))
    width = int(config.get("video.width", 1080))
    height = int(config.get("video.height", 1920))
    min_seconds = float(config.get("video.min_seconds", 80.0))
    max_seconds = float(config.get("video.max_seconds", 90.0))

    scene_line_durations: list[list[float]] = []
    for si, scene in enumerate(story["scenes"]):
        durs = []
        for li, _line in enumerate(scene["lines"]):
            key = f"s{si + 1:02d}_l{li + 1}"
            if key not in meta:
                raise TimelineError(f"Missing TTS metadata for {key}")
            durs.append(float(meta[key]["duration"]))
        scene_line_durations.append(durs)

    min_scene = float(config.get("validation.min_scene_seconds", 2.0)) + 0.1
    params, placements, content_end, total, endcard_sec = _fit_layout(scene_line_durations, min_seconds, max_seconds, min_scene)

    # Round the total up to a whole frame count, then check limits again.
    duration_frames = int(math.ceil(total * fps))
    duration_seconds = duration_frames / fps
    if duration_seconds < min_seconds:
        duration_frames = int(math.ceil(min_seconds * fps))
        duration_seconds = duration_frames / fps
    if duration_seconds > max_seconds:
        duration_frames = int(math.floor(max_seconds * fps))
        duration_seconds = duration_frames / fps

    # Scene frame boundaries: contiguous and ending exactly where the end card begins.
    raw_scene_frames: list[int] = [0]
    for pl in placements:
        raw_scene_frames.append(int(round(pl["end"] * fps)))
    endcard_start_frame = max(raw_scene_frames[-1], duration_frames - int(round(max(1.5, endcard_sec) * fps)))
    # Give leftover rounding frames to the final scene holding shot before the end card.
    if endcard_start_frame < raw_scene_frames[-1]:
        endcard_start_frame = raw_scene_frames[-1]
    frame_bounds = raw_scene_frames[:-1] + [endcard_start_frame]
    # ensure strictly increasing frames
    for i in range(1, len(frame_bounds)):
        if frame_bounds[i] <= frame_bounds[i - 1]:
            frame_bounds[i] = frame_bounds[i - 1] + 1
    endcard_start_frame = min(endcard_start_frame, duration_frames - 1)
    frame_bounds[-1] = min(frame_bounds[-1], endcard_start_frame)

    scenes_out: list[dict[str, Any]] = []
    captions: list[dict[str, Any]] = []
    for si, (scene, pl) in enumerate(zip(story["scenes"], placements)):
        lines_out = []
        # Frame-rounded scene boundary: clamp line ends to it so a line can never outlive its scene.
        scene_start_t = round(frame_bounds[si] / fps, 4)
        scene_start_f = frame_bounds[si]
        scene_end_t = round(frame_bounds[si + 1] / fps, 4)
        scene_end_f = frame_bounds[si + 1]
        for li, line in enumerate(scene["lines"]):
            key = f"s{si + 1:02d}_l{li + 1}"
            m = meta[key]
            l_start = max(pl["lines"][li]["start"], scene_start_t)
            l_end = l_start + float(m["duration"])
            words_abs: list[dict[str, Any]] = []
            for w in m["words"]:
                ws = l_start + float(w["start"])
                we = min(l_end + 0.05, ws + float(w["duration"]))
                if we <= ws:
                    we = ws + 0.05
                words_abs.append({"text": w["text"], "start": ws, "end": we})
            display_words = align_display_words(line["text"], words_abs)
            line_out = {
                "key": key,
                "speaker": line["speaker"],
                "text": line["text"],
                "emotion": line["emotion"],
                "action": line["action"],
                "highlight": line.get("highlight", []),
                "start": round(l_start, 4),
                "end": round(min(l_end, scene_end_t), 4),
                "startFrame": min(max(int(round(l_start * fps)), scene_start_f), scene_end_f),
                "endFrame": min(int(round(l_end * fps)), scene_end_f),
                "words": [{"text": w["text"], "start": round(w["start"], 3), "end": round(w["end"], 3)} for w in display_words],
            }
            # Mouth opening per frame, measured from the exact WAV mixed into the master audio.
            wav_file = m.get("file") or m.get("wav") or ""
            envelope = mouth_envelope(wav_file, duration=float(m["duration"]), fps=fps) if wav_file else []
            if envelope:
                span = max(1, line_out["endFrame"] - line_out["startFrame"])
                line_out["mouth"] = envelope[:span]
            lines_out.append(line_out)
            for cue in build_line_cues(line_out, display_words):
                cue["sceneIndex"] = si
                captions.append(cue)

        scenes_out.append(
            {
                "id": scene["id"],
                "index": si,
                "title": scene["title"],
                "environment": scene["environment"],
                "description": scene.get("description", ""),
                "animation": scene.get("animation", ""),
                "mood": scene.get("mood", "deadpan"),
                "actors": list(scene["actors"]),
                "focus": scene["focus"],
                "cameraShots": list(scene["camera_shots"]),
                "props": list(scene.get("props", [])),
                "start": round(frame_bounds[si] / fps, 4),
                "end": round(frame_bounds[si + 1] / fps, 4),
                "startFrame": frame_bounds[si],
                "endFrame": frame_bounds[si + 1],
                "lines": lines_out,
            }
        )

    captions.sort(key=lambda c: (c["start"], c["end"]))
    # Resolve any overlap between consecutive cues.
    for i in range(len(captions) - 1):
        if captions[i]["end"] > captions[i + 1]["start"]:
            captions[i]["end"] = round(max(captions[i]["start"] + 0.2, captions[i + 1]["start"] - 0.02), 3)

    timeline: dict[str, Any] = {
        "timelineVersion": 1,
        "title": story["title"],
        "styleId": story.get("style_id", config.style_id),
        "fps": fps,
        "width": width,
        "height": height,
        "durationInFrames": duration_frames,
        "durationInSeconds": round(duration_seconds, 4),
        "contentEndFrame": endcard_start_frame,
        "endCard": {
            "startFrame": endcard_start_frame,
            "endFrame": duration_frames,
            "start": round(endcard_start_frame / fps, 3),
            "end": round(duration_frames / fps, 3),
            "title": story["title"],
            "tagline": "A brand new story every day",
            "disclaimer": "AI-assisted story, voices, animation & music - all made with code",
        },
        "audioSrc": audio_src,
        "renderScale": float(config.get("render.supersample", 1.0) or 1.0),
        "storySource": story.get("story_source", "gemini"),
        "wordCount": story.get("word_count"),
        "characters": story["characters"],
        "scenes": scenes_out,
        "captions": captions,
        "layout": {
            "lead": round(params.lead, 3),
            "lineGap": round(params.line_gap, 3),
            "sceneTail": round(params.scene_tail, 3),
            "hold": round(params.hold, 3),
            "endcard": round(params.endcard, 3),
            "tailHold": round(params.tail_hold, 3),
            "contentEnd": round(content_end, 3),
            "total": round(duration_seconds, 3),
        },
    }
    problems = validate_timeline(timeline, config)
    if problems:
        raise TimelineError("Timeline self-check failed: " + "; ".join(problems[:6]))
    return timeline


def check_fit(story: dict[str, Any], meta: dict[str, dict[str, Any]], config: Config) -> tuple[bool, float, str]:
    """Cheap pre-flight used by auto-pacing: can this speech fit in the runtime contract?

    Returns (ok, total_seconds, message). Nothing is written.
    """
    durs: list[list[float]] = []
    for si, scene in enumerate(story["scenes"]):
        row = []
        for li in range(len(scene["lines"])):
            key = f"s{si + 1:02d}_l{li + 1}"
            if key not in meta:
                return False, 0.0, f"missing TTS metadata for {key}"
            row.append(float(meta[key]["duration"]))
        durs.append(row)
    try:
        min_scene = float(config.get("validation.min_scene_seconds", 2.0)) + 0.1
        _, _, _, total, _ = _fit_layout(durs, float(config.get("video.min_seconds", 80.0)), float(config.get("video.max_seconds", 90.0)), min_scene)
    except TimelineError as exc:
        return False, 0.0, str(exc)
    return True, round(total, 3), "ok"


def validate_timeline(timeline: dict[str, Any], config: Config) -> list[str]:
    """Structural checks independent of the rendered file."""
    problems: list[str] = []
    fps = timeline.get("fps", 30)
    total = timeline.get("durationInFrames", 0)
    scenes = timeline.get("scenes", [])
    if not scenes:
        return ["timeline has no scenes"]
    if scenes[0]["startFrame"] != 0:
        problems.append("first scene does not start at frame 0")
    for i, sc in enumerate(scenes):
        if sc["endFrame"] <= sc["startFrame"]:
            problems.append(f"scene {sc['id']} has no frames")
        dur = (sc["endFrame"] - sc["startFrame"]) / fps
        if dur < float(config.get("validation.min_scene_seconds", 2.0)) - 0.01:
            problems.append(f"scene {sc['id']} is very short ({dur:.2f}s)")
        if dur > float(config.get("validation.max_scene_seconds", 13.0)) + 0.01:
            problems.append(f"scene {sc['id']} is too long ({dur:.2f}s)")
        if i > 0 and sc["startFrame"] != scenes[i - 1]["endFrame"]:
            problems.append(f"gap/overlap before scene {sc['id']}")
        defined = {c["id"] for c in timeline.get("characters", [])}
        for actor in sc.get("actors", []):
            if actor not in defined:
                problems.append(f"scene {sc['id']} uses undefined actor {actor}")
        if sc.get("focus") not in sc.get("actors", []):
            problems.append(f"scene {sc['id']} focus is not in actors")
        if not sc.get("lines"):
            problems.append(f"scene {sc['id']} has no dialogue")
        for ln in sc.get("lines", []):
            if ln["speaker"] not in defined:
                problems.append(f"scene {sc['id']} line uses undefined speaker {ln['speaker']}")
            if ln["end"] - ln["start"] < 0.2:
                problems.append(f"scene {sc['id']} has a micro line")
            mouth = ln.get("mouth")
            if mouth is not None:
                if not isinstance(mouth, list):
                    problems.append(f"line {ln.get('key')} mouth envelope is not a list")
                else:
                    max_len = max(1, int(ln.get("endFrame", 0)) - int(ln.get("startFrame", 0))) + 2
                    if len(mouth) > max_len:
                        problems.append(f"line {ln.get('key')} mouth envelope is too long")
                    if any((not isinstance(v, (int, float))) or v < 0 or v > 1 for v in mouth):
                        problems.append(f"line {ln.get('key')} mouth envelope has invalid values")

    end_frame = timeline.get("endCard", {}).get("endFrame", total)
    if scenes[-1]["endFrame"] > total:
        problems.append("last scene extends past video end")
    if end_frame != total:
        problems.append("end card does not end at video end")
    if timeline.get("endCard", {}).get("startFrame", 0) < scenes[-1]["endFrame"]:
        problems.append("end card overlaps last scene")
    caps = timeline.get("captions", [])
    if not caps:
        problems.append("no captions built")
    prev_end = -1.0
    for cap in caps:
        if cap["start"] < -0.01 or cap["end"] > timeline["durationInSeconds"] + 0.05:
            problems.append("caption outside video duration")
            break
        if cap["start"] < prev_end - 0.011:
            problems.append("captions overlap")
            break
        if cap["end"] - cap["start"] < 0.15:
            problems.append("caption too short to read")
            break
        prev_end = cap["end"]
    # Speech coverage: every line must have caption cues.
    for sc in scenes:
        for ln in sc["lines"]:
            if not any(c["speaker"] == ln["speaker"] and abs(c["start"] - ln["start"]) < 0.6 for c in caps):
                problems.append(f"line {ln.get('key')} has no caption")
    return problems
