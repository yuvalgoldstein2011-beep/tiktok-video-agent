"""End-to-end production pipeline: story -> voices -> music -> render -> QC -> history -> Buffer.

Every stage writes a checkpoint into work/<slot_id>/ so an interrupted run can resume,
and nothing is published unless the finished MP4 passes every QC gate.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .audio_mix import AudioMixError, mix_audio
from .buffer_client import BufferAuthError, BufferClient, BufferConfigError, BufferError
from .config import Config
from .gemini_client import GeminiClient
from .history import HistoryStore, utc_now_iso
from .lock import FileLock
from .logging_utils import Logger, StageTimer
from .media import MediaError, ffmpeg_bin, node_bin, run_command
from .originality import concept_text, concept_terms, semantic_fingerprint
from .scheduler import evaluate_slots, make_slot_id, parse_slot_id, publish_due_time, utc_now
from .story_generator import StoryGenerationError, generate_story
from .story_schema import count_words, script_text
from .subtitles import write_subtitles
from .timeline import TimelineError, build_timeline, check_fit
from .tts import TTSError, synthesize_story
from .validate import make_contact_sheet, save_qa, validate_video

UTC = timezone.utc
MAX_RATE_BUMPS = 4  # +6% per bump on top of each voice's base rate


class PipelineError(RuntimeError):
    pass


class PublishBlockedError(PipelineError):
    """The video is made and passed QC but could not be scheduled with Buffer."""


@dataclass
class PipelineOptions:
    publish: bool = False
    allow_offline: bool = False
    now: datetime | None = None
    resume: bool = True
    allow_ai_review: bool = True
    offline_candidates: list[dict[str, Any]] | None = None
    concurrency: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- helpers
def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return path


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def rel_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def caption_for_publish(story: dict[str, Any], max_chars: int = 2200) -> str:
    caption = str(story.get("caption", "")).strip()
    tags = " ".join(t if t.startswith("#") else "#" + t for t in story.get("hashtags", []))
    text = (caption + "\n\n" + tags).strip()
    if len(text) > max_chars:
        # Keep the full caption, trim hashtags that do not fit.
        room = max_chars - len(caption) - 2
        kept: list[str] = []
        used = 0
        for tag in tags.split():
            if used + len(tag) + 1 > room:
                break
            kept.append(tag)
            used += len(tag) + 1
        text = (caption + "\n\n" + " ".join(kept)).strip()[:max_chars]
    return text


def _scene_summaries(story: dict[str, Any], timeline: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = {s["id"]: s for s in timeline.get("scenes", [])}
    out: list[dict[str, Any]] = []
    for sc in story.get("scenes", []):
        t = by_id.get(sc["id"], {})
        out.append(
            {
                "id": sc["id"],
                "title": sc["title"],
                "environment": sc["environment"],
                "description": sc.get("description", ""),
                "actors": list(sc.get("actors", [])),
                "focus": sc.get("focus"),
                "camera_shots": list(sc.get("camera_shots", [])),
                "props": list(sc.get("props", [])),
                "animation": sc.get("animation", ""),
                "mood": sc.get("mood", ""),
                "start": t.get("start"),
                "end": t.get("end"),
                "lines": [
                    {"speaker": l.get("speaker"), "text": l.get("text"), "emotion": l.get("emotion"), "action": l.get("action"), "highlight": list(l.get("highlight", []))}
                    for l in sc.get("lines", [])
                ],
            }
        )
    return out


def _gemini_for_review(config: Config, logger: Logger) -> GeminiClient | None:
    if not config.gemini_api_key:
        return None
    g = config.settings.get("gemini", {})
    return GeminiClient(
        config.gemini_api_key,
        model=config.gemini_model,
        fallback_models=g.get("fallback_models", []),
        embedding_model=g.get("embedding_model", "gemini-embedding-001"),
        temperature=float(g.get("temperature", 1.0)),
        max_output_tokens=int(g.get("max_output_tokens", 16384)),
        max_retries=int(g.get("max_retries", 3)),
        logger=logger,
    )


# ------------------------------------------------------------------------------ render
def finalize_video(
    config: Config,
    src_mp4: Path,
    out_mp4: Path,
    logger: Logger,
    supersample: float = 1.0,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Deliver the final 1080x1920 master: Lanczos downscale (from the supersampled render)
    + H.264 slow-preset CRF 14, BT.709, 256 kbps AAC, faststart."""
    width = int(config.get("video.width", 1080))
    height = int(config.get("video.height", 1920))
    crf = config.get("render.final_crf", 14)
    preset = str(config.get("render.final_preset", "slow"))
    audio_bitrate = str(config.get("render.audio_bitrate", "256K"))
    timeout_s = float(timeout or config.get("render.finalize_timeout_seconds", 900))
    tmp = out_mp4.with_name(out_mp4.stem + ".finalizing.mp4")
    if tmp.exists():
        tmp.unlink()
    cmd = [
        ffmpeg_bin(),
        "-hide_banner",
        "-nostats",
        "-y",
        "-i",
        str(src_mp4),
        "-vf",
        f"scale={width}:{height}:flags=lanczos",
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        audio_bitrate,
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    started = time.monotonic()
    try:
        proc = run_command(cmd, timeout=timeout_s)
    except MediaError as exc:
        raise PipelineError(f"finalize_failed: {exc}") from exc
    elapsed = round(time.monotonic() - started, 1)
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 100_000:
        tail = (proc.stderr or proc.stdout or "")[-1200:]
        if tmp.exists():
            tmp.unlink()
        raise PipelineError(f"finalize_failed: ffmpeg exited {proc.returncode}: {tail}")
    tmp.replace(out_mp4)
    info = {
        "seconds": elapsed,
        "bytes": out_mp4.stat().st_size,
        "width": width,
        "height": height,
        "crf": int(crf) if str(crf).isdigit() else crf,
        "preset": preset,
        "audio_bitrate": audio_bitrate,
        "downscaled_from_supersample": supersample if supersample and supersample != 1 else None,
    }
    logger.info("finalize_done", out=str(out_mp4), seconds=elapsed, mb=round(info["bytes"] / 1e6, 2), crf=crf, preset=preset)
    return info


def render_video(
    config: Config,
    work_dir: Path,
    render_props: Path,
    out_mp4: Path,
    logger: Logger,
    concurrency: int | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Render ChibiVideo at supersampled resolution with Remotion, then encode the final master."""
    cli = config.root / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    if not cli.exists():
        raise PipelineError(f"Remotion CLI not found at {cli}. Run `npm ci` first.")
    conc = int(concurrency or config.get("render.concurrency", 4))
    timeout_s = float(timeout or config.get("render.timeout_seconds", 7200))
    supersample = float(config.get("render.supersample", 1.0) or 1.0)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    intermediate = work_dir / "remotion_render.mp4"
    for p in (out_mp4, intermediate):
        if p.exists():
            p.unlink()
    cmd = [
        node_bin(),
        str(cli),
        "render",
        "src/index.ts",
        "ChibiVideo",
        str(intermediate),
        f"--props={render_props}",
        f"--concurrency={conc}",
        f"--gl={config.get('render.gl', 'swangle')}",
        f"--codec={config.video.get('video_codec', 'h264')}",
        f"--audio-codec={config.video.get('audio_codec', 'aac')}",
        f"--crf={config.get('render.intermediate_crf', 8)}",
        f"--x264-preset={config.get('render.intermediate_preset', 'fast')}",
        f"--audio-bitrate={config.get('render.intermediate_audio_bitrate', '320K')}",
        "--pixel-format=yuv420p",
        "--color-space=bt709",
        "--jpeg-quality=100",
        "--timeout=120000",
        "--overwrite",
    ]
    if supersample and supersample != 1:
        cmd.append(f"--scale={supersample:g}")
    logger.info("render_start", out=str(intermediate), concurrency=conc, supersample=supersample)
    started = time.monotonic()
    try:
        proc = run_command(cmd, timeout=timeout_s, cwd=config.root)
    except MediaError as exc:
        raise PipelineError(f"render_failed: {exc}") from exc
    render_secs = round(time.monotonic() - started, 1)
    if proc.returncode != 0 or not intermediate.exists() or intermediate.stat().st_size < 100_000:
        tail = (proc.stderr or proc.stdout or "")[-1500:]
        raise PipelineError(f"render_failed: Remotion exited {proc.returncode}: {tail}")
    logger.info(
        "render_done",
        out=str(intermediate),
        seconds=render_secs,
        mb=round(intermediate.stat().st_size / 1e6, 2),
        supersample=supersample,
    )
    finfo = finalize_video(config, intermediate, out_mp4, logger, supersample=supersample)
    try:
        intermediate.unlink()
    except OSError:
        pass
    elapsed = round(time.monotonic() - started, 1)
    return {
        "seconds": elapsed,
        "render_seconds": render_secs,
        "finalize": finfo,
        "bytes": out_mp4.stat().st_size,
        "concurrency": conc,
        "supersample": supersample,
    }


# -------------------------------------------------------------------------- publishing
def schedule_with_buffer(
    config: Config,
    video_path: Path,
    story: dict[str, Any],
    due_at: datetime,
    logger: Logger,
    client: BufferClient | None = None,
) -> dict[str, Any]:
    if not config.buffer_api_key:
        raise BufferConfigError("BUFFER_API_KEY is not configured; cannot schedule with Buffer")
    if client is None:
        client = BufferClient(
            config.buffer_api_key,
            api_url=config.get("buffer.api_url", "https://api.buffer.com"),
            uploads_url=config.get("buffer.uploads_url", "https://uploads.buffer.com"),
            max_retries=int(config.get("buffer.max_retries", 3)),
            logger=logger,
        )
    text = caption_for_publish(story, int(config.get("buffer.max_caption_chars", 2200)))
    return client.schedule_video(
        video_path=video_path,
        text=text,
        due_at=due_at,
        organization_id=config.buffer_organization_id,
        channel_id=config.buffer_channel_id,
        thumbnail_offset_ms=int(config.get("buffer.thumbnail_offset_ms", 2500)),
    )


def reconcile_published(config: Config, history: HistoryStore, logger: Logger) -> list[str]:
    """Best-effort: mark scheduled posts that Buffer has sent as published."""
    if not config.buffer_api_key:
        return []
    pending = [v for v in history.videos if v.get("status") == "scheduled" and v.get("buffer_post_id") and v.get("buffer_due_at_utc")]
    now = utc_now()
    ready = []
    for v in pending:
        try:
            due = datetime.fromisoformat(str(v["buffer_due_at_utc"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now - due > timedelta(minutes=15):
            ready.append(v)
    if not ready:
        return []
    client = BufferClient(
        config.buffer_api_key,
        api_url=config.get("buffer.api_url", "https://api.buffer.com"),
        uploads_url=config.get("buffer.uploads_url", "https://uploads.buffer.com"),
        max_retries=1,
        logger=logger,
    )
    updated: list[str] = []
    try:
        orgs = [config.buffer_organization_id] if config.buffer_organization_id else [o["id"] for o in client.get_organizations()]
    except BufferError as exc:
        logger.warning("reconcile_unavailable", error=str(exc)[:200])
        return []
    for v in ready:
        try:
            org_id = config.buffer_organization_id
            if not org_id:
                for cand in orgs:
                    if client.verify_post(v["buffer_post_id"], cand, v.get("buffer_channel_id")):
                        org_id = cand
                        break
            if not org_id:
                continue
            node = None
            for cand in ([org_id] if org_id else orgs):
                node = client.verify_post(v["buffer_post_id"], cand, v.get("buffer_channel_id"))
                if node:
                    break
            if not node:
                continue
            status = str(node.get("status", "")).lower()
            if status in ("sent", "published", "shared"):
                published_at = node.get("sentAt") or utc_now_iso()
                history.update_video(v["video_id"], status="published", published_at=published_at, buffer_status=status)
                slot = history.get_slot(v.get("slot_id", "")) or {}
                slot_fields = {k: val for k, val in slot.items() if k not in ("slot_id", "updated_at")}
                history.set_slot(v["slot_id"], **{**slot_fields, "status": "published", "published_at": published_at})
                updated.append(v["video_id"])
                logger.info("published_confirmed", video_id=v["video_id"], post_id=v["buffer_post_id"], published_at=published_at)
            elif "error" in status or "fail" in status:
                logger.warning("buffer_post_failed", video_id=v["video_id"], post_id=v["buffer_post_id"], status=status)
        except BufferError as exc:
            logger.warning("reconcile_post_failed", video_id=v["video_id"], error=str(exc)[:200])
    return updated


# -------------------------------------------------------------------------- one slot
def _publish_existing_prepared(
    config: Config,
    history: HistoryStore,
    logger: Logger,
    slot: dict[str, Any],
    opts: PipelineOptions,
) -> dict[str, Any]:
    """A video from an earlier dry run exists: schedule that exact file without re-rendering."""
    slot_id = slot["slot_id"]
    rec = history.active_video_for_slot(slot_id)
    if rec is None:
        raise PipelineError(f"Slot {slot_id} is marked prepared but has no active video in history")
    video_file = config.root / rec["video_path"]
    if not video_file.exists():
        raise PipelineError(f"Prepared video {video_file} is missing; cannot publish it")
    if sha256_file(video_file) != rec.get("file_hash"):
        raise PipelineError(f"Prepared video {video_file} no longer matches its recorded hash; refusing to publish")
    due_at = datetime.fromisoformat(slot["due_at_utc"])
    logger.info("publish_prepared_start", slot_id=slot_id, video_id=rec["video_id"], due_at=due_at.isoformat())
    prev_attempts = int((history.get_slot(slot_id) or {}).get("attempts", 0))
    try:
        result = schedule_with_buffer(config, video_file, rec["script"], due_at, logger)
    except BufferError as exc:
        history.set_slot(slot_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:600], attempts=prev_attempts + 1, video_id=rec["video_id"], error_stage="publish")
        raise PublishBlockedError(f"Buffer scheduling failed for {slot_id}: {type(exc).__name__}: {exc}") from exc
    history.update_video(
        rec["video_id"],
        status="scheduled",
        buffer_post_id=result["post_id"],
        buffer_asset_id=result["asset_id"],
        buffer_channel_id=result["channel_id"],
        buffer_due_at_utc=result["due_at_utc"],
        buffer_post=result["post"],
        buffer_verified=result["verified_in_posts"],
        publish_error=None,
    )
    history.set_slot(
        slot_id,
        status="scheduled",
        video_id=rec["video_id"],
        buffer_post_id=result["post_id"],
        publish_due_at_utc=result["due_at_utc"],
        attempts=prev_attempts + 1,
        error=None,
        stage="scheduled",
    )
    return {"slot_id": slot_id, "status": "scheduled", "video_id": rec["video_id"], "buffer_post_id": result["post_id"], "due_at_utc": result["due_at_utc"], "mode": "publish_prepared"}


def run_slot(
    config: Config,
    history: HistoryStore,
    logger: Logger,
    slot: dict[str, Any],
    opts: PipelineOptions,
) -> dict[str, Any]:
    """Produce (or publish a prepared) video for one slot. Caller must hold the run lock."""
    slot_id = slot["slot_id"]
    now = opts.now or utc_now()
    slot_local_iso = slot.get("slot_local") or parse_slot_id(slot_id, config.timezone_name).isoformat()
    slot_utc_iso = slot.get("slot_utc") or parse_slot_id(slot_id, config.timezone_name).astimezone(UTC).isoformat()
    due_at_iso = slot.get("due_at_utc") or publish_due_time(parse_slot_id(slot_id, config.timezone_name), now, config.settings).isoformat()
    prior = history.get_slot(slot_id) or {}
    attempts = int(prior.get("attempts", 0))
    active = history.active_video_for_slot(slot_id)

    if active is not None and active.get("status") in ("scheduled", "published"):
        return {"slot_id": slot_id, "status": "skipped", "reason": f"already {active['status']}", "video_id": active["video_id"], "buffer_post_id": active.get("buffer_post_id")}

    # -------- publish an already-prepared dry-run video ------------------------
    if active is not None and active.get("status") == "prepared" and not opts.publish:
        return {"slot_id": slot_id, "status": "skipped", "reason": "already prepared (dry run)", "video_id": active["video_id"]}
    if active is not None and active.get("status") == "prepared" and opts.publish:
        history.set_slot(slot_id, status="preparing", stage="publish", attempts=attempts)  # type: ignore[arg-type]
        return _publish_existing_prepared(config, history, logger, {**slot, "due_at_utc": due_at_iso}, opts)

    # -------- fresh production ------------------------------------------------
    workdir = config.work_dir / slot_id
    workdir.mkdir(parents=True, exist_ok=True)
    log_path = workdir / "run.log"
    logger.log_path = log_path
    timers: dict[str, float] = {}
    attempts += 1
    history.set_slot(
        slot_id,
        status="preparing",
        slot_local=slot_local_iso,
        slot_utc=slot_utc_iso,
        scheduled_for_local=slot_local_iso,
        scheduled_for_utc=slot_utc_iso,
        planned_due_at_utc=due_at_iso,
        attempts=attempts,
        started_at=now.isoformat(),
        error=None,
        stage="story",
    )
    logger.info("slot_start", slot_id=slot_id, attempt=attempts, publish=opts.publish, slot_local=slot_local_iso, due_at=due_at_iso)

    story: dict[str, Any] | None = None
    video_id: str | None = None
    stage = "story"
    try:
        # ---------------- 1. story + originality --------------------------------
        story_path = workdir / "story.json"
        if opts.resume and story_path.exists():
            story = _read_json(story_path)
            logger.info("story_reused_from_checkpoint", title=story.get("title"))
        else:
            with StageTimer(timers, "story"):
                try:
                    story, _orig = generate_story(
                        config,
                        history.videos,
                        logger,
                        allow_offline=opts.allow_offline,
                        offline_candidates=opts.offline_candidates,
                    )
                except StoryGenerationError as exc:
                    history.add_rejected({"slot_id": slot_id, "stage": "story", "reason": str(exc)[:800]})
                    raise PipelineError(f"story_generation_failed: {exc}") from exc
            _write_json(story_path, story)
            (workdir / "script.txt").write_text(script_text(story) + "\n", encoding="utf-8", newline="\n")
            (workdir / "caption.txt").write_text(caption_for_publish(story) + "\n", encoding="utf-8", newline="\n")
        _write_json(workdir / "originality.json", {
            "originality": story.get("originality"),
            "semantic_fingerprint": story.get("semantic_fingerprint"),
            "concept_terms": story.get("concept_terms"),
            "script_fingerprint": story.get("script_fingerprint"),
            "embedding_present": bool(story.get("embedding")),
        })

        # ---------------- 2. voices + auto pacing -------------------------------
        stage = "tts"
        history.set_slot(slot_id, status="preparing", stage=stage, attempts=attempts, video_id=None)
        with StageTimer(timers, "tts"):
            meta: dict[str, dict[str, Any]] = {}
            fit_total = 0.0
            fit_ok = False
            fit_msg = ""
            bump_used = 0
            for bump in range(0, MAX_RATE_BUMPS + 1):
                meta = synthesize_story(story, workdir, config, logger, rate_bump=bump)
                fit_ok, fit_total, fit_msg = check_fit(story, meta, config)
                bump_used = bump
                if fit_ok:
                    break
                logger.warning("timeline_does_not_fit_bumping_rate", bump=bump, total=fit_total, message=fit_msg)
            if not fit_ok:
                raise PipelineError(f"voiceover_does_not_fit_timeline: {fit_msg} (tried {MAX_RATE_BUMPS + 1} pacing steps, last total {fit_total:.2f}s)")
        logger.info("voiceover_ready", lines=len(meta), rate_bump=bump_used, planned_total=fit_total)

        # ---------------- 3. timeline --------------------------------------------
        stage = "timeline"
        with StageTimer(timers, "timeline"):
            try:
                timeline = build_timeline(story, meta, config, audio_src="audio/master.wav")
            except TimelineError as exc:
                raise PipelineError(f"timeline_failed: {exc}") from exc
        _write_json(workdir / "timeline.json", timeline)
        total = float(timeline["durationInSeconds"])
        logger.info("timeline_ready", seconds=total, frames=timeline["durationInFrames"], scenes=len(timeline["scenes"]), captions=len(timeline["captions"]))

        # ---------------- 4. original music --------------------------------------
        stage = "music"
        music_wav = workdir / "audio" / "music.wav"
        music_seed = int(str(story.get("script_fingerprint", "0"))[:8], 16) % 2_000_000_000
        with StageTimer(timers, "music"):
            need_music = True
            if opts.resume and music_wav.exists():
                probe = run_command([ffmpeg_bin(), "-hide_banner", "-i", str(music_wav)], timeout=60)
                if probe.returncode == 0:
                    need_music = False
            if need_music:
                script = config.root / "scripts" / "synth_music.mjs"
                proc = run_command(
                    [node_bin(), str(script), "--timeline", str(workdir / "timeline.json"), "--out", str(music_wav), "--seed", str(music_seed)],
                    timeout=300,
                    cwd=config.root,
                )
                if proc.returncode != 0 or not music_wav.exists():
                    raise PipelineError("music_synthesis_failed: " + (proc.stderr or proc.stdout or "")[-600:])
        _write_json(workdir / "music_meta.json", {"seed": music_seed, "file": str(music_wav)})

        # ---------------- 5. mix + master -----------------------------------------
        stage = "mix"
        master_wav = workdir / "audio" / "master.wav"
        with StageTimer(timers, "mix"):
            mix_info: dict[str, Any] = {}
            reuse_mix = False
            if opts.resume and master_wav.exists() and (workdir / "mix_info.json").exists():
                try:
                    prev = _read_json(workdir / "mix_info.json")
                    reuse_mix = abs(float(prev.get("duration", 0)) - total) < 0.06 and Path(prev.get("out", "")).name == "master.wav"
                    mix_info = prev
                except Exception:
                    reuse_mix = False
            if not reuse_mix:
                try:
                    mix_info = mix_audio(timeline, meta, music_wav, master_wav, workdir, config, logger)
                except AudioMixError as exc:
                    raise PipelineError(f"audio_mix_failed: {exc}") from exc
                _write_json(workdir / "mix_info.json", mix_info)
        public_audio = config.public_dir / "audio" / "master.wav"
        public_audio.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(master_wav, public_audio)
        render_props = workdir / "render-props.json"
        _write_json(render_props, {"timeline": timeline})

        # ---------------- 6. subtitles --------------------------------------------
        stage = "subtitles"
        sub_paths = write_subtitles(timeline, workdir, stem="captions")

        # ---------------- 7. render + QC loop -------------------------------------
        stage = "render"
        history.set_slot(slot_id, status="preparing", stage=stage, attempts=attempts)
        final_mp4 = workdir / "final.mp4"
        qa_path = workdir / "qa.json"
        qa: dict[str, Any] | None = None
        render_meta: dict[str, Any] = {}
        render_history: list[dict[str, Any]] = []

        if opts.resume and final_mp4.exists() and qa_path.exists():
            try:
                qa = _read_json(qa_path)
                if qa.get("passed") and abs(float(qa.get("metrics", {}).get("duration", 0) or 0) - total) < 0.2:
                    render_meta = _read_json(workdir / "render_meta.json") if (workdir / "render_meta.json").exists() else {"reused": True}
                    logger.info("render_and_qc_reused_from_checkpoint", file=str(final_mp4))
            except Exception:
                qa = None

        if not (qa and qa.get("passed")):
            max_attempts = int(config.get("render.max_attempts", 2))
            gemini = _gemini_for_review(config, logger)
            qa = None  # only a report from this render loop counts; never reuse a stale failed report
            for render_attempt in range(1, max_attempts + 1):
                stage = f"render:{render_attempt}"
                try:
                    with StageTimer(timers, f"render_{render_attempt}"):
                        rinfo = render_video(config, workdir, render_props, final_mp4, logger, concurrency=opts.concurrency)
                except PipelineError as exc:
                    render_history.append({"attempt": render_attempt, "error": str(exc)[:800]})
                    logger.error("render_attempt_failed", attempt=render_attempt, error=str(exc)[:400])
                    continue
                render_history.append({"attempt": render_attempt, **rinfo})
                stage = f"qc:{render_attempt}"
                with StageTimer(timers, f"qc_{render_attempt}"):
                    qa = validate_video(
                        final_mp4,
                        timeline,
                        config,
                        logger,
                        work_dir=workdir,
                        gemini=gemini,
                        run_ai_review=opts.allow_ai_review,
                    )
                save_qa(qa, qa_path)
                if qa.get("passed"):
                    render_meta = {"attempts": render_attempt, "render": rinfo, "history": render_history}
                    _write_json(workdir / "render_meta.json", render_meta)
                    break
                logger.error("qc_failed", attempt=render_attempt, errors=[e["name"] for e in qa.get("errors", [])])
            if not (qa and qa.get("passed")):
                if qa is None:
                    # Every render attempt crashed before producing a file to QC.
                    stage = f"render:{max_attempts}"
                    last_error = render_history[-1].get("error") if render_history else "no render attempted"
                    raise PipelineError(f"render_failed: all {max_attempts} render attempt(s) failed: {last_error}")
                err_names = [e["name"] for e in qa.get("errors", [])]
                raise PipelineError("qc_failed: " + (", ".join(err_names) if err_names else "qc failed"))

        # ---------------- 8. artifacts + history record ---------------------------
        stage = "history"
        try:
            contact = make_contact_sheet(final_mp4, workdir / "contact_sheet.png")
        except Exception as exc:  # contact sheet is a convenience, never a gate
            logger.warning("contact_sheet_failed", error=str(exc)[:200])
            contact = None
        file_hash = sha256_file(final_mp4)
        size = final_mp4.stat().st_size
        video_id = f"{slot_id}-{file_hash[:8]}"
        out_dir = config.out_dir / slot_id
        out_dir.mkdir(parents=True, exist_ok=True)
        artifact_sources = {
            "video": final_mp4,
            "srt": Path(sub_paths["srt"]),
            "ass": Path(sub_paths["ass"]),
            "story": workdir / "story.json",
            "script": workdir / "script.txt",
            "caption": workdir / "caption.txt",
            "timeline": workdir / "timeline.json",
            "qa": qa_path,
            "contact_sheet": workdir / "contact_sheet.png",
        }
        artifacts: dict[str, str] = {}
        for name, src in artifact_sources.items():
            if src.exists():
                if name == "video":
                    dest = out_dir / src.name
                else:
                    dest = out_dir / src.name
                shutil.copyfile(src, dest)
                artifacts[name] = rel_path(dest, config.root)
        artifacts["count"] = len([k for k in artifacts if k != "count"])

        record: dict[str, Any] = {
            "video_id": video_id,
            "slot_id": slot_id,
            "created_at": utc_now_iso(),
            "updated_at": utc_now_iso(),
            "scheduled_for_local": slot_local_iso,
            "scheduled_for_utc": slot_utc_iso,
            "planned_due_at_utc": due_at_iso,
            "published_at": None,
            "title": story["title"],
            "logline": story.get("logline", ""),
            "summary": story.get("summary", ""),
            "setting": story.get("setting", ""),
            "visual_concept": story.get("visual_concept", ""),
            "concept": story.get("visual_concept") or concept_text(story),
            "concept_text": concept_text(story),
            "concept_terms": story.get("concept_terms") or concept_terms(story),
            "script": story,
            "script_text": script_text(story),
            "characters": story["characters"],
            "scenes": _scene_summaries(story, timeline),
            "caption": story["caption"],
            "hashtags": story["hashtags"],
            "publish_text": caption_for_publish(story, int(config.get("buffer.max_caption_chars", 2200))),
            "story_source": story.get("story_source", "gemini"),
            "word_count": story.get("word_count", count_words(story)),
            "file_hash": file_hash,
            "file_size_bytes": size,
            "video_path": artifacts.get("video", rel_path(out_dir / "final.mp4", config.root)),
            "artifacts": artifacts,
            "duration_seconds": round(total, 3),
            "frames": timeline["durationInFrames"],
            "status": "prepared",
            "script_fingerprint": story.get("script_fingerprint"),
            "semantic_fingerprint": story.get("semantic_fingerprint") or semantic_fingerprint(story),
            "embedding": story.get("embedding"),
            "originality": story.get("originality"),
            "audio": {
                "loudness": (mix_info.get("measured_after") or {}),
                "gain_db": mix_info.get("applied_gain_db"),
                "limiter": mix_info.get("limiter_used"),
                "music_seed": music_seed,
                "rate_bump": bump_used,
            },
            "tts": {
                "voices": {c["id"]: c["voice"] for c in story["characters"]},
                "providers": sorted({m.get("provider", "edge") for m in meta.values()}),
                "narrator_provider": next((m.get("provider", "edge") for m in meta.values() if m.get("speaker") == "you"), None),
                "rate_bump": bump_used,
                "lines": len(meta),
            },
            "render": render_meta,
            "qa": qa,
            "timings": timers,
            "buffer_post_id": None,
            "buffer_asset_id": None,
            "buffer_channel_id": None,
            "buffer_due_at_utc": None,
            "buffer_verified": False,
            "published_at_utc": None,
            "error": None,
        }
        history.add_video(record)
        history.set_slot(
            slot_id,
            status="prepared",
            video_id=video_id,
            video_path=record["video_path"],
            title=story["title"],
            prepared_at=utc_now_iso(),
            error=None,
            stage="prepared",
        )
        logger.info("video_prepared", video_id=video_id, title=story["title"], seconds=round(total, 2), size_mb=round(size / 1e6, 2), source=story.get("story_source"))

        # ---------------- 9. publish with Buffer ----------------------------------
        if not opts.publish:
            result = {"slot_id": slot_id, "status": "prepared", "video_id": video_id, "title": story["title"], "mode": "dry_run", "publish": False}
        else:
            stage = "publish"
            history.set_slot(slot_id, status="preparing", stage=stage, video_id=video_id)
            due_at = datetime.fromisoformat(due_at_iso)
            try:
                result_buf = schedule_with_buffer(config, out_dir / "final.mp4", story, due_at, logger)
            except BufferError as exc:
                history.update_video(video_id, publish_error=f"{type(exc).__name__}: {exc}"[:600])
                history.set_slot(slot_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:600], error_stage="publish", video_id=video_id)
                raise PublishBlockedError(f"Buffer scheduling failed for {video_id}: {type(exc).__name__}: {exc}") from exc
            _write_json(workdir / "buffer-result.json", result_buf)
            history.update_video(
                video_id,
                status="scheduled",
                buffer_post_id=result_buf["post_id"],
                buffer_asset_id=result_buf["asset_id"],
                buffer_channel_id=result_buf["channel_id"],
                buffer_due_at_utc=result_buf["due_at_utc"],
                buffer_post=result_buf["post"],
                buffer_asset=result_buf["asset"],
                buffer_verified=result_buf["verified_in_posts"],
                publish_error=None,
            )
            history.set_slot(
                slot_id,
                status="scheduled",
                video_id=video_id,
                buffer_post_id=result_buf["post_id"],
                publish_due_at_utc=result_buf["due_at_utc"],
                scheduled_at=utc_now_iso(),
                error=None,
                stage="scheduled",
            )
            result = {
                "slot_id": slot_id,
                "status": "scheduled",
                "video_id": video_id,
                "title": story["title"],
                "mode": "publish",
                "publish": True,
                "buffer_post_id": result_buf["post_id"],
                "buffer_due_at_utc": result_buf["due_at_utc"],
                "buffer_verified": result_buf["verified_in_posts"],
            }
        return result

    except Exception as exc:
        # Roll the slot status back to a retryable/failed state; never delete history.
        message = f"{type(exc).__name__}: {exc}"[:800]
        logger.error("slot_failed", slot_id=slot_id, stage=stage, error=message)
        if isinstance(exc, PublishBlockedError):
            raise
        prior_slot = history.get_slot(slot_id) or {}
        if video_id is None:
            # The render/QC failed: if a failed video is not yet in history, record it so the
            # complete attempt (script, caption, QA) is auditable and never reused.
            video_id = _record_failed_video(config, history, workdir, story, slot_id, attempts, stage, message, timers, timeline if "timeline" in locals() else None)
            if video_id is None:
                history.add_rejected({"slot_id": slot_id, "stage": stage, "reason": message, "title": (story or {}).get("title")})
        history.set_slot(slot_id, status="failed", error=message, error_stage=stage, video_id=video_id, attempts=attempts, slot_local=slot_local_iso, slot_utc=slot_utc_iso, failed_at=utc_now_iso())
        raise PipelineError(f"slot {slot_id} failed at {stage}: {message}") from exc


def _record_failed_video(
    config: Config,
    history: HistoryStore,
    workdir: Path,
    story: dict[str, Any] | None,
    slot_id: str,
    attempts: int,
    stage: str,
    message: str,
    timers: dict[str, float],
    timeline: dict[str, Any] | None,
) -> str | None:
    """Persist a failed attempt (after a story exists) exactly once, if a finished MP4 is not already recorded."""
    if not story:
        return None
    existing_failed = [v for v in history.videos_for_slot(slot_id) if v.get("status") == "failed"]
    if existing_failed and existing_failed[-1].get("error_stage") == stage:
        return existing_failed[-1]["video_id"]
    final_mp4 = workdir / "final.mp4"
    qa_path = workdir / "qa.json"
    video_id = f"{slot_id}-failed-{attempts}-{uuid.uuid4().hex[:8]}"
    file_hash = sha256_file(final_mp4) if final_mp4.exists() else ""
    qa = _read_json(qa_path) if qa_path.exists() else None
    record: dict[str, Any] = {
        "video_id": video_id,
        "slot_id": slot_id,
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "scheduled_for_local": (history.get_slot(slot_id) or {}).get("slot_local"),
        "scheduled_for_utc": (history.get_slot(slot_id) or {}).get("slot_utc"),
        "title": story.get("title", "Untitled"),
        "logline": story.get("logline", ""),
        "summary": story.get("summary", ""),
        "setting": story.get("setting", ""),
        "visual_concept": story.get("visual_concept", ""),
        "concept": story.get("visual_concept") or concept_text(story),
        "concept_text": concept_text(story),
        "concept_terms": story.get("concept_terms") or concept_terms(story),
        "script": story,
        "script_text": script_text(story),
        "characters": story.get("characters", []),
        "scenes": _scene_summaries(story, timeline) if timeline else [],
        "caption": story.get("caption", ""),
        "hashtags": story.get("hashtags", []),
        "publish_text": caption_for_publish(story, int(config.get("buffer.max_caption_chars", 2200))),
        "story_source": story.get("story_source", "gemini"),
        "word_count": story.get("word_count", count_words(story)),
        "file_hash": file_hash,
        "file_size_bytes": final_mp4.stat().st_size if final_mp4.exists() else 0,
        "video_path": rel_path(final_mp4, config.root) if final_mp4.exists() else "",
        "artifacts": {"qa": rel_path(qa_path, config.root)} if qa_path.exists() else {},
        "duration_seconds": (timeline or {}).get("durationInSeconds"),
        "frames": (timeline or {}).get("durationInFrames"),
        "status": "failed",
        "error": message,
        "error_stage": stage,
        "script_fingerprint": story.get("script_fingerprint"),
        "semantic_fingerprint": story.get("semantic_fingerprint") or semantic_fingerprint(story),
        "embedding": story.get("embedding"),
        "originality": story.get("originality"),
        "render": {"attempts": attempts},
        "qa": qa,
        "timings": timers,
        "buffer_post_id": None,
        "buffer_asset_id": None,
        "buffer_channel_id": None,
        "buffer_due_at_utc": None,
        "buffer_verified": False,
        "published_at_utc": None,
    }
    try:
        history.add_video(record)
        return video_id
    except Exception:
        return None


# -------------------------------------------------------------------------- due slots
def run_due(
    config: Config,
    logger: Logger,
    publish: bool = False,
    allow_offline: bool = False,
    now: datetime | None = None,
    max_slots: int | None = None,
    resume: bool = True,
    offline_candidates: list[dict[str, Any]] | None = None,
    allow_ai_review: bool = True,
    concurrency: int | None = None,
    skip_idle: bool = False,
) -> dict[str, Any]:
    """The autonomous entry point: evaluate slots, produce every due video, record everything.

    With `skip_idle=True` a run that finds nothing to do (no processed/failed/missed/reconciled slots)
    does not append an entry to the history's `runs` log, so frequent polling schedules do not churn
    the committed history file.
    """
    now = (now or utc_now()).astimezone(UTC)
    run_id = f"run-{now.strftime('%Y%m%dT%H%M%SZ')}"
    started = time.time()
    state_dir = config.state_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    run_log_path = config.work_dir / "runs" / f"{run_id}.log"
    run_logger = Logger(
        run_log_path,
        secrets=[config.gemini_api_key, config.buffer_api_key, config.github_token, config.elevenlabs_api_key],
        quiet=logger.quiet,
    )
    summary: dict[str, Any] = {
        "run_id": run_id,
        "started_at": now.isoformat(),
        "publish": bool(publish),
        "allow_offline": bool(allow_offline),
        "processed": [],
        "missed": [],
        "failed": [],
        "skipped": [],
        "reconciled": [],
    }
    with FileLock(state_dir / "agent.lock"):
        history = HistoryStore(state_dir / "history.json")
        run_logger.info("run_start", run_id=run_id, publish=publish, now=now.isoformat(), timezone=config.timezone_name, history_videos=len(history.videos))
        if publish:
            try:
                summary["reconciled"] = reconcile_published(config, history, run_logger)
            except Exception as exc:  # reconciliation is best-effort
                run_logger.warning("reconcile_failed", error=str(exc)[:200])
        try:
            tracking_since = datetime.fromisoformat(str(history.data.get("created_at", "")).replace("Z", "+00:00"))
        except ValueError:
            tracking_since = None
        evaluation = evaluate_slots(now, config.settings, history.slots, publish=publish, tracking_since=tracking_since)
        new_missed = 0
        for slot in evaluation["missed"]:
            rec = history.get_slot(slot["slot_id"])
            if rec is None or rec.get("status") != "missed":
                history.set_slot(
                    slot["slot_id"],
                    status="missed",
                    slot_local=slot["slot_local"],
                    slot_utc=slot["slot_utc"],
                    missed_at=utc_now_iso(),
                    reason=slot["reason"],
                )
                new_missed += 1
            summary["missed"].append({"slot_id": slot["slot_id"], "reason": slot["reason"]})
            run_logger.warning("slot_missed", slot_id=slot["slot_id"], reason=slot["reason"])

        limit = int(max_slots if max_slots is not None else config.get("schedule.max_slots_per_run", 2))
        due = evaluation["due"][: max(0, limit)]
        opts = PipelineOptions(publish=publish, allow_offline=allow_offline, now=now, resume=resume, allow_ai_review=allow_ai_review, offline_candidates=offline_candidates, concurrency=concurrency)
        for slot in due:
            try:
                res = run_slot(config, history, run_logger, slot, opts)
                summary["processed"].append(res)
                run_logger.info("slot_result", slot_id=slot["slot_id"], status=res.get("status"), video_id=res.get("video_id"), title=res.get("title"))
            except Exception as exc:
                err = {"slot_id": slot["slot_id"], "error": f"{type(exc).__name__}: {exc}"[:900]}
                summary["failed"].append(err)
                run_logger.error("slot_failed", **err)
        summary["evaluation"] = {
            "due": [s["slot_id"] for s in evaluation["due"]],
            "upcoming": [{"slot_id": s["slot_id"], "opens_at_utc": s.get("opens_at_utc")} for s in evaluation["upcoming"]],
            "done": [{"slot_id": s["slot_id"], "reason": s["reason"]} for s in evaluation["done"]],
        }
        summary["finished_at"] = utc_now_iso()
        summary["seconds"] = round(time.time() - started, 1)
        summary["ok"] = not summary["failed"]
        # Slots that were already marked missed stay in evaluation["missed"] for a day; only a newly
        # recorded miss counts as work, otherwise idle polls would still churn the history file.
        did_work = bool(summary["processed"] or summary["failed"] or summary["reconciled"] or new_missed)
        if did_work or not skip_idle:
            history.add_run({
                "run_id": run_id,
                "started_at": summary["started_at"],
                "finished_at": summary["finished_at"],
                "seconds": summary["seconds"],
                "publish": bool(publish),
                "processed": [{"slot_id": p["slot_id"], "status": p["status"], "video_id": p.get("video_id"), "buffer_post_id": p.get("buffer_post_id")} for p in summary["processed"]],
                "failed": summary["failed"],
                "missed": summary["missed"],
            })
        run_logger.info("run_done", processed=len(summary["processed"]), failed=len(summary["failed"]), missed=len(summary["missed"]), seconds=summary["seconds"], idle=not did_work)
    summary["log_path"] = str(run_log_path)
    return summary


def prepare_slot(
    config: Config,
    logger: Logger,
    slot_id: str | None = None,
    publish: bool = False,
    allow_offline: bool = False,
    now: datetime | None = None,
    resume: bool = True,
    offline_candidates: list[dict[str, Any]] | None = None,
    allow_ai_review: bool = True,
    concurrency: int | None = None,
) -> dict[str, Any]:
    """Manually produce one specific slot (defaults to the next upcoming local slot)."""
    now = (now or utc_now()).astimezone(UTC)
    if slot_id is None:
        hist = HistoryStore(config.state_dir / "history.json") if (config.state_dir / "history.json").exists() else None
        try:
            tracking_since = datetime.fromisoformat(str(hist.data.get("created_at", "")).replace("Z", "+00:00")) if hist else None
        except ValueError:
            tracking_since = None
        evaluation = evaluate_slots(now, config.settings, hist.slots if hist else {}, publish=publish, tracking_since=tracking_since)
        cands = evaluation["due"] + evaluation["upcoming"]
        if not cands:
            raise PipelineError("No upcoming slot found in the scheduler horizon")
        slot_id = cands[0]["slot_id"]
    slot_local = parse_slot_id(slot_id, config.timezone_name)
    slot_utc = slot_local.astimezone(UTC)
    due_at = publish_due_time(slot_local, now, config.settings)
    slot = {"slot_id": slot_id, "slot_local": slot_local.isoformat(), "slot_utc": slot_utc.isoformat(), "due_at_utc": due_at.isoformat()}
    config.state_dir.mkdir(parents=True, exist_ok=True)
    with FileLock(config.state_dir / "agent.lock"):
        history = HistoryStore(config.state_dir / "history.json")
        opts = PipelineOptions(publish=publish, allow_offline=allow_offline, now=now, resume=resume, allow_ai_review=allow_ai_review, offline_candidates=offline_candidates, concurrency=concurrency)
        res = run_slot(config, history, logger, slot, opts)
        res["slot_local"] = slot_local.isoformat()
        return res
