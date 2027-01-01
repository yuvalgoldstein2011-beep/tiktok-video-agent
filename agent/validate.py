"""Pre-publish quality control: technical measurements + optional Gemini visual review.

Numbers override opinions: every claim in the QA report comes from ffprobe/ffmpeg output,
from the timeline itself, or (when a Gemini key exists) from a structured frame review.
A video that fails any hard check is never published.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import Config
from .logging_utils import Logger
from .media import MediaError, ffmpeg_bin, ffprobe_json, measure_loudness, run_command


def _parse_fraction(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        if "/" in value:
            a, b = value.split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(value)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _run_ffmpeg_stderr(args: list[str], timeout: float = 600.0) -> tuple[int, str]:
    proc = run_command([ffmpeg_bin(), "-hide_banner", "-nostats", "-nostdin", *args], timeout=timeout)
    return proc.returncode, proc.stderr or ""


def run_blackdetect(video_path: str | Path, min_duration: float = 0.15, timeout: float = 600.0) -> list[dict[str, float]]:
    _rc, err = _run_ffmpeg_stderr(["-i", str(video_path), "-an", "-vf", f"blackdetect=d={min_duration}:pix_th=0.10", "-f", "null", "-"], timeout=timeout)
    out = []
    for m in re.finditer(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)\s+black_duration:\s*([\d.]+)", err):
        out.append({"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))})
    return out


def run_freezedetect(video_path: str | Path, min_duration: float = 2.5, noise: str = "-60dB", timeout: float = 600.0) -> list[dict[str, float]]:
    _rc, err = _run_ffmpeg_stderr(["-i", str(video_path), "-an", "-vf", f"freezedetect=n={noise}:d={min_duration}", "-f", "null", "-"], timeout=timeout)
    starts = [float(x) for x in re.findall(r"freeze_start:\s*([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"freeze_end:\s*([\d.]+)", err)]
    durations = [float(x) for x in re.findall(r"freeze_duration:\s*([\d.]+)", err)]
    events: list[dict[str, float]] = []
    for i, s in enumerate(starts):
        end = ends[i] if i < len(ends) else None
        dur = durations[i] if i < len(durations) else None
        if dur is None:
            dur = (end - s) if end is not None else max(0.0, min_duration)
        events.append({"start": s, "end": end if end is not None else s + dur, "duration": dur})
    return events


def run_volumedetect(video_path: str | Path, timeout: float = 300.0) -> dict[str, float | None]:
    _rc, err = _run_ffmpeg_stderr(["-i", str(video_path), "-vn", "-af", "volumedetect", "-f", "null", "-"], timeout=timeout)

    def grab(key: str) -> float | None:
        m = re.search(rf"{key}:\s*(-?[\d.]+) dB", err)
        return float(m.group(1)) if m else None

    return {"mean_volume_db": grab("mean_volume"), "max_volume_db": grab("max_volume")}


def check_timeline_coverage(timeline: dict[str, Any], config: Config) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Timeline-only checks: pacing, caption coverage, shot variety, duration contract."""
    checks: list[dict[str, Any]] = []
    fps = float(timeline.get("fps", 30) or 30)
    total = float(timeline.get("durationInFrames", 0)) / fps
    scenes = timeline.get("scenes", [])
    caps = sorted(timeline.get("captions", []), key=lambda c: float(c["start"]))
    min_s = float(config.get("video.min_seconds", 80.0))
    max_s = float(config.get("video.max_seconds", 90.0))

    checks.append({"name": "timeline_duration", "passed": min_s - 0.05 <= total <= max_s + 0.05, "detail": f"{total:.2f}s (allowed {min_s:.0f}-{max_s:.0f}s)"})
    min_scenes = int(config.get("story.min_scenes", 12))
    checks.append({"name": "scene_count", "passed": len(scenes) >= min_scenes, "detail": f"{len(scenes)} scenes (min {min_scenes})"})

    bad_scenes = []
    cut_frames = []
    for i, sc in enumerate(scenes):
        if len(sc.get("cameraShots", [])) < 2:
            bad_scenes.append(f"{sc.get('id')}: <2 shots")
        if not sc.get("lines"):
            bad_scenes.append(f"{sc.get('id')}: no lines")
        if not sc.get("actors"):
            bad_scenes.append(f"{sc.get('id')}: no actors")
        if i > 0:
            cut_frames.append(int(sc.get("startFrame", 0)))
    checks.append({"name": "scene_structure", "passed": not bad_scenes, "detail": "; ".join(bad_scenes[:6]) or f"{len(scenes)} scenes, {len(cut_frames)} scene cuts"})

    # Caption coverage inside the story (end card has no captions).
    endcard_start = float(timeline.get("endCard", {}).get("start", total))
    cap_problems: list[str] = []
    if len(caps) < 15:
        cap_problems.append(f"only {len(caps)} caption cues")
    for c in caps:
        if float(c["start"]) < -0.01 or float(c["end"]) > total + 0.05:
            cap_problems.append(f"caption out of bounds at {c['start']:.2f}")
        if float(c["end"]) <= float(c["start"]):
            cap_problems.append(f"empty caption at {c['start']:.2f}")
    overlaps = 0
    max_gap = 0.0
    for a, b in zip(caps, caps[1:]):
        if float(a["end"]) - float(b["start"]) > 0.12:
            overlaps += 1
        max_gap = max(max_gap, float(b["start"]) - float(a["end"]))
    content_caps = [c for c in caps if float(c["start"]) < endcard_start]
    if content_caps:
        max_gap = max(max_gap, float(content_caps[0]["start"]), endcard_start - float(content_caps[-1]["end"]))
    if overlaps:
        cap_problems.append(f"{overlaps} overlapping caption pairs")
    if max_gap > 3.2:
        cap_problems.append(f"caption gap {max_gap:.2f}s")
    checks.append(
        {
            "name": "caption_coverage",
            "passed": not cap_problems,
            "detail": "; ".join(cap_problems) or f"{len(caps)} cues, max gap {max_gap:.2f}s, highlight cues {sum(1 for c in caps if c.get('highlight'))}",
        }
    )

    # Whisper-free narration coverage: every spoken line is fully inside its scene and on screen.
    timing_problems: list[str] = []
    for sc in scenes:
        for line in sc.get("lines", []):
            if float(line["start"]) < float(sc["start"]) - 0.02 or float(line["end"]) > float(sc["end"]) + 0.02:
                timing_problems.append(f"{line.get('key')} outside scene bounds")
    checks.append({"name": "voice_timing_bounds", "passed": not timing_problems, "detail": "; ".join(timing_problems[:5]) or "all spoken lines inside their scenes"})

    stats = {
        "scenes": len(scenes),
        "shots": sum(len(s.get("cameraShots", [])) for s in scenes),
        "captions": len(caps),
        "caption_highlight_cues": sum(1 for c in caps if c.get("highlight")),
        "max_caption_gap_s": round(max_gap, 3),
        "endcard_start_s": round(endcard_start, 3),
    }
    return checks, stats


def extract_frames(video_path: str | Path, times: list[float], out_dir: Path, width: int = 540, quality: int = 4) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: list[Path] = []
    for i, t in enumerate(times):
        out = out_dir / f"review_{i:02d}_{int(round(t)):03d}s.jpg"
        proc = run_command(
            [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", str(quality), "-vf", f"scale={width}:-2", str(out)],
            timeout=120,
        )
        if proc.returncode == 0 and out.exists() and out.stat().st_size > 500:
            frames.append(out)
    return frames


def make_contact_sheet(video_path: str | Path, out_png: Path, every_seconds: float = 6.0, cols: int = 4, rows: int = 4, tile_w: int = 270, tile_h: int = 480, timeout: float = 300.0) -> Path | None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    vf = f"fps=1/{every_seconds},scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=0x1a1035,tile={cols}x{rows}"
    proc = run_command([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path), "-vf", vf, "-frames:v", "1", str(out_png)], timeout=timeout)
    return out_png if proc.returncode == 0 and out_png.exists() and out_png.stat().st_size > 1000 else None


VISUAL_RUBRIC = """You are a strict animation quality inspector for a vertical 9:16 chibi-3D comedy short.
You receive frames sampled evenly from the finished video (in chronological order) plus the story metadata.
Judge ONLY what you can see:
- characters look like appealing chibi 3D toys: big glossy eyes, detailed sculpted hair, distinct outfits, no missing/black eye sockets, no faces buried inside hair
- nobody floats above the floor, sinks into props, or is clipped by the camera so that the shot fails to show what it should
- characters are well framed and clearly lit (not pitch black, not blown out), the set is detailed and readable
- karaoke captions are legible, fully inside the frame, never cut off or overlapping the subject's eyes
- frames are visually varied (different shots, environments, camera angles), no broken/blank/placeholder frames
Return ONLY JSON: {"pass": true|false, "score": 0-100, "summary": "one sentence", "issues": ["concrete visible problem", ...], "frames": [{"index": 0, "ok": true|false, "note": "short"}]}
Set pass=false if the score would be below 60."""


def gemini_visual_review(
    video_path: str | Path,
    timeline: dict[str, Any],
    config: Config,
    gemini: Any,
    logger: Logger,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    total = float(timeline.get("durationInFrames", 0)) / float(timeline.get("fps", 30))
    endcard = float(timeline.get("endCard", {}).get("start", total))
    usable = max(2.0, endcard - 1.0)
    times = [round(usable * (i + 0.5) / 8.0, 2) for i in range(8)] + [round(min(total - 0.8, endcard + 1.2), 2)]
    frames_dir = (work_dir or config.work_dir) / "qa" / "review_frames"
    if frames_dir.exists():
        for old in frames_dir.glob("review_*.jpg"):
            old.unlink()
    frames = extract_frames(video_path, times, frames_dir)
    if len(frames) < 4:
        return {"status": "error", "verdict": None, "error": f"only {len(frames)} frames extracted"}
    story_info = {
        "title": timeline.get("title"),
        "characters": [{"id": c.get("id"), "name": c.get("name"), "outfit": c.get("appearance", {}).get("outfit"), "hairStyle": c.get("appearance", {}).get("hairStyle")} for c in timeline.get("characters", [])],
        "scenes": [{"environment": s.get("environment"), "actors": s.get("actors"), "shots": s.get("cameraShots")} for s in timeline.get("scenes", [])],
        "frame_times_seconds": times[: len(frames)],
    }
    rubric = VISUAL_RUBRIC + "\nStory metadata: " + json.dumps(story_info, ensure_ascii=False)
    try:
        data = gemini.review_frames(frames, rubric)
    except Exception as exc:
        logger.warning("gemini_visual_review_error", error=f"{type(exc).__name__}: {exc}")
        return {"status": "error", "verdict": None, "error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(data, dict):
        return {"status": "error", "verdict": None, "error": "Gemini returned a non-object verdict"}
    try:
        score = float(data.get("score", 0))
    except (TypeError, ValueError):
        score = 0.0
    verdict_pass = bool(data.get("pass")) and score >= 60.0
    result = {
        "status": "passed" if verdict_pass else "failed",
        "verdict": {
            "pass": bool(data.get("pass")),
            "score": score,
            "summary": str(data.get("summary", ""))[:400],
            "issues": [str(x)[:300] for x in (data.get("issues") or [])][:8],
            "frames": data.get("frames") if isinstance(data.get("frames"), list) else [],
        },
        "frame_times": times[: len(frames)],
        "frames": [str(p) for p in frames],
    }
    logger.info("gemini_visual_review", status=result["status"], score=score, issues=len(result["verdict"]["issues"]))
    return result


def validate_video(
    video_path: str | Path,
    timeline: dict[str, Any],
    config: Config,
    logger: Logger,
    work_dir: Path | None = None,
    gemini: Any = None,
    run_ai_review: bool | None = None,
    timeout: float = 900.0,
) -> dict[str, Any]:
    """Full pre-publish QC. Returns a JSON-serialisable report with passed=True/False."""
    video_path = Path(video_path)
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str, severity: str = "error") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": str(detail)[:600], "severity": severity})

    metrics: dict[str, Any] = {}
    if not video_path.exists():
        add("file_exists", False, f"{video_path} does not exist")
        return {
            "passed": False,
            "file": str(video_path),
            "file_size_bytes": 0,
            "errors": [{"name": "file_exists", "detail": f"{video_path} does not exist"}],
            "warning_list": [],
            "checks": checks,
            "metrics": metrics,
            "ai_review": {"status": "skipped"},
        }

    cfg = config.video
    width, height, fps = int(cfg["width"]), int(cfg["height"]), float(cfg["fps"])
    min_s, max_s = float(cfg["min_seconds"]), float(cfg["max_seconds"])
    probe: dict[str, Any] = {}
    try:
        probe = ffprobe_json(video_path)
    except MediaError as exc:
        add("ffprobe", False, str(exc))

    streams = probe.get("streams", []) if probe else []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = probe.get("format", {}) if probe else {}
    duration = float(fmt.get("duration", 0.0) or 0.0)
    v_dur = float(v.get("duration", 0.0) or 0.0) if v else 0.0
    a_dur = float(a.get("duration", 0.0) or 0.0) if a else 0.0

    # --- container / streams ---
    metrics["duration"] = round(duration, 3)
    add("video_stream", v is not None, "present" if v else "no video stream")
    add("audio_stream", a is not None, "present" if a else "no audio stream")
    if v:
        add("video_codec_h264", v.get("codec_name") == cfg.get("video_codec", "h264"), f"{v.get('codec_name')} {v.get('profile', '')} {v.get('pix_fmt', '')}")
        add("pixel_format_yuv420p", v.get("pix_fmt") == "yuv420p", str(v.get("pix_fmt")))
        add("resolution", int(v.get("width", 0)) == width and int(v.get("height", 0)) == height, f"{v.get('width')}x{v.get('height')} (expected {width}x{height})")
        avg_fps = _parse_fraction(v.get("avg_frame_rate"))
        r_fps = _parse_fraction(v.get("r_frame_rate"))
        add("frame_rate", abs(avg_fps - fps) <= 0.05 or abs(r_fps - fps) <= 0.05, f"avg {avg_fps:.3f} / r {r_fps:.3f} (expected {fps})")
        nb = int(v.get("nb_frames", 0) or 0)
        expected_frames = float(timeline.get("durationInFrames", 0) or 0)
        add("frame_count", nb == 0 or abs(nb - expected_frames) <= 2, f"{nb} encoded vs {int(expected_frames)} planned")
    if a:
        add("audio_codec_aac", a.get("codec_name") == cfg.get("audio_codec", "aac"), f"{a.get('codec_name')} {a.get('sample_rate')}Hz {a.get('channels')}ch")
        add("audio_sample_rate", int(a.get("sample_rate", 0) or 0) == 48000, f"{a.get('sample_rate')} Hz")
    add("duration_contract", min_s - 0.05 <= duration <= max_s + 0.05, f"{duration:.3f}s (allowed {min_s:.0f}-{max_s:.0f}s)")
    if v and a:
        tol = float(config.get("validation.av_duration_tolerance", 0.25))
        add("av_duration_match", abs(v_dur - a_dur) <= tol, f"video {v_dur:.3f}s vs audio {a_dur:.3f}s (tol {tol}s)")
    if timeline:
        planned = float(timeline.get("durationInSeconds", 0) or 0)
        add("duration_matches_timeline", abs(duration - planned) <= 0.25, f"file {duration:.3f}s vs timeline {planned:.3f}s")
        tl_checks, tl_stats = check_timeline_coverage(timeline, config)
        checks.extend(tl_checks)
        metrics["timeline"] = tl_stats

    # --- full decode ---
    try:
        rc, err = _run_ffmpeg_stderr(["-v", "error", "-i", str(video_path), "-f", "null", "-"], timeout=timeout)
        err_lines = [ln for ln in err.strip().splitlines() if ln.strip()]
        add("full_decode", rc == 0 and not err_lines, f"exit {rc}, {len(err_lines)} decode messages" + (f": {err_lines[0][:200]}" if err_lines else ""))
    except MediaError as exc:
        add("full_decode", False, str(exc))

    # --- black frames ---
    try:
        black = run_blackdetect(video_path, float(config.get("validation.black_min_duration", 0.15)), timeout=timeout)
        tail_ignore = 0.8
        bad_black = [b for b in black if b["end"] < max(0.0, duration - tail_ignore) and b["duration"] >= float(config.get("validation.black_min_duration", 0.15))]
        add("no_unintended_black_frames", not bad_black, f"{len(black)} black segments detected" + (f"; first bad {bad_black[0]}" if bad_black else ""))
        metrics["black_segments"] = black[:20]
    except MediaError as exc:
        add("no_unintended_black_frames", False, str(exc))

    # --- frozen video ---
    try:
        freeze_d = float(config.get("validation.freeze_min_duration", 2.5))
        freezes = run_freezedetect(video_path, freeze_d, timeout=timeout)
        add("no_frozen_frames", not freezes, f"{len(freezes)} freeze(s) >= {freeze_d:.1f}s" + (f"; first at {freezes[0]['start']:.2f}s for {freezes[0]['duration']:.2f}s" if freezes else ""))
        metrics["freeze_events"] = freezes[:20]
    except MediaError as exc:
        add("no_frozen_frames", False, str(exc))

    # --- loudness / levels ---
    try:
        loud = measure_loudness(video_path, timeout=timeout)
        lo = float(config.get("validation.min_lufs", -17.0))
        hi = float(config.get("validation.max_lufs", -11.0))
        tp_max = float(config.get("validation.max_true_peak_db", -0.5))
        lufs = float(loud["lufs"]) if loud.get("lufs") is not None else -99.0
        tp = float(loud["true_peak_db"]) if loud.get("true_peak_db") is not None else 0.0
        add("loudness_lufs", lo <= lufs <= hi, f"{lufs:.2f} LUFS (allowed {lo} to {hi})")
        add("true_peak", tp <= tp_max, f"{tp:.2f} dBTP (max {tp_max})")
        metrics["loudness"] = loud
    except MediaError as exc:
        add("loudness_lufs", False, str(exc))
    try:
        vol = run_volumedetect(video_path, timeout=timeout)
        mean_v = vol.get("mean_volume_db")
        add("audio_not_silent", mean_v is not None and mean_v > -45.0, f"mean {mean_v} dB, max {vol.get('max_volume_db')} dB")
        metrics["volume"] = vol
    except MediaError as exc:
        add("audio_not_silent", False, str(exc))

    # --- optional AI visual review ---
    ai_review: dict[str, Any] = {"status": "skipped", "reason": "disabled"}
    want_ai = bool(config.get("gemini.visual_review", True)) if run_ai_review is None else run_ai_review
    if want_ai and gemini is not None and getattr(gemini, "available", False):
        ai_review = gemini_visual_review(video_path, timeline, config, gemini, logger, work_dir=work_dir)
        add("ai_visual_review", ai_review.get("status") != "failed", f"status={ai_review.get('status')}" + (f", score={ai_review.get('verdict', {}).get('score')}" if ai_review.get("verdict") else f", {ai_review.get('error', '')}"), severity="error")
    elif want_ai:
        ai_review = {"status": "skipped", "reason": "GEMINI_API_KEY not configured"}

    warnings = [c for c in checks if not c["passed"] and c["severity"] == "warning"]
    errors = [c for c in checks if not c["passed"] and c["severity"] == "error"]
    report = {
        "passed": not errors,
        "file": str(video_path),
        "file_size_bytes": video_path.stat().st_size,
        "checked_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "errors": [{"name": c["name"], "detail": c["detail"]} for c in errors],
        "warning_list": [{"name": c["name"], "detail": c["detail"]} for c in warnings],
        "checks": checks,
        "metrics": metrics,
        "ai_review": ai_review,
    }
    logger.info("qc_complete", passed=report["passed"], errors=len(errors), checks=len(checks), ai=ai_review.get("status"))
    return report


def save_qa(report: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return path
