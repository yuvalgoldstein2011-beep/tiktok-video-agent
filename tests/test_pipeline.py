"""End-to-end pipeline tests (dry-run and publish) with the heavy stages faked.

The real story bank, timeline builder, subtitle export, history store, lock, scheduler and
pipeline control flow all run; only Edge TTS / music synth / ffmpeg mix / Remotion render /
QC / Buffer network calls are replaced by deterministic fakes.
"""
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import agent.pipeline as pipeline
from agent.buffer_client import BufferAuthError, BufferError
from agent.history import HistoryStore
from agent.logging_utils import Logger
from agent.pipeline import (
    PipelineError,
    PublishBlockedError,
    caption_for_publish,
    prepare_slot,
    run_due,
    sha256_file,
)
from agent.scheduler import parse_slot_id

from conftest import fake_meta_for

UTC = timezone.utc
NOW = datetime(2026, 6, 1, 7, 30, tzinfo=UTC)  # 10:30 in Israel; the 14:00 local slot is due for preparation
SLOT = "2026-06-01-1400"


def _qc_pass(timeline, **extra):
    return {
        "passed": True,
        "file": str(extra.get("file", "")),
        "file_size_bytes": 1234,
        "errors": [],
        "warning_list": [],
        "checks": [{"name": "fake_gate", "passed": True, "detail": "ok", "severity": "error"}],
        "metrics": {"duration": timeline["durationInSeconds"], "loudness": {"lufs": -14.2, "true_peak_db": -2.5}},
        "ai_review": {"status": "skipped", "reason": "disabled"},
    }


class Fakes:
    def __init__(self):
        self.synth_calls = []
        self.mix_calls = []
        self.render_calls = []
        self.qc_calls = []
        self.buffer_calls = []
        self.contact_calls = []
        self.qc_results = []          # queue of bool / dict; default pass
        self.render_failures = 0      # number of render attempts that raise
        self.qc_failures = 0          # number of QC attempts that fail
        self.buffer_error = None
        self.buffer_result = None
        self.synth_rate_bumps = []

    def install(self, monkeypatch):
        fakes = self

        def fake_synth(story, work_dir, config, logger, force=False, rate_bump=0):
            fakes.synth_calls.append({"rate_bump": rate_bump})
            fakes.synth_rate_bumps.append(rate_bump)
            work_dir = Path(work_dir)
            (work_dir / "audio" / "lines").mkdir(parents=True, exist_ok=True)
            meta = fake_meta_for(story, work_dir)
            for m in meta.values():
                Path(m["file"]).write_bytes(b"RIFF0000WAVE")
            (work_dir / "audio" / "line_meta.json").write_text(json.dumps(meta), encoding="utf-8")
            return meta

        def fake_run_command(cmd, timeout=None, cwd=None, env=None):
            cmd = [str(c) for c in cmd]
            if "--out" in cmd:
                out = Path(cmd[cmd.index("--out") + 1])
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b"RIFF$\x00\x00\x00WAVEfmt ")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_mix(timeline, meta, music_wav, out_wav, work_dir, config, logger, **kw):
            fakes.mix_calls.append({"music": str(music_wav), "out": str(out_wav), "lines": len(meta)})
            out = Path(out_wav)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"RIFF" + b"\x01\x02" * 2048)
            return {
                "out": str(out),
                "duration": round(float(timeline["durationInSeconds"]), 4),
                "timeline_duration": round(float(timeline["durationInSeconds"]), 4),
                "applied_gain_db": 6.5,
                "limiter_used": True,
                "measured_before": {"input_i": -20.5, "input_tp": -2.4},
                "measured_after": {"lufs": -14.2, "true_peak_db": -2.9},
                "lines": len(meta),
            }

        def fake_render(config, work_dir, render_props, out_mp4, logger, concurrency=None, timeout=None):
            props = json.loads(Path(render_props).read_text(encoding="utf-8"))
            fakes.render_calls.append({"out": str(out_mp4), "props": str(render_props), "frames": props["timeline"]["durationInFrames"], "public_audio_exists": (Path(config.public_dir) / "audio" / "master.wav").exists()})
            if fakes.render_failures > 0:
                fakes.render_failures -= 1
                raise PipelineError("render_failed: simulated crash")
            out = Path(out_mp4)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"fake-video-" + str(len(fakes.render_calls)).encode())
            return {"seconds": 0.5, "bytes": out.stat().st_size, "concurrency": 1}

        def fake_validate(video_path, timeline, config, logger, work_dir=None, gemini=None, run_ai_review=None, timeout=900.0):
            fakes.qc_calls.append({"file": str(video_path), "ai": run_ai_review})
            if fakes.qc_failures > 0:
                fakes.qc_failures -= 1
                return {"passed": False, "file": str(video_path), "errors": [{"name": "no_frozen_frames", "detail": "simulated freeze"}], "checks": [], "metrics": {"duration": timeline["durationInSeconds"]}, "ai_review": {"status": "skipped"}, "warning_list": []}
            return _qc_pass(timeline, file=video_path)

        def fake_contact(video_path, out_png, **kw):
            fakes.contact_calls.append(str(out_png))
            Path(out_png).parent.mkdir(parents=True, exist_ok=True)
            Path(out_png).write_bytes(b"\x89PNG fake")
            return Path(out_png)

        def fake_schedule(config, video_path, story, due_at, logger, client=None):
            fakes.buffer_calls.append({"file": str(video_path), "title": story["title"], "due_at": due_at.isoformat(), "exists": Path(video_path).exists(), "sha256": sha256_file(video_path) if Path(video_path).exists() else None})
            if fakes.buffer_error:
                raise fakes.buffer_error
            result = fakes.buffer_result or {
                "post_id": "post_abc123",
                "asset_id": "asset_xyz",
                "channel_id": "ch_tiktok",
                "channel_name": "Test TikTok",
                "organization_id": "org_1",
                "due_at_utc": due_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "post": {"id": "post_abc123", "status": "scheduled", "dueAt": due_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "channelId": "ch_tiktok"},
                "asset": {"id": "asset_xyz", "status": "ready", "type": "video"},
                "verified": {"id": "post_abc123", "status": "scheduled"},
                "verified_in_posts": True,
            }
            return result

        monkeypatch.setattr(pipeline, "synthesize_story", fake_synth)
        monkeypatch.setattr(pipeline, "run_command", fake_run_command)
        monkeypatch.setattr(pipeline, "mix_audio", fake_mix)
        monkeypatch.setattr(pipeline, "render_video", fake_render)
        monkeypatch.setattr(pipeline, "validate_video", fake_validate)
        monkeypatch.setattr(pipeline, "make_contact_sheet", fake_contact)
        monkeypatch.setattr(pipeline, "schedule_with_buffer", fake_schedule)
        return fakes


@pytest.fixture
def fakes(monkeypatch):
    return Fakes().install(monkeypatch)


@pytest.fixture
def seeded_config(make_config):
    cfg = make_config()
    # Pretend the agent has existed for a while so old slots are evaluated normally.
    store = HistoryStore(cfg.state_dir / "history.json")
    store.data["created_at"] = "2026-05-01T00:00:00Z"
    store.save()
    return cfg


def _logger():
    return Logger(quiet=True)


# ------------------------------------------------------------------- dry run
def test_run_due_dry_run_produces_complete_video_and_history(seeded_config, fakes):
    cfg = seeded_config
    summary = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert summary["ok"] is True
    assert [p["slot_id"] for p in summary["processed"]] == [SLOT]
    res = summary["processed"][0]
    assert res["status"] == "prepared" and res["mode"] == "dry_run" and res["publish"] is False
    assert res["title"] == "The Last Jammy Dodger"

    assert len(fakes.synth_calls) == 1 and len(fakes.mix_calls) == 1
    assert len(fakes.render_calls) == 1 and fakes.render_calls[0]["public_audio_exists"] is True
    assert len(fakes.qc_calls) == 1 and fakes.qc_calls[0]["ai"] is True
    assert fakes.buffer_calls == [], "dry run never touches Buffer"
    # Phase 1 generated the story, voices, timeline, music and mix; phase 2 rendered + QC'd.
    assert summary["missed"] == [] or all(m["slot_id"] != SLOT for m in summary["missed"])

    work = cfg.work_dir / SLOT
    for name in ("story.json", "script.txt", "caption.txt", "originality.json", "timeline.json", "music_meta.json", "mix_info.json", "render-props.json", "captions.srt", "captions.ass", "final.mp4", "qa.json", "render_meta.json", "contact_sheet.png", "run.log"):
        assert (work / name).exists(), f"missing checkpoint {name}"
    assert (work / "audio" / "music.wav").exists() and (work / "audio" / "master.wav").exists()
    assert (cfg.public_dir / "audio" / "master.wav").exists()
    props = json.loads((work / "render-props.json").read_text(encoding="utf-8"))
    assert props["timeline"]["audioSrc"] == "audio/master.wav"
    assert 80.0 <= props["timeline"]["durationInSeconds"] <= 90.0

    out = cfg.out_dir / SLOT
    for name in ("final.mp4", "captions.srt", "captions.ass", "story.json", "script.txt", "caption.txt", "timeline.json", "qa.json", "contact_sheet.png"):
        assert (out / name).exists(), f"missing artifact {name}"

    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.verify() == []
    assert len(history.videos) == 1
    rec = history.videos[0]
    assert rec["status"] == "prepared" and rec["slot_id"] == SLOT
    assert rec["video_id"] == f"{SLOT}-{sha256_file(out / 'final.mp4')[:8]}"
    assert rec["video_path"] == f"out/{SLOT}/final.mp4"
    assert rec["file_hash"] == sha256_file(out / "final.mp4") and rec["file_size_bytes"] > 0
    assert rec["story_source"] == "offline_fallback"
    assert rec["title"] == "The Last Jammy Dodger" and rec["summary"] and rec["concept"] and rec["logline"]
    assert rec["script"]["title"] == rec["title"] and rec["script_text"] and rec["script_fingerprint"] and rec["semantic_fingerprint"]
    assert len(rec["characters"]) == 6 and len(rec["scenes"]) == 17
    assert rec["scenes"][0]["start"] is not None and rec["scenes"][0]["lines"]
    assert rec["caption"] and rec["hashtags"] and rec["publish_text"].startswith(rec["caption"])
    assert rec["buffer_post_id"] is None and rec["published_at"] is None and rec["error"] is None
    assert rec["originality"] and rec["audio"]["limiter"] is True and rec["qa"]["passed"] is True
    assert rec["render"]["attempts"] == 1
    # The story's narrator is assigned the configured ElevenLabs voice even when the
    # local fake TTS (no ELEVENLABS_API_KEY) actually speaks through Edge.
    assert rec["tts"]["voices"]["you"] == "Cx1u6YPIa1SPiAbYj3gJ"
    assert rec["tts"]["narrator_provider"] == "edge" and rec["tts"]["providers"] == ["edge"]
    assert rec["artifacts"]["video"] == f"out/{SLOT}/final.mp4" and rec["artifacts"]["srt"] and rec["artifacts"]["count"] == 9
    slot = history.slots[SLOT]
    assert slot["status"] == "prepared" and slot["video_id"] == rec["video_id"] and slot["attempts"] == 1
    assert slot["scheduled_for_utc"] == "2026-06-01T11:00:00+00:00"
    assert slot["planned_due_at_utc"] == "2026-06-01T11:00:00+00:00"
    assert history.data["runs"][-1]["run_id"] == summary["run_id"] and history.data["runs"][-1]["publish"] is False
    assert Path(summary["log_path"]).exists()


def test_second_run_is_idempotent_and_never_duplicates(seeded_config, fakes):
    cfg = seeded_config
    first = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert len(first["processed"]) == 1
    second = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(minute=55))
    assert second["processed"] == [] and second["failed"] == []
    assert len(fakes.render_calls) == 1 and len(fakes.mix_calls) == 1
    history = HistoryStore(cfg.state_dir / "history.json")
    assert len(history.videos) == 1 and history.slots[SLOT]["status"] == "prepared"
    assert len(history.data["runs"]) == 2


def test_nothing_due_when_slot_is_far_away(seeded_config, fakes):
    cfg = seeded_config
    summary = run_due(cfg, _logger(), publish=False, allow_offline=True, now=datetime(2026, 6, 1, 18, 0, tzinfo=UTC))  # 21:00 local, next slot 04:00 local = 7h away (lead 6h -> opens in 1h)
    assert summary["processed"] == [] and summary["failed"] == [] and fakes.render_calls == []
    assert all(s["slot_id"] not in (SLOT, "2026-06-02-0400") for s in summary["processed"])
    assert summary["evaluation"]["due"] == []
    assert any(u["slot_id"] == "2026-06-02-0400" for u in summary["evaluation"]["upcoming"])


def test_skip_idle_does_not_record_empty_runs_but_records_real_work(seeded_config, fakes):
    cfg = seeded_config
    hist_path = cfg.state_dir / "history.json"
    before = len(HistoryStore(hist_path).data["runs"])
    busy = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW, skip_idle=True)
    assert len(busy["processed"]) == 1
    assert len(HistoryStore(hist_path).data["runs"]) == before + 1
    idle = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(minute=55), skip_idle=True)
    assert idle["processed"] == [] and idle["failed"] == []
    assert len(HistoryStore(hist_path).data["runs"]) == before + 1, "idle poll must not churn history"


def test_prepare_slot_is_idempotent_and_respects_user_choice(seeded_config, fakes):
    cfg = seeded_config
    res = prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=True, now=NOW)
    assert res["status"] == "prepared" and res["mode"] == "dry_run"
    again = prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=True, now=NOW)
    assert again["status"] == "skipped" and again["reason"] == "already prepared (dry run)"
    assert len(fakes.render_calls) == 1
    history = HistoryStore(cfg.state_dir / "history.json")
    assert len(history.videos) == 1
    run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert len(fakes.render_calls) == 1, "run-due must skip a slot prepared by hand"


def test_prepare_defaults_to_next_upcoming_slot(seeded_config, fakes):
    cfg = seeded_config
    res = prepare_slot(cfg, _logger(), slot_id=None, allow_offline=True, now=datetime(2026, 6, 1, 5, 0, tzinfo=UTC))  # 08:00 local; 14:00 slot is due
    assert res["slot_id"] == SLOT


# ----------------------------------------------------------- QC failure paths
def test_qc_failure_never_publishes_and_retries_then_succeeds(seeded_config, fakes):
    cfg = seeded_config
    fakes.qc_failures = 1  # first render attempt fails QC, second passes
    summary = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW)
    assert summary["ok"] is True
    assert len(fakes.render_calls) == 2 and len(fakes.qc_calls) == 2
    assert len(fakes.buffer_calls) == 1, "Buffer is only called after QC passes"
    res = summary["processed"][0]
    assert res["status"] == "scheduled"
    history = HistoryStore(cfg.state_dir / "history.json")
    rec = history.videos[-1]
    assert rec["status"] == "scheduled" and rec["render"]["attempts"] == 2 and len(rec["render"]["history"]) == 2
    assert [e["name"] for e in rec["qa"]["errors"]] == []


def test_persistent_qc_failure_records_failed_video_and_blocks_publish(make_config, fakes, monkeypatch):
    cfg = make_config()
    fakes.qc_failures = 10
    with pytest.raises(PipelineError) as exc:
        prepare_slot(cfg, _logger(), slot_id=SLOT, publish=True, allow_offline=True, now=NOW)
    assert "qc_failed" in str(exc.value)
    assert len(fakes.render_calls) == 2, "render.max_attempts = 2"
    assert fakes.buffer_calls == []
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.verify() == []
    failed = history.videos[-1]
    assert failed["status"] == "failed" and failed["error_stage"] == "qc:2" and "qc_failed" in failed["error"]
    assert failed["qa"]["passed"] is False and failed["title"] == "The Last Jammy Dodger"
    assert failed["video_path"].endswith("final.mp4")
    slot = history.slots[SLOT]
    assert slot["status"] == "failed" and slot["error_stage"] == "qc:2" and "qc_failed" in slot["error"]
    status = history.summary()["by_status"]
    assert status == {"failed": 1}


def test_render_crash_twice_is_recorded_and_retry_budget_exhausts(make_config, fakes):
    cfg = make_config()
    fakes.render_failures = 5
    with pytest.raises(PipelineError):
        prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=True, now=NOW)
    assert len(fakes.render_calls) == 2 and fakes.qc_calls == []
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.videos[-1]["status"] == "failed" and history.videos[-1]["error_stage"] == "render:2"
    assert history.slots[SLOT]["status"] == "failed"
    assert "render_failed" in history.slots[SLOT]["error"]


def test_run_slot_retry_after_failed_attempt_succeeds_on_next_hour(make_config, fakes):
    cfg = make_config()
    store = HistoryStore(cfg.state_dir / "history.json")
    store.data["created_at"] = "2026-05-01T00:00:00Z"
    store.save()
    # First hourly run: QC never passes for this attempt window? Simulate by failing both renders only once.
    fakes.render_failures = 2  # both render attempts crash -> slot failed with attempts=1
    first = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert first["ok"] is False and first["failed"][0]["slot_id"] == SLOT
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.slots[SLOT]["status"] == "failed" and history.slots[SLOT]["attempts"] == 1
    assert len(history.videos) == 1 and history.videos[0]["status"] == "failed"

    # Next hourly run picks the failed slot up again (attempts 1 < max 2) and this time it renders.
    second = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(hour=8, minute=7))
    assert second["ok"] is True
    assert [p["slot_id"] for p in second["processed"]] == [SLOT]
    assert second["processed"][0]["status"] == "prepared"
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.verify() == []
    assert [v["status"] for v in history.videos] == ["failed", "prepared"]
    assert history.slots[SLOT]["attempts"] == 2 and history.slots[SLOT]["status"] == "prepared"
    assert history.active_video_for_slot(SLOT)["status"] == "prepared"
    assert history.videos[0]["video_id"] != history.videos[1]["video_id"]

    # Third run: the slot is satisfied.
    third = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(hour=9, minute=7))
    assert third["processed"] == [] and len(fakes.buffer_calls) == 0


def test_slot_failed_twice_is_not_retried_again(make_config, fakes):
    cfg = make_config()
    store = HistoryStore(cfg.state_dir / "history.json")
    store.data["created_at"] = "2026-05-01T00:00:00Z"
    store.save()
    fakes.render_failures = 100
    r1 = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    r2 = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(hour=8, minute=7))
    assert r1["ok"] is False and r2["ok"] is False
    renders_after_two = len(fakes.render_calls)
    assert renders_after_two == 4
    r3 = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW.replace(hour=9, minute=7))
    assert r3["processed"] == [] and r3["failed"] == [] and len(fakes.render_calls) == renders_after_two
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.slots[SLOT]["attempts"] == 2
    assert any("max attempts reached" in d["reason"] for d in r3["evaluation"]["done"])
    assert history.slots[SLOT]["status"] == "failed"


def test_offline_disabled_without_gemini_key_fails_before_any_spend(make_config, fakes, clean_env):
    cfg = make_config()
    with pytest.raises(PipelineError) as exc:
        prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=False, now=NOW)
    assert "story_generation_failed" in str(exc.value) and "GEMINI_API_KEY" in str(exc.value)
    assert fakes.synth_calls == [] and fakes.render_calls == []
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.videos == [] and history.slots[SLOT]["status"] == "failed"
    assert any(r["stage"] == "story" for r in history.rejected)


# --------------------------------------------------------------- publish paths
def test_fresh_production_publishes_to_buffer_and_records_ids(seeded_config, fakes):
    cfg = seeded_config
    summary = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW)
    assert summary["ok"] is True
    res = summary["processed"][0]
    assert res["status"] == "scheduled" and res["mode"] == "publish" and res["publish"] is True
    assert res["buffer_post_id"] == "post_abc123" and res["buffer_verified"] is True
    assert res["title"] == "The Last Jammy Dodger"
    assert len(fakes.buffer_calls) == 1
    call = fakes.buffer_calls[0]
    assert call["file"].replace("\\", "/").endswith(f"out/{SLOT}/final.mp4") and call["exists"]
    assert call["due_at"] == "2026-06-01T11:00:00+00:00", "exact slot time in UTC"
    history = HistoryStore(cfg.state_dir / "history.json")
    rec = history.videos[-1]
    assert rec["status"] == "scheduled"
    assert rec["buffer_post_id"] == "post_abc123" and rec["buffer_asset_id"] == "asset_xyz"
    assert rec["buffer_channel_id"] == "ch_tiktok" and rec["buffer_due_at_utc"] == "2026-06-01T11:00:00.000Z"
    assert rec["buffer_verified"] is True and rec["buffer_post"]["id"] == "post_abc123"
    assert rec["publish_error"] is None and rec["published_at"] is None
    slot = history.slots[SLOT]
    assert slot["status"] == "scheduled" and slot["buffer_post_id"] == "post_abc123" and slot["publish_due_at_utc"] == "2026-06-01T11:00:00.000Z"
    assert (cfg.work_dir / SLOT / "buffer-result.json").exists()
    assert history.verify() == []

    # Re-running never schedules the same slot twice.
    again = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW.replace(hour=8, minute=7))
    assert again["processed"] == [] and len(fakes.buffer_calls) == 1


def test_prepared_dry_run_video_can_be_published_later_without_re_render(seeded_config, fakes):
    cfg = seeded_config
    dry = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert dry["processed"][0]["status"] == "prepared"
    assert len(fakes.render_calls) == 1

    live = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW.replace(hour=8, minute=7))
    assert live["ok"] is True
    res = live["processed"][0]
    assert res["status"] == "scheduled" and res["mode"] == "publish_prepared"
    assert len(fakes.render_calls) == 1 and len(fakes.mix_calls) == 1, "no re-render"
    assert len(fakes.buffer_calls) == 1
    assert fakes.buffer_calls[0]["due_at"] == "2026-06-01T11:00:00+00:00"
    assert fakes.buffer_calls[0]["sha256"] == sha256_file(cfg.out_dir / SLOT / "final.mp4")
    history = HistoryStore(cfg.state_dir / "history.json")
    assert len(history.videos) == 1
    rec = history.videos[0]
    assert rec["status"] == "scheduled" and rec["buffer_post_id"] == "post_abc123" and rec["buffer_verified"] is True
    assert history.slots[SLOT]["status"] == "scheduled"


def test_prepared_video_is_not_published_if_tampered(make_config, fakes):
    cfg = make_config()
    store = HistoryStore(cfg.state_dir / "history.json")
    store.data["created_at"] = "2026-05-01T00:00:00Z"
    store.save()
    prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=True, now=NOW)
    (cfg.out_dir / SLOT / "final.mp4").write_bytes(b"tampered bytes")
    with pytest.raises(PipelineError) as exc:
        prepare_slot(cfg, _logger(), slot_id=SLOT, publish=True, allow_offline=True, now=NOW.replace(hour=8))
    assert "no longer matches its recorded hash" in str(exc.value)
    assert fakes.buffer_calls == []


def test_publish_in_late_window_uses_now_plus_offset(seeded_config, fakes):
    cfg = seeded_config
    late_now = datetime(2026, 6, 1, 10, 57, 30, tzinfo=UTC)  # 13:57:30 local, 2.5 min before slot
    summary = run_due(cfg, _logger(), publish=True, allow_offline=True, now=late_now)
    assert summary["ok"] is True
    assert fakes.buffer_calls[0]["due_at"] == "2026-06-01T11:02:00+00:00", "late catch-up: rounded-up now + offset"
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.videos[0]["buffer_due_at_utc"] == "2026-06-01T11:02:00.000Z"


def test_buffer_failure_marks_slot_failed_but_keeps_the_prepared_video(seeded_config, fakes):
    cfg = seeded_config
    fakes.buffer_error = BufferAuthError("Buffer API rejected the API key", status_code=401)
    with pytest.raises(PublishBlockedError) as exc:
        prepare_slot(cfg, _logger(), slot_id=SLOT, publish=True, allow_offline=True, now=NOW)
    assert "Buffer scheduling failed" in str(exc.value)
    history = HistoryStore(cfg.state_dir / "history.json")
    # The rendered video stays in history as prepared (nothing is lost); the slot records the failure.
    rec = history.videos[-1]
    assert rec["status"] == "prepared" and "publish_error" in rec and "BufferAuthError" in rec["publish_error"]
    slot = history.slots[SLOT]
    assert slot["status"] == "failed" and slot["error_stage"] == "publish" and "BufferAuthError" in slot["error"]
    assert slot["attempts"] == 1 and slot["video_id"] == rec["video_id"]

    # Next hour: the prepared video is already in history, so it is published without re-rendering.
    fakes.buffer_error = None
    again = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW.replace(hour=8, minute=7))
    assert again["ok"] is True
    assert again["processed"][0]["mode"] == "publish_prepared" and again["processed"][0]["status"] == "scheduled"
    assert len(fakes.render_calls) == 1
    history = HistoryStore(cfg.state_dir / "history.json")
    assert history.slots[SLOT]["attempts"] == 2 and history.slots[SLOT]["status"] == "scheduled"
    assert history.videos[-1]["status"] == "scheduled" and history.videos[-1]["publish_error"] is None
    assert history.verify() == []


def test_buffer_generic_error_is_reported_without_crashing_run_due(seeded_config, fakes):
    cfg = seeded_config
    fakes.buffer_error = BufferError("Buffer refused to schedule the post: channel disconnected")
    summary = run_due(cfg, _logger(), publish=True, allow_offline=True, now=NOW)
    assert summary["ok"] is False
    assert summary["failed"][0]["slot_id"] == SLOT and "BufferError" in summary["failed"][0]["error"]
    assert summary["processed"] == []


def test_dry_run_never_calls_buffer_even_if_key_present(seeded_config, fakes):
    cfg = seeded_config
    cfg.buffer_api_key = "buf-key-present"
    summary = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert summary["ok"] is True and summary["publish"] is False
    assert fakes.buffer_calls == []


def test_logs_redact_api_keys(seeded_config, fakes, monkeypatch):
    from agent import story_generator as sg

    cfg = seeded_config
    cfg.gemini_api_key = "gm-secret-value-123456"
    cfg.buffer_api_key = "buf-secret-value-654321"

    class _NoNetwork:
        available = False

    monkeypatch.setattr(
        pipeline,
        "generate_story",
        lambda c, videos, logger, **kw: sg.generate_story(c, videos, logger, client=_NoNetwork(), **kw),
    )
    summary = run_due(cfg, _logger(), publish=False, allow_offline=True, now=NOW)
    assert summary["ok"]
    log_text = Path(summary["log_path"]).read_text(encoding="utf-8")
    assert "gm-secret-value-123456" not in log_text and "buf-secret-value-654321" not in log_text
    run_logs = list((cfg.work_dir / "runs").glob("*.log"))
    assert run_logs
    # Logger redacts any secret passed in its fields.
    log = Logger(quiet=True, log_path=cfg.work_dir / "redact.log", secrets=["gm-secret-value-123456"])
    log.info("debug", detail="key=gm-secret-value-123456 should vanish")
    assert "gm-secret-value-123456" not in (cfg.work_dir / "redact.log").read_text(encoding="utf-8")


# --------------------------------------------------------------------- helpers
def test_caption_for_publish_combines_caption_and_hashtags():
    story = {"caption": "Line one.\n\nLine two.", "hashtags": ["#Chibi", "no_hash"]}
    text = caption_for_publish(story)
    assert text == "Line one.\n\nLine two.\n\n#Chibi #no_hash"
    trimmed = caption_for_publish({"caption": "A" * 50, "hashtags": ["#One", "#Two", "#Three"]}, max_chars=64)
    assert len(trimmed) <= 64 and trimmed.startswith("A" * 50) and "#One" in trimmed and "#Three" not in trimmed
    assert caption_for_publish({"caption": "", "hashtags": []}) == ""


def test_sha256_file_matches_hashlib(tmp_path):
    import hashlib

    p = tmp_path / "blob.bin"
    p.write_bytes(b"abc" * 1000)
    assert sha256_file(p) == hashlib.sha256(p.read_bytes()).hexdigest()


def test_render_video_supersamples_then_encodes_premium_master(make_config, monkeypatch, tmp_path):
    cfg = make_config()
    cli = cfg.root / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text("// fake cli", encoding="utf-8")
    calls = {"remotion": [], "ffmpeg": []}

    def fake_run(cmd, timeout=None, cwd=None, env=None):
        cmd = [str(c) for c in cmd]
        if "ChibiVideo" in cmd:
            calls["remotion"].append({"cmd": cmd, "timeout": timeout, "cwd": cwd})
            rendered = Path(cmd[cmd.index("ChibiVideo") + 1])
            rendered.write_bytes(b"x" * 400_000)
        else:
            calls["ffmpeg"].append({"cmd": cmd, "timeout": timeout})
            Path(cmd[-1]).write_bytes(b"x" * 300_000)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(pipeline, "run_command", fake_run)
    work = tmp_path / "work"
    out = work / "final.mp4"
    info = pipeline.render_video(cfg, work, tmp_path / "props.json", out, _logger(), concurrency=3)
    assert out.exists() and info["bytes"] == 300_000 and info["supersample"] == 1.5
    assert not (work / "remotion_render.mp4").exists(), "supersampled intermediate is cleaned up"

    r = calls["remotion"][0]
    cmd = r["cmd"]
    assert "node" in cmd[0].lower() and cmd[1] == str(cli)
    assert cmd[2:6] == ["render", "src/index.ts", "ChibiVideo", str(work / "remotion_render.mp4")]
    assert f"--props={tmp_path / 'props.json'}" in cmd and "--concurrency=3" in cmd
    assert "--codec=h264" in cmd and "--audio-codec=aac" in cmd
    # High-quality intermediate: 1.5x supersample, near-lossless CRF, fast preset, max JPEG quality.
    assert "--scale=1.5" in cmd and "--crf=8" in cmd and "--x264-preset=fast" in cmd
    assert "--audio-bitrate=320K" in cmd and "--jpeg-quality=100" in cmd
    assert "--pixel-format=yuv420p" in cmd and "--color-space=bt709" in cmd
    assert "--gl=swangle" in cmd and "--overwrite" in cmd
    assert r["timeout"] == 7200.0 and r["cwd"] == cfg.root

    # Final delivery master: Lanczos downscale to 1080x1920, slow-preset CRF 14, BT.709, 256K AAC.
    f = calls["ffmpeg"][0]
    fcmd = f["cmd"]
    assert "ffmpeg" in fcmd[0].lower() and fcmd[fcmd.index("-i") + 1] == str(work / "remotion_render.mp4")
    assert f"scale=1080:1920:flags=lanczos" in fcmd
    assert fcmd[fcmd.index("-c:v") + 1] == "libx264"
    assert fcmd[fcmd.index("-preset") + 1] == "slow" and fcmd[fcmd.index("-crf") + 1] == "14"
    assert fcmd[fcmd.index("-pix_fmt") + 1] == "yuv420p"
    assert fcmd[fcmd.index("-c:a") + 1] == "aac" and fcmd[fcmd.index("-b:a") + 1] == "256K"
    assert "+faststart" in fcmd and fcmd[-1] == str(work / "final.finalizing.mp4")
    assert f["timeout"] == 900.0

    # Render failures, too-small files, finalize failures and a missing CLI are hard failures.
    def bad_remotion(cmd, timeout=None, cwd=None, env=None):
        Path(cmd[cmd.index("ChibiVideo") + 1]).write_bytes(b"tiny")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(pipeline, "run_command", bad_remotion)
    with pytest.raises(PipelineError, match="render_failed"):
        pipeline.render_video(cfg, work, tmp_path / "props.json", out, _logger())

    def bad_finalize(cmd, timeout=None, cwd=None, env=None):
        if "ChibiVideo" in cmd:
            Path(cmd[cmd.index("ChibiVideo") + 1]).write_bytes(b"x" * 400_000)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 1, "", "x264 boom")

    monkeypatch.setattr(pipeline, "run_command", bad_finalize)
    with pytest.raises(PipelineError, match="finalize_failed"):
        pipeline.render_video(cfg, work, tmp_path / "props.json", out, _logger())

    monkeypatch.setattr(pipeline, "run_command", lambda *a, **k: subprocess.CompletedProcess([], 1, "", "boom"))
    with pytest.raises(PipelineError, match="render_failed"):
        pipeline.render_video(cfg, work, tmp_path / "props.json", out, _logger())
    cli.unlink()
    with pytest.raises(PipelineError, match="Remotion CLI not found"):
        pipeline.render_video(cfg, work, tmp_path / "props.json", out, _logger())


def test_finalize_video_real_ffmpeg_downscales_and_encodes(make_config, tmp_path):
    """Integration with the real ffmpeg binary (skipped when ffmpeg is unavailable)."""
    import shutil

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    cfg = make_config()
    src = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=162x288:rate=30:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src),
        ],
        capture_output=True,
        timeout=120,
    )
    assert src.exists()
    out = tmp_path / "final.mp4"
    info = pipeline.finalize_video(cfg, src, out, _logger(), supersample=1.5)
    assert out.exists() and info["width"] == 1080 and info["height"] == 1920
    probe = pipeline.run_command(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,pix_fmt", "-of", "csv=p=0", str(out)],
        timeout=60,
    )
    assert probe.returncode == 0
    assert probe.stdout.strip() == "h264,1080,1920,yuv420p"


def test_reconcile_published_marks_sent_posts(make_config, monkeypatch):
    cfg = make_config(buffer_api_key="buf-key", buffer_organization_id="org1")
    history = HistoryStore(cfg.state_dir / "history.json")
    rec = {k: None for k in ("video_id", "created_at", "updated_at", "slot_id", "scheduled_for_local", "scheduled_for_utc", "title", "script", "script_text", "summary", "concept", "characters", "scenes", "caption", "hashtags", "file_hash", "file_size_bytes", "video_path", "status", "script_fingerprint", "semantic_fingerprint", "buffer_post_id")}
    rec.update({"video_id": "v1", "slot_id": "s1", "title": "T", "status": "scheduled", "buffer_post_id": "post_1", "buffer_channel_id": "ch1", "buffer_due_at_utc": "2026-01-01T02:00:00+00:00"})
    history.add_video(rec)
    history.set_slot("s1", status="scheduled", video_id="v1", buffer_post_id="post_1")

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def get_organizations(self):
            return [{"id": "org1"}]

        def verify_post(self, post_id, org_id, channel_id=None):
            assert post_id == "post_1" and org_id == "org1"
            return {"id": "post_1", "status": "sent", "sentAt": "2026-01-01T02:00:04Z"}

    monkeypatch.setattr(pipeline, "BufferClient", FakeClient)
    updated = pipeline.reconcile_published(cfg, history, _logger())
    assert updated == ["v1"]
    reloaded = HistoryStore(cfg.state_dir / "history.json")
    assert reloaded.get_video("v1")["status"] == "published" and reloaded.get_video("v1")["published_at"] == "2026-01-01T02:00:04Z"
    assert reloaded.slots["s1"]["status"] == "published"
    # Nothing left to do the second time.
    assert pipeline.reconcile_published(cfg, reloaded, _logger()) == []
    # Without a key this is a no-op.
    assert pipeline.reconcile_published(make_config(), history, _logger()) == []


def test_prepare_requires_yes_flag_for_real_publish(make_config, fakes):
    from argparse import Namespace

    import agent.cli as cli

    cfg = make_config()
    args = Namespace(publish=True, slot=SLOT, allow_offline=True, now=NOW.isoformat(), no_resume=False, no_ai_review=True, concurrency=None, json=False, yes=False)
    assert cli.cmd_prepare(args, cfg) == 2
    args_ok = Namespace(**{**vars(args), "yes": True})
    # Without a Buffer key the publish path is refused before doing any work.
    assert cli.cmd_prepare(args_ok, cfg) == 2
    assert fakes.render_calls == []


def test_cli_status_and_slots_render(seeded_config, fakes, capsys):
    from argparse import Namespace

    import agent.cli as cli

    cfg = seeded_config
    prepare_slot(cfg, _logger(), slot_id=SLOT, allow_offline=True, now=NOW)
    capsys.readouterr()
    assert cli.cmd_status(Namespace(json=False), cfg) == 0
    out = capsys.readouterr().out
    assert "The Last Jammy Dodger" in out and "Integrity: OK" in out
    assert cli.cmd_status(Namespace(json=True), cfg) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["videos"] == 1 and data["videos"][0]["status"] == "prepared" and data["integrity"] == []
    assert cli.cmd_slots(Namespace(now=NOW.isoformat(), publish=False, json=True), cfg) == 0
    slots = json.loads(capsys.readouterr().out)
    assert any(s["slot_id"] == SLOT for s in slots["done"])
    assert cli.cmd_slots(Namespace(now=NOW.isoformat(), publish=False, json=False), cfg) == 0
    assert "DUE:" in capsys.readouterr().out
