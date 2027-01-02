"""Command line interface: python -m agent.cli <command>."""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .buffer_client import BufferAuthError, BufferClient, BufferConfigError, BufferError
from .config import Config, load_config
from .history import HistoryStore
from .logging_utils import Logger
from .media import ffmpeg_bin, ffprobe_bin, node_bin, run_command
from .pipeline import PipelineError, prepare_slot, run_due
from .scheduler import evaluate_slots, local_label, parse_now, parse_slot_id, utc_now
from .validate import save_qa, validate_video

UTC = timezone.utc


def _setup_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass


def _logger(config: Config, name: str = "cli") -> Logger:
    return Logger(
        config.work_dir / "logs" / f"{name}.log",
        secrets=[config.gemini_api_key, config.buffer_api_key, config.github_token, config.elevenlabs_api_key],
    )


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


# ------------------------------------------------------------------------- doctor
def _tool_version(cmd: list[str]) -> tuple[bool, str]:
    try:
        proc = run_command(cmd, timeout=30)
        first = (proc.stdout or proc.stderr or "").strip().splitlines()[0] if (proc.stdout or proc.stderr or "").strip() else ""
        return proc.returncode == 0, first[:120]
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def cmd_doctor(args: argparse.Namespace, config: Config) -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, required: bool = True) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "required": required})

    add("python", sys.version_info >= (3, 10), platform.python_version())
    ok, ver = _tool_version([node_bin(), "--version"])
    add("node", ok, ver)
    ok, ver = _tool_version([ffmpeg_bin(), "-version"])
    add("ffmpeg", ok, ver)
    ok, ver = _tool_version([ffprobe_bin(), "-version"])
    add("ffprobe", ok, ver)
    remotion_cli = config.root / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    add("remotion_cli", remotion_cli.exists(), str(remotion_cli))
    ok, ver = _tool_version([node_bin(), str(remotion_cli), "--version"]) if remotion_cli.exists() else (False, "missing")
    add("remotion_version", ok or ver.startswith("@remotion/cli"), ver)
    add("music_script", (config.root / "scripts" / "synth_music.mjs").exists(), "scripts/synth_music.mjs")
    # Timezone database must work without a system tzdata (Windows): zoneinfo + tzdata package.
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(config.timezone_name)
        now_local = utc_now().astimezone(tz)
        add("timezone", True, f"{config.timezone_name}: {now_local.strftime('%Y-%m-%d %H:%M %Z')} (DST offset {now_local.strftime('%z')})")
    except Exception as exc:
        add("timezone", False, f"{type(exc).__name__}: {exc}")
    # History integrity.
    try:
        history = HistoryStore(config.state_dir / "history.json")
        problems = history.verify()
        add("history_integrity", not problems, "; ".join(problems[:5]) or f"{len(history.videos)} videos, {len(history.rejected)} rejected, {len(history.slots)} slots")
    except Exception as exc:
        add("history_integrity", False, f"{type(exc).__name__}: {exc}")
    # Credentials are configuration, not hard failures.
    secrets = config.secret_status()
    add("GEMINI_API_KEY", secrets["GEMINI_API_KEY"], "configured" if secrets["GEMINI_API_KEY"] else "missing (story generation and AI review unavailable; offline fallback only)", required=False)
    add("BUFFER_API_KEY", secrets["BUFFER_API_KEY"], "configured" if secrets["BUFFER_API_KEY"] else "missing (scheduling unavailable; dry-run only)", required=False)
    add(
        "ELEVENLABS_API_KEY",
        secrets["ELEVENLABS_API_KEY"],
        "configured (narrator uses ElevenLabs voice " + str(config.elevenlabs_voice_id or "n/a") + ")" if secrets["ELEVENLABS_API_KEY"] else f"missing (narrator falls back to Edge TTS {config.edge_narrator_voice})",
        required=False,
    )
    add(
        "narrator_voice",
        True,
        f"requested={config.narrator_voice} provider={config.narrator_provider} edge_fallback={config.edge_narrator_voice}",
        required=False,
    )
    if args.probe_tts:
        ok, ver = _tool_version([sys.executable, "-c", "import edge_tts, sys; print('edge-tts', edge_tts.__version__ if hasattr(edge_tts,'__version__') else 'ok')"])
        add("edge_tts_package", ok, ver)
        try:
            import asyncio

            import edge_tts

            edge_voice = config.edge_narrator_voice

            async def _probe() -> int:
                n = 0
                async for chunk in edge_tts.Communicate("Doctor check.", edge_voice, rate=config.narrator_rate, boundary="WordBoundary").stream():
                    if chunk.get("type") == "audio":
                        n += len(chunk.get("data", b""))
                return n

            size = asyncio.run(asyncio.wait_for(_probe(), timeout=40))
            add("edge_tts_live", size > 1000, f"{edge_voice} synthesized {size} bytes")
        except Exception as exc:
            add("edge_tts_live", False, f"{type(exc).__name__}: {exc}", required=False)
        if config.elevenlabs_api_key and config.elevenlabs_voice_id:
            try:
                from .elevenlabs_client import ElevenLabsClient

                from .tts import rate_to_speed

                client = ElevenLabsClient(
                    config.elevenlabs_api_key,
                    model_id=config.elevenlabs_model,
                    voice_settings=config.elevenlabs_voice_settings,
                    output_format=config.elevenlabs_output_format,
                    timeout=config.elevenlabs_timeout,
                )
                audio, words = client.synthesize_with_timestamps(
                    "Doctor check.", config.elevenlabs_voice_id, speed=rate_to_speed(config.narrator_rate)
                )
                add(
                    "elevenlabs_live",
                    len(audio) > 1000,
                    f"{config.elevenlabs_voice_id} ({config.elevenlabs_model}) synthesized {len(audio)} bytes, {len(words)} words",
                    required=False,
                )
            except Exception as exc:
                add("elevenlabs_live", False, f"{type(exc).__name__}: {str(exc)[:180]}", required=False)
        elif config.elevenlabs_api_key:
            add("elevenlabs_live", False, f"skipped: narrator voice {config.narrator_voice!r} is not an ElevenLabs voice ID", required=False)

    required_failures = [c for c in checks if c["required"] and not c["ok"]]
    report = {"version": __version__, "root": str(config.root), "ok": not required_failures, "checks": checks, "secrets": secrets}
    if args.json:
        _print_json(report)
    else:
        print(f"TikTok Video Agent {__version__} doctor  ({config.root})")
        for c in checks:
            mark = "OK  " if c["ok"] else ("FAIL" if c["required"] else "WARN")
            print(f"  [{mark}] {c['name']}: {c['detail']}")
        print("\nReady for dry runs." if report["ok"] else "\nSome required checks failed.")
    return 0 if report["ok"] else 1


# ------------------------------------------------------------------------- status
def cmd_status(args: argparse.Namespace, config: Config) -> int:
    history = HistoryStore(config.state_dir / "history.json")
    summary = history.summary()
    videos = history.videos
    slots = history.slots
    if args.json:
        _print_json(
            {
                "summary": summary,
                "videos": [
                    {k: v.get(k) for k in ("video_id", "slot_id", "title", "status", "scheduled_for_local", "scheduled_for_utc", "buffer_post_id", "buffer_due_at_utc", "published_at", "video_path", "duration_seconds", "file_hash", "created_at")}
                    for v in videos
                ],
                "slots": slots,
                "rejected": [{"slot_id": r.get("slot_id"), "stage": r.get("stage"), "reason": str(r.get("reason", ""))[:200], "rejected_at": r.get("rejected_at")} for r in history.rejected],
                "recent_runs": history.data.get("runs", [])[-5:],
                "integrity": history.verify(),
            }
        )
        return 0
    print(f"History: {config.state_dir / 'history.json'}")
    print(f"Videos: {summary['videos']} {summary['by_status']} | rejected: {summary['rejected']} | slots tracked: {summary['slots']}")
    if videos:
        print("\nLatest videos:")
        for v in videos[-10:]:
            print(f"  {v['video_id']}  [{v['status']}]  {v.get('scheduled_for_local', '')}  {v.get('title', '')}  post={v.get('buffer_post_id') or '-'}")
    if slots:
        print("\nSlots:")
        for sid in sorted(slots)[-14:]:
            s = slots[sid]
            print(f"  {sid}  {s.get('status', '?'):<10} video={s.get('video_id') or '-'} post={s.get('buffer_post_id') or '-'} attempts={s.get('attempts', 0)}" + (f" error={str(s.get('error'))[:80]}" if s.get("error") else ""))
    if history.rejected:
        print("\nRejected candidates:")
        for r in history.rejected[-5:]:
            print(f"  {r.get('rejected_at')}  slot={r.get('slot_id')} stage={r.get('stage')}  {str(r.get('reason', ''))[:140]}")
    problems = history.verify()
    print("\nIntegrity: " + ("OK" if not problems else "; ".join(problems[:6])))
    return 0


# -------------------------------------------------------------------------- slots
def cmd_slots(args: argparse.Namespace, config: Config) -> int:
    now = parse_now(args.now)
    history = HistoryStore(config.state_dir / "history.json")
    publish = bool(args.publish) or bool(config.buffer_api_key)
    try:
        tracking_since = datetime.fromisoformat(str(history.data.get("created_at", "")).replace("Z", "+00:00"))
    except ValueError:
        tracking_since = None
    ev = evaluate_slots(now, config.settings, history.slots, publish=publish, tracking_since=tracking_since)
    if args.json:
        _print_json({"now_utc": now.isoformat(), "now_local": now.astimezone(__import__("zoneinfo").ZoneInfo(config.timezone_name)).isoformat(), **ev})
        return 0
    tz_name = config.timezone_name
    print(f"Now: {now.astimezone(__import__('zoneinfo').ZoneInfo(tz_name)).strftime('%Y-%m-%d %H:%M:%S %Z')} ({tz_name})   publish_mode={'on' if publish else 'dry-run'}")
    for key in ("due", "upcoming", "done", "missed"):
        print(f"\n{key.upper()}:")
        if not ev[key]:
            print("  (none)")
        for s in ev[key]:
            extra = ""
            if key == "due":
                extra = f" -> publish {local_label(s['due_at_utc'], tz_name)} local ({s['due_at_utc']}), action={s['action']}, late={s['late']}"
            elif key == "upcoming":
                extra = f" -> opens {local_label(s['opens_at_utc'], tz_name)} local"
            else:
                extra = f" ({s.get('reason', '')})"
            print(f"  {s['slot_id']}  {s['local_label']}{extra}")
    return 0


# ------------------------------------------------------------------------ run-due
def cmd_run_due(args: argparse.Namespace, config: Config) -> int:
    if args.publish and not config.buffer_api_key:
        print("ERROR: --publish requires BUFFER_API_KEY (Buffer API key with assets:read, assets:write and posts:write scopes).", file=sys.stderr)
        return 2
    logger = _logger(config, "run-due")
    try:
        summary = run_due(
            config,
            logger,
            publish=args.publish,
            allow_offline=args.allow_offline,
            now=parse_now(args.now),
            max_slots=args.max_slots,
            resume=not args.no_resume,
            allow_ai_review=not args.no_ai_review,
            concurrency=args.concurrency,
            skip_idle=bool(getattr(args, "skip_idle", False)),
        )
    except PipelineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(summary)
    else:
        print(f"Run {summary['run_id']} finished in {summary['seconds']}s  publish={summary['publish']}")
        for p in summary["processed"]:
            print(f"  [{p.get('status')}] {p['slot_id']}  video={p.get('video_id')}  post={p.get('buffer_post_id') or '-'}  {p.get('title', '')}")
        for f in summary["failed"]:
            print(f"  [FAILED] {f['slot_id']}: {f['error']}")
        for m in summary["missed"]:
            print(f"  [MISSED] {m['slot_id']}: {m['reason']}")
        total_processed = len(summary["processed"])
        if total_processed == 0 and not summary["failed"]:
            print("  Nothing due right now.")
    return 0 if summary.get("ok") else 1


# ------------------------------------------------------------------------ prepare
def cmd_prepare(args: argparse.Namespace, config: Config) -> int:
    if args.publish and not config.buffer_api_key:
        print("ERROR: --publish requires BUFFER_API_KEY.", file=sys.stderr)
        return 2
    if args.publish and not args.yes:
        print("ERROR: --publish schedules a real post in Buffer. Re-run with --yes to confirm.", file=sys.stderr)
        return 2
    logger = _logger(config, "prepare")
    try:
        res = prepare_slot(
            config,
            logger,
            slot_id=args.slot,
            publish=args.publish,
            allow_offline=args.allow_offline,
            now=parse_now(args.now),
            resume=not args.no_resume,
            allow_ai_review=not args.no_ai_review,
            concurrency=args.concurrency,
        )
    except PipelineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(res)
    else:
        print(f"Slot {res['slot_id']}: {res.get('status')}  mode={res.get('mode')}  video={res.get('video_id')}  post={res.get('buffer_post_id') or '-'}  {res.get('title', '')}")
    return 0


# --------------------------------------------------------------------- test-buffer
def cmd_test_buffer(args: argparse.Namespace, config: Config) -> int:
    if not config.buffer_api_key:
        print("ERROR: BUFFER_API_KEY is not configured (https://publish.buffer.com/settings/api).", file=sys.stderr)
        return 2
    client = BufferClient(
        config.buffer_api_key,
        api_url=config.get("buffer.api_url", "https://api.buffer.com"),
        uploads_url=config.get("buffer.uploads_url", "https://uploads.buffer.com"),
        max_retries=int(config.get("buffer.max_retries", 3)),
        logger=Logger(quiet=True),
    )
    try:
        orgs = client.get_organizations()
        report: dict[str, Any] = {"organizations": [], "tiktok_channel": None}
        all_channels: list[dict[str, Any]] = []
        for org in orgs:
            chans = client.list_channels(org["id"])
            report["organizations"].append({"id": org["id"], "name": org.get("name", ""), "channels": chans})
            all_channels.extend([{**c, "organization_id": org["id"]} for c in chans])
        tiktok = [c for c in all_channels if c["service"] == "tiktok"]
        if tiktok:
            report["tiktok_channel"] = {"id": tiktok[0]["id"], "name": tiktok[0].get("displayName") or tiktok[0].get("name"), "organization_id": tiktok[0]["organization_id"]}
        if args.upload:
            if not args.yes:
                print("ERROR: --upload creates a REAL scheduled TikTok post in Buffer. Add --yes to confirm.", file=sys.stderr)
                return 2
            if not args.due:
                print("ERROR: --due 2026-01-01T14:00:00+02:00 is required with --upload.", file=sys.stderr)
                return 2
            due = datetime.fromisoformat(args.due.replace("Z", "+00:00"))
            if due.tzinfo is None:
                due = due.replace(tzinfo=UTC)
            text = args.text or "TikTok Video Agent upload test - please ignore. Original AI-assisted animation made with code."
            res = client.schedule_video(
                args.upload,
                text=text,
                due_at=due,
                organization_id=config.buffer_organization_id,
                channel_id=config.buffer_channel_id,
                thumbnail_offset_ms=int(config.get("buffer.thumbnail_offset_ms", 2500)),
            )
            report["scheduled"] = {k: res[k] for k in ("post_id", "asset_id", "channel_id", "channel_name", "organization_id", "due_at_utc", "verified_in_posts", "post")}
    except BufferAuthError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    except BufferConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 4
    except BufferError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 5
    if args.json:
        _print_json(report)
    else:
        print("Buffer API connection OK.")
        for o in report["organizations"]:
            print(f"  Organization {o['id']} ({o['name']}):")
            for c in o["channels"]:
                print(f"    - {c['service']:<10} {c['id']}  {c.get('displayName') or c.get('name')}  paused={c.get('isQueuePaused')}")
        if report["tiktok_channel"]:
            print(f"  TikTok channel: {report['tiktok_channel']['id']} ({report['tiktok_channel']['name']})  org={report['tiktok_channel']['organization_id']}")
        else:
            print("  No TikTok channel connected. Connect TikTok in Buffer (Settings > Channels) before publishing.")
        if "scheduled" in report:
            s = report["scheduled"]
            print(f"  Scheduled post {s['post_id']} for {s['due_at_utc']} (confirmed in posts list: {s['verified_in_posts']})")
        else:
            print("\nNext: set repository secrets BUFFER_API_KEY, BUFFER_ORGANIZATION_ID and BUFFER_CHANNEL_ID from the IDs above.")
    return 0


# ------------------------------------------------------------------------ validate
def cmd_validate(args: argparse.Namespace, config: Config) -> int:
    timeline = json.loads(Path(args.timeline).read_text(encoding="utf-8-sig")) if args.timeline else {}
    gemini = None
    if config.gemini_api_key and not args.no_ai:
        from .gemini_client import GeminiClient

        g = config.settings.get("gemini", {})
        gemini = GeminiClient(config.gemini_api_key, model=config.gemini_model, fallback_models=g.get("fallback_models", []), embedding_model=g.get("embedding_model", "gemini-embedding-001"), max_retries=int(g.get("max_retries", 3)), logger=Logger(quiet=True))
    report = validate_video(args.file, timeline, config, Logger(quiet=True), work_dir=Path(args.work_dir) if args.work_dir else None, gemini=gemini, run_ai_review=not args.no_ai)
    if args.out:
        save_qa(report, Path(args.out))
    if args.json:
        _print_json(report)
    else:
        print(f"QC {'PASSED' if report['passed'] else 'FAILED'} for {report['file']}")
        for c in report["checks"]:
            print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}: {c['detail']}")
        print(f"  AI review: {report['ai_review'].get('status')}")
    return 0 if report["passed"] else 1


# ---------------------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m agent.cli", description="TikTok Video Agent: autonomous chibi-3D short generator")
    p.add_argument("--version", action="version", version=f"tiktok-video-agent {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="check tools, timezone, history and credentials")
    d.add_argument("--json", action="store_true")
    d.add_argument("--probe-tts", action="store_true", help="also synthesize test sentences with Edge TTS and (if configured) the ElevenLabs narrator voice")
    d.set_defaults(func=cmd_doctor)

    s = sub.add_parser("status", help="show history: videos, slots, rejected candidates, integrity")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    sl = sub.add_parser("slots", help="show which schedule slots are due, upcoming, done or missed")
    sl.add_argument("--now", help="override current time (ISO 8601, UTC if no offset)")
    sl.add_argument("--publish", action="store_true", help="evaluate as if publishing with Buffer is enabled")
    sl.add_argument("--json", action="store_true")
    sl.set_defaults(func=cmd_slots)

    r = sub.add_parser("run-due", help="autonomous run: produce and schedule every due slot")
    r.add_argument("--publish", action="store_true", help="schedule with Buffer (requires BUFFER_API_KEY)")
    r.add_argument("--allow-offline", action="store_true", help="allow the deterministic offline story fallback (tests/dry runs only)")
    r.add_argument("--now", help="override current time (ISO 8601)")
    r.add_argument("--max-slots", type=int, default=None)
    r.add_argument("--no-resume", action="store_true", help="ignore work/<slot>/ checkpoints")
    r.add_argument("--no-ai-review", action="store_true", help="skip the Gemini visual review even if a key exists")
    r.add_argument("--concurrency", type=int, default=None, help="Remotion render concurrency")
    r.add_argument("--skip-idle", action="store_true", help="do not append a run entry to history when nothing was due")
    r.add_argument("--json", action="store_true")
    r.set_defaults(func=cmd_run_due)

    pr = sub.add_parser("prepare", help="produce one slot now (dry-run unless --publish --yes)")
    pr.add_argument("--slot", help="slot id YYYY-MM-DD-HHMM (default: next upcoming slot)")
    pr.add_argument("--publish", action="store_true")
    pr.add_argument("--yes", action="store_true", help="confirm a real Buffer schedule when used with --publish")
    pr.add_argument("--allow-offline", action="store_true")
    pr.add_argument("--now", help="override current time (ISO 8601)")
    pr.add_argument("--no-resume", action="store_true")
    pr.add_argument("--no-ai-review", action="store_true")
    pr.add_argument("--concurrency", type=int, default=None)
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_prepare)

    tb = sub.add_parser("test-buffer", help="verify Buffer credentials; optionally schedule a real test post")
    tb.add_argument("--json", action="store_true")
    tb.add_argument("--upload", help="video file to upload and schedule (creates a REAL post)")
    tb.add_argument("--due", help="schedule time for --upload, ISO 8601 with offset")
    tb.add_argument("--text", help="caption text for --upload")
    tb.add_argument("--yes", action="store_true", help="confirm the real upload/schedule")
    tb.set_defaults(func=cmd_test_buffer)

    v = sub.add_parser("validate", help="run QC on an existing rendered video")
    v.add_argument("file")
    v.add_argument("--timeline", help="timeline.json for coverage checks and AI review context")
    v.add_argument("--out", help="write QA report JSON here")
    v.add_argument("--work-dir", help="directory for extracted review frames")
    v.add_argument("--no-ai", action="store_true")
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_validate)
    return p


def main(argv: list[str] | None = None) -> int:
    _setup_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()
    return int(args.func(args, config))


if __name__ == "__main__":
    raise SystemExit(main())
