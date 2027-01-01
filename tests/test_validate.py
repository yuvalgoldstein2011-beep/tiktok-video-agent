import json
import shutil
import subprocess

import pytest

from agent.media import MediaError, ffmpeg_bin, parse_loudnorm_json
from agent.validate import (
    check_timeline_coverage,
    make_contact_sheet,
    run_blackdetect,
    run_freezedetect,
    run_volumedetect,
    save_qa,
    validate_video,
)
from agent.logging_utils import Logger

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")


def test_timeline_coverage_all_green_for_built_timeline(fake_timeline, make_config):
    checks, stats = check_timeline_coverage(fake_timeline, make_config())
    failed = [c for c in checks if not c["passed"]]
    assert not failed, failed
    assert stats["scenes"] == len(fake_timeline["scenes"])
    assert stats["captions"] == len(fake_timeline["captions"])
    assert stats["shots"] >= 2 * stats["scenes"]
    assert stats["caption_highlight_cues"] > 0


def test_timeline_coverage_catches_broken_captions_and_duration(fake_timeline, make_config):
    config = make_config()
    broken = json.loads(json.dumps(fake_timeline))
    broken["durationInFrames"] = 30  # 1 second
    for c in broken["captions"]:
        c["start"] *= 0.01
        c["end"] *= 0.01
    broken["captions"] = broken["captions"][:3]
    checks, _ = check_timeline_coverage(broken, config)
    by_name = {c["name"]: c for c in checks}
    assert not by_name["timeline_duration"]["passed"]
    assert not by_name["caption_coverage"]["passed"]
    assert "only 3 caption cues" in by_name["caption_coverage"]["detail"]


def test_timeline_coverage_flags_scene_without_structure(fake_timeline, make_config):
    broken = json.loads(json.dumps(fake_timeline))
    broken["scenes"][0]["cameraShots"] = ["wide"]
    broken["scenes"][1]["lines"][0]["start"] = broken["scenes"][0]["start"] - 1.0
    checks, _ = check_timeline_coverage(broken, make_config())
    by_name = {c["name"]: c for c in checks}
    assert not by_name["scene_structure"]["passed"] and "<2 shots" in by_name["scene_structure"]["detail"]
    assert not by_name["voice_timing_bounds"]["passed"] and "outside scene bounds" in by_name["voice_timing_bounds"]["detail"]


def test_validate_missing_file_fails_cleanly(tmp_path, fake_timeline, make_config):
    report = validate_video(tmp_path / "nope.mp4", fake_timeline, make_config(), Logger(quiet=True), run_ai_review=False)
    assert report["passed"] is False
    assert report["errors"][0]["name"] == "file_exists"
    assert report["ai_review"]["status"] == "skipped"


def test_save_qa_writes_json(tmp_path):
    path = save_qa({"passed": True, "checks": []}, tmp_path / "qa" / "report.json")
    assert json.loads(path.read_text(encoding="utf-8")) == {"passed": True, "checks": []}


def test_parse_loudnorm_json_extracts_last_block():
    stderr = (
        "noise {not json}\n"
        '{\n  "input_i" : "-20.64",\n  "input_tp" : "-2.36",\n  "input_lra" : "1.20",\n  "input_thresh" : "-31.0",\n  "output_i" : "-14.0",\n  "target_offset" : "0.10"\n}\n'
        "[Parsed_loudnorm_0 @ 0000] \n"
        '{\n  "input_i" : "-14.50",\n  "input_tp" : "-3.40",\n  "input_lra" : "2.80",\n  "input_thresh" : "-24.58",\n  "output_i" : "-14.00",\n  "output_tp" : "-1.00",\n  "target_offset" : "0.50"\n}\n'
    )
    parsed = parse_loudnorm_json(stderr)
    assert parsed["input_i"] == -14.5 and parsed["input_tp"] == -3.4 and parsed["input_lra"] == 2.8
    assert parsed["output_i"] == -14.0 and parsed["output_tp"] == -1.0
    with pytest.raises(MediaError):
        parse_loudnorm_json("nothing here")


# ------------------------------------------------------------------ ffmpeg live
def _gen(path, lavfi: str, duration: float, fps: int = 10, audio: str | None = None) -> None:
    # All inputs first, then output options (ffmpeg treats options before an -i as input options).
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", lavfi]
    if audio:
        cmd += ["-f", "lavfi", "-i", audio]
    cmd += ["-t", str(duration), "-r", str(fps), "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


@needs_ffmpeg
def test_blackdetect_and_freezedetect_on_generated_clips(tmp_path):
    black = tmp_path / "black.mp4"
    _gen(black, "color=c=black:s=160x120:r=10", 2.0)
    events = run_blackdetect(black, min_duration=0.3)
    assert events and events[0]["duration"] >= 0.3 and events[0]["start"] <= 0.1

    moving = tmp_path / "moving.mp4"
    _gen(moving, "testsrc2=s=160x120:r=10", 3.0)
    assert run_blackdetect(moving, min_duration=0.3) == []
    assert run_freezedetect(moving, min_duration=0.5) == []

    frozen = tmp_path / "frozen.mp4"
    _gen(frozen, "color=c=red:s=160x120:r=10", 3.0)
    events = run_freezedetect(frozen, min_duration=0.8)
    assert events and events[0]["duration"] >= 0.8


@needs_ffmpeg
def test_volumedetect_on_silence_and_tone(tmp_path):
    silent = tmp_path / "silent.mp4"
    _gen(silent, "color=c=blue:s=160x120:r=10", 1.5, audio="anullsrc=r=48000:cl=stereo")
    vol = run_volumedetect(silent)
    assert vol["mean_volume_db"] is not None and vol["mean_volume_db"] <= -80

    tone = tmp_path / "tone.mp4"
    _gen(tone, "color=c=green:s=160x120:r=10", 1.5, audio="sine=frequency=440:sample_rate=48000")
    vol = run_volumedetect(tone)
    assert vol["mean_volume_db"] is not None and -30 < vol["mean_volume_db"] < 0


@needs_ffmpeg
def test_validate_video_full_gate_on_generated_tone_clip(tmp_path, fake_timeline, make_config):
    clip = tmp_path / "clip.mp4"
    _gen(clip, "testsrc2=s=1080x1920:r=30", 3.0, fps=30, audio="sine=frequency=440:sample_rate=48000")
    report = validate_video(clip, fake_timeline, make_config(), Logger(quiet=True), work_dir=tmp_path, run_ai_review=False)
    by_name = {c["name"]: c for c in report["checks"]}
    assert by_name["resolution"]["passed"] and "1080x1920" in by_name["resolution"]["detail"]
    assert by_name["frame_rate"]["passed"]
    assert by_name["video_codec_h264"]["passed"] and by_name["audio_codec_aac"]["passed"]
    assert by_name["audio_sample_rate"]["passed"]
    assert by_name["full_decode"]["passed"]
    assert by_name["no_unintended_black_frames"]["passed"]
    assert by_name["audio_not_silent"]["passed"]
    # A 3-second test pattern cannot satisfy the 80-90s content contract or timeline duration match.
    assert report["passed"] is False
    assert by_name["duration_contract"]["passed"] is False
    assert by_name["duration_matches_timeline"]["passed"] is False
    assert by_name["pixel_format_yuv420p"]["passed"] is True
    assert "loudness" in report["metrics"] and report["metrics"]["loudness"]["lufs"] is not None

    sheet = make_contact_sheet(clip, tmp_path / "sheet.png", every_seconds=1.0, cols=3, rows=1)
    assert sheet is not None and sheet.stat().st_size > 1000
