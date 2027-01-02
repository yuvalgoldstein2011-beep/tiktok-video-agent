import json
import math
import struct
import wave
from pathlib import Path

import pytest

from agent.lip_sync import mouth_envelope
from agent.timeline import build_timeline, validate_timeline
from conftest import fake_meta_for


def _write_wav(path: Path, samples: list[float], sr: int = 24000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples)
        wf.writeframes(frames)
    return path


def _tone(dur: float, freq: float = 220.0, amp: float = 0.6, sr: int = 24000) -> list[float]:
    n = int(dur * sr)
    return [amp * math.sin(2 * math.pi * freq * i / sr) for i in range(n)]


def _silence(dur: float, sr: int = 24000) -> list[float]:
    return [0.0] * int(dur * sr)


def test_envelope_follows_real_audio_bursts_and_silence(tmp_path):
    # 0.5 s silence, 0.5 s voice-like tone, 0.5 s silence, 0.5 s tone, 0.5 s silence
    wav = _write_wav(tmp_path / "line.wav", _silence(0.5) + _tone(0.5) + _silence(0.5) + _tone(0.5, freq=300.0) + _silence(0.5))
    env = mouth_envelope(wav, duration=2.5, fps=30)
    assert len(env) == 75
    assert all(0.0 <= v <= 1.0 for v in env)

    def mean(a: int, b: int) -> float:
        return sum(env[a:b]) / (b - a)

    # Frame 15..30 is the first tone; frame 45..60 is the second; frame 0..12 is silence.
    assert mean(15, 30) > 5 * mean(0, 12)
    assert mean(45, 60) > 5 * mean(0, 12)
    assert max(env[0:13]) < 0.1
    assert min(env[17:28]) > 0.1
    assert max(env[18:27]) > 0.5
    # The gap between the two tones closes the mouth again (release decays).
    assert env[40] < env[29]
    # Values are rounded to 3 decimals and final silence settles near zero.
    assert all(round(v, 3) == v for v in env)
    assert env[-1] < 0.15


def test_envelope_length_respects_duration_and_is_bounded(tmp_path):
    wav = _write_wav(tmp_path / "long.wav", _tone(1.0) + _tone(1.0, freq=260.0))
    env = mouth_envelope(wav, duration=1.0, fps=30)
    assert len(env) == 30
    full = mouth_envelope(wav, duration=None, fps=30)
    assert len(full) == 60
    assert len(mouth_envelope(wav, duration=2.0, fps=24)) == 48


def test_envelope_returns_empty_for_missing_silent_or_invalid_audio(tmp_path):
    assert mouth_envelope(tmp_path / "nope.wav") == []
    silent = _write_wav(tmp_path / "silent.wav", _silence(1.0))
    assert mouth_envelope(silent, duration=1.0) == []
    junk = tmp_path / "junk.wav"
    junk.write_bytes(b"not a wav file at all")
    assert mouth_envelope(junk, duration=1.0) == []
    tiny = _write_wav(tmp_path / "tiny.wav", _tone(0.01))
    assert mouth_envelope(tiny, duration=0.01) == []


def test_envelope_reads_stereo_and_8bit(tmp_path):
    sr = 16000
    mono = _silence(0.4) + _tone(0.4, sr=sr) + _silence(0.4)
    stereo = [v for s in mono for v in (s, s)]
    stereo_path = tmp_path / "stereo.wav"
    with wave.open(str(stereo_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"".join(struct.pack("<h", int(s * 32767)) for s in stereo))
    env = mouth_envelope(stereo_path, duration=1.2, fps=30)
    assert len(env) == 36 and max(env) > 0.5

    eight = tmp_path / "8bit.wav"
    with wave.open(str(eight), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)
        wf.setframerate(sr)
        wf.writeframes(bytes(int(128 + s * 120) for s in mono))
    env8 = mouth_envelope(eight, duration=1.2, fps=30)
    assert len(env8) == 36 and max(env8) > 0.5


def test_timeline_embeds_mouth_envelope_from_each_line_wav(normalized_story, tmp_path, make_config):
    cfg = make_config()
    meta = fake_meta_for(normalized_story, tmp_path)
    for i, (key, entry) in enumerate(meta.items()):
        # Distinct audio per line, exactly as long as the line so the layout contract is unchanged.
        sr = 24000
        d = float(entry["duration"])
        n = int(round(d * sr))
        if i % 2 == 0:
            raw = _silence(d * 0.15, sr) + _tone(d * 0.35, sr=sr) + _silence(d * 0.15, sr) + _tone(d * 0.35, freq=330.0, sr=sr)
        else:
            raw = _tone(d * 0.45, freq=180.0, sr=sr) + _silence(d * 0.1, sr) + _tone(d * 0.45, freq=260.0, sr=sr)
        samples = (raw + _silence(d, sr))[:n]
        _write_wav(Path(entry["file"]), samples, sr=sr)
    tl = build_timeline(normalized_story, meta, cfg)
    lines = [ln for sc in tl["scenes"] for ln in sc["lines"]]
    assert lines, "story has dialogue"
    for ln in lines:
        assert "mouth" in ln, f"{ln['key']} should carry a measured mouth envelope"
        env = ln["mouth"]
        assert 0 < len(env) <= ln["endFrame"] - ln["startFrame"]
        assert all(isinstance(v, (int, float)) and 0.0 <= v <= 1.0 for v in env)
        assert max(env) > 0.2, "spoken line envelope must open the mouth"
    # The envelopes come from the audio, so different audio gives a different curve.
    assert lines[0]["mouth"] != lines[1]["mouth"]
    assert validate_timeline(tl, cfg) == []
    # Render-scale travels with the timeline so the composition renders supersampled.
    assert tl["renderScale"] == pytest.approx(float(cfg.get("render.supersample", 1.0)))


def test_timeline_without_line_wavs_has_no_envelope_and_falls_back(fake_timeline, make_config):
    # The standard fake meta points at files that do not exist: words drive the mouth instead.
    for sc in fake_timeline["scenes"]:
        for ln in sc["lines"]:
            assert "mouth" not in ln


def test_validate_timeline_rejects_bad_mouth_envelopes(fake_timeline, make_config):
    import copy

    cfg = make_config()
    bad = copy.deepcopy(fake_timeline)
    bad["scenes"][0]["lines"][0]["mouth"] = [0.2, 3.5]
    assert any("mouth envelope" in p for p in validate_timeline(bad, cfg))

    bad2 = copy.deepcopy(fake_timeline)
    bad2["scenes"][0]["lines"][0]["mouth"] = "loud"
    assert any("mouth envelope" in p for p in validate_timeline(bad2, cfg))

    bad3 = copy.deepcopy(fake_timeline)
    ln = bad3["scenes"][0]["lines"][0]
    ln["mouth"] = [0.1] * (ln["endFrame"] - ln["startFrame"] + 10)
    assert any("too long" in p for p in validate_timeline(bad3, cfg))


def test_quality_settings_prioritise_quality_over_speed(settings):
    sched = settings["schedule"]
    render = settings["render"]
    assert sched["lead_minutes"] == 360, "quality renders open 6h before the slot"
    assert render["timeout_seconds"] == 7200
    assert render["max_attempts"] == 2
    assert render["supersample"] >= 1.5
    assert render["intermediate_crf"] <= 10
    assert render["final_crf"] <= 15 and render["final_preset"] == "slow"
    assert render["audio_bitrate"] in ("256K", "320K")
    assert render["finalize_timeout_seconds"] >= 600


def test_workflows_and_package_wire_the_quality_gates(repo_root):
    auto = (repo_root / ".github" / "workflows" / "autonomous.yml").read_text(encoding="utf-8")
    assert "timeout-minutes: 330" in auto, "run job must allow the supersampled render + finalize"
    assert "timeout-minutes: 150" not in auto
    assert "lead_minutes=360" in auto and "slots open 6 h ahead" in auto
    verify = (repo_root / ".github" / "workflows" / "verify-live.yml").read_text(encoding="utf-8")
    assert "timeout-minutes: 330" in verify, "manual end-to-end slot verification fits the quality render too"
    ci = (repo_root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "npm test" in ci, "TS staging/lip-sync tests gate CI"
    pkg = json.loads((repo_root / "package.json").read_text(encoding="utf-8"))
    script = pkg["scripts"]["test"]
    assert script.startswith("node --import tsx --test")
    for name in ("staging.test.ts", "mouth.test.ts", "shots.test.ts"):
        assert name in script
        assert (repo_root / "tests-ts" / name).exists()
    assert "tsx" in pkg["devDependencies"]
