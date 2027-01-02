"""Tests for the ElevenLabs narrator path, Edge fallback and TTS provider cache separation.

No test touches the real network or ffmpeg: the ElevenLabs HTTP client is driven with a
fake session, and the TTS module's ffmpeg/probe helpers and Edge synthesis are monkeypatched.
"""
from __future__ import annotations

import base64
import copy
import json
from pathlib import Path

import pytest

from agent import tts
from agent.characters import CHARACTER_VOICES
from agent.elevenlabs_client import (
    ElevenLabsAuthError,
    ElevenLabsClient,
    ElevenLabsError,
    ElevenLabsFatalError,
    alignment_to_words,
)
from agent.logging_utils import Logger
from agent.story_schema import normalize_story

NARRATOR_VOICE = "Cx1u6YPIa1SPiAbYj3gJ"


# --------------------------------------------------------------------- fakes
class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text if text else (json.dumps(json_data) if json_data is not None else "")

    def json(self):
        if self._json is None:
            raise ValueError("no json body")
        return self._json


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers or {}, "json": json, "timeout": timeout})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def audio_b64(size: int = 2400) -> str:
    return base64.b64encode(b"ID3" + b"\x11" * size).decode("ascii")


def alignment_for(text: str) -> dict:
    chars, starts, ends = [], [], []
    t = 0.0
    for ch in text:
        chars.append(ch)
        starts.append(round(t, 4))
        t += 0.05
        ends.append(round(t, 4))
    return {"characters": chars, "character_start_times_seconds": starts, "character_end_times_seconds": ends}


def ok_response(text: str = "Hello there", *, normalized_only: bool = False) -> FakeResponse:
    body = {"audio_base64": audio_b64(), "alignment": None if normalized_only else alignment_for(text)}
    if normalized_only:
        body["normalized_alignment"] = alignment_for(text)
    return FakeResponse(200, body)


# ------------------------------------------------------------- client tests
def test_client_posts_expected_request_and_parses_alignment():
    session = FakeSession([ok_response("Hi there")])
    client = ElevenLabsClient("test-key", model_id="eleven_multilingual_v2", voice_settings={"stability": 0.55}, session=session)
    audio, words = client.synthesize_with_timestamps("Hi there", NARRATOR_VOICE, speed=1.06)
    assert audio.startswith(b"ID3") and len(audio) > 2000
    assert [w["text"] for w in words] == ["Hi", "there"]
    assert words[0]["start"] == 0.0 and words[0]["duration"] == pytest.approx(0.1, abs=0.01)
    call = session.calls[0]
    assert call["url"] == f"https://api.elevenlabs.io/v1/text-to-speech/{NARRATOR_VOICE}/with-timestamps?output_format=mp3_44100_128"
    assert call["headers"]["xi-api-key"] == "test-key"
    assert "test-key" not in call["url"]
    assert call["json"]["text"] == "Hi there"
    assert call["json"]["model_id"] == "eleven_multilingual_v2"
    assert call["json"]["voice_settings"]["stability"] == 0.55
    assert call["json"]["voice_settings"]["speed"] == pytest.approx(1.06, abs=0.001)
    assert call["timeout"] == 60.0


def test_client_clamps_speed_to_supported_range():
    session = FakeSession([ok_response(), ok_response()])
    client = ElevenLabsClient("k", session=session)
    client.synthesize_with_timestamps("Hi", "v" * 20, speed=3.5)
    client.synthesize_with_timestamps("Hi", "v" * 20, speed=0.1)
    assert session.calls[0]["json"]["voice_settings"]["speed"] == 1.2
    assert session.calls[1]["json"]["voice_settings"]["speed"] == 0.7


def test_client_uses_normalized_alignment_when_alignment_missing():
    session = FakeSession([ok_response("One two", normalized_only=True)])
    client = ElevenLabsClient("k", session=session)
    _, words = client.synthesize_with_timestamps("One two", "v" * 20)
    assert [w["text"] for w in words] == ["One", "two"]


@pytest.mark.parametrize(
    "status,exc,retryable",
    [
        (401, ElevenLabsAuthError, False),
        (403, ElevenLabsAuthError, False),
        (404, ElevenLabsFatalError, False),
        (422, ElevenLabsFatalError, False),
        (429, ElevenLabsError, True),
        (500, ElevenLabsError, True),
    ],
)
def test_client_maps_http_errors(status, exc, retryable):
    session = FakeSession([FakeResponse(status, text='{"detail": "nope"}')])
    client = ElevenLabsClient("k", session=session)
    with pytest.raises(exc) as info:
        client.synthesize_with_timestamps("Hi", "v" * 20)
    assert isinstance(info.value, ElevenLabsError)
    assert isinstance(info.value, ElevenLabsFatalError) is (not retryable or status in (401, 403, 404, 422))
    assert f"HTTP {status}" in str(info.value)


def test_client_wraps_network_and_body_errors():
    client = ElevenLabsClient("k", session=FakeSession([ConnectionError("boom")]))
    with pytest.raises(ElevenLabsError) as info:
        client.synthesize_with_timestamps("Hi", "v" * 20)
    assert not isinstance(info.value, ElevenLabsFatalError)
    assert "network error" in str(info.value)

    for body in ({}, {"audio_base64": "!!!not-base64!!!"}, {"audio_base64": base64.b64encode(b"x").decode()}):
        client = ElevenLabsClient("k", session=FakeSession([FakeResponse(200, body)]))
        with pytest.raises(ElevenLabsError):
            client.synthesize_with_timestamps("Hi", "v" * 20)

    client = ElevenLabsClient("k", session=FakeSession([FakeResponse(200, None, text="not json")]))
    with pytest.raises(ElevenLabsError):
        client.synthesize_with_timestamps("Hi", "v" * 20)


def test_client_requires_api_key_and_voice():
    assert not ElevenLabsClient("").available
    with pytest.raises(ElevenLabsAuthError):
        ElevenLabsClient("").synthesize_with_timestamps("Hi", "v" * 20)
    with pytest.raises(ElevenLabsFatalError):
        ElevenLabsClient("k", session=FakeSession([])).synthesize_with_timestamps("Hi", "  ")


def test_client_synthesize_to_file_writes_audio(tmp_path):
    client = ElevenLabsClient("k", session=FakeSession([ok_response("Save me")]))
    out = tmp_path / "lines" / "line.mp3"
    words = client.synthesize_to_file("Save me", "v" * 20, 1.0, out)
    assert out.exists() and out.read_bytes().startswith(b"ID3")
    assert not out.with_suffix(".part").exists()
    assert [w["text"] for w in words] == ["Save", "me"]


def test_alignment_to_words_handles_punctuation_and_missing_data():
    align = {
        "characters": list("Hi, you're ok!"),
        "character_start_times_seconds": [i * 0.1 for i in range(14)],
        "character_end_times_seconds": [(i + 1) * 0.1 for i in range(14)],
    }
    words = alignment_to_words(align)
    assert [w["text"] for w in words] == ["Hi", "you're", "ok"]
    assert words[0]["start"] == 0.0 and words[1]["start"] == pytest.approx(0.4, abs=0.02)
    assert alignment_to_words(None) == []
    assert alignment_to_words({"characters": [], "character_start_times_seconds": [], "character_end_times_seconds": []}) == []
    assert alignment_to_words({"characters": ["a"], "character_start_times_seconds": ["x"], "character_end_times_seconds": [1]}) == []


def test_alignment_to_words_never_overlaps_word_end_with_punctuation():
    align = {"characters": ["a", "b", " ", "c"], "character_start_times_seconds": [0.0, 0.1, 0.2, 0.3], "character_end_times_seconds": [0.1, 0.2, 0.3, 0.5]}
    words = alignment_to_words(align)
    assert [w["text"] for w in words] == ["ab", "c"]
    assert words[0]["start"] == 0.0 and words[0]["duration"] == pytest.approx(0.2)
    assert words[1]["start"] == 0.3 and words[1]["duration"] == pytest.approx(0.2)


def test_rate_helpers():
    assert tts.bump_rate("+6%", 1) == "+7%"
    assert tts.bump_rate("-4%", 2) == "-2%"
    assert tts.bump_rate("garbage", 1) == "+6%"
    assert tts.rate_to_speed("+6%") == 1.06
    assert tts.rate_to_speed("+60%") == 1.2
    assert tts.rate_to_speed("-50%") == 0.7
    assert tts.rate_to_speed("garbage") == 1.06


# ---------------------------------------------------------- TTS provider fakes
class FakeElevenLabs:
    def __init__(self, *, fail=None, fail_times: int = 0):
        self.calls = []
        self.fail = fail
        self.fail_times = fail_times

    def synthesize_to_file(self, text, voice, speed, out_mp3):
        self.calls.append({"text": text, "voice": voice, "speed": speed})
        if self.fail is not None and (self.fail_times <= 0 or len(self.calls) <= self.fail_times):
            raise self.fail
        out = Path(out_mp3)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"ID3" + b"\x00" * 2400)
        toks = [t for t in text.split() if t]
        return [{"text": toks[0], "start": 0.10, "duration": 0.30}] if toks else []


@pytest.fixture
def tts_env(monkeypatch, tmp_path):
    """Patch ffmpeg, duration probing and Edge synthesis; return recorded Edge calls."""
    edge_calls = []

    async def fake_synth_async(text, voice, rate, out_mp3):
        edge_calls.append({"text": text, "voice": voice, "rate": rate})
        out = Path(out_mp3)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"ID3" + b"\x01" * 2400)
        toks = [t for t in text.split() if t]
        return [{"text": toks[0], "start": 0.12, "duration": 0.28}] if toks else []

    def fake_run_ffmpeg(cmd, timeout=None):
        Path(cmd[-1]).write_bytes(b"RIFF" + b"\x00" * 1000)

    def fake_probe(path):
        return 2.0 if Path(path).suffix.lower() == ".mp3" else 1.8

    async def no_sleep(_):
        return None

    monkeypatch.setattr(tts, "_synth_async", fake_synth_async)
    monkeypatch.setattr(tts, "run_ffmpeg", fake_run_ffmpeg)
    monkeypatch.setattr(tts, "probe_duration", fake_probe)
    monkeypatch.setattr(tts.asyncio, "sleep", no_sleep)
    return {"edge_calls": edge_calls}


def _story(make_config):
    from agent.story_bank import offline_story_candidates

    cfg = make_config()
    raw = copy.deepcopy(offline_story_candidates()[0])
    return cfg, normalize_story(raw, cfg.settings, source="offline_fallback")


def _narrator_texts(story):
    return [line["text"] for scene in story["scenes"] for line in scene["lines"] if line["speaker"] == "you"]


def test_narrator_uses_elevenlabs_and_characters_use_edge(make_config, tts_env, tmp_path):
    cfg, story = _story(make_config)
    cfg = make_config(elevenlabs_api_key="test-key")
    fake_el = FakeElevenLabs()
    meta = tts.synthesize_story(story, tmp_path, cfg, Logger(quiet=True), elevenlabs_client=fake_el)

    narrator_lines = _narrator_texts(story)
    assert len(narrator_lines) >= 2
    # Concurrency means completion order can vary; every narrator line must be sent once.
    assert sorted(c["text"] for c in fake_el.calls) == sorted(narrator_lines)
    assert all(c["voice"] == NARRATOR_VOICE for c in fake_el.calls)
    assert all(c["speed"] == pytest.approx(1.06, abs=0.001) for c in fake_el.calls)

    by_text = {m["text"]: m for m in meta.values()}
    for text in narrator_lines:
        assert by_text[text]["provider"] == "elevenlabs"
        assert by_text[text]["model"] == "eleven_multilingual_v2"
        assert by_text[text]["voice"] == NARRATOR_VOICE
        assert by_text[text]["speaker"] == "you"
    for m in meta.values():
        if m["speaker"] == "you":
            continue
        assert m["provider"] == "edge" and m["model"] == ""
        assert m["voice"] in CHARACTER_VOICES
    edge_voices = {c["voice"] for c in tts_env["edge_calls"]}
    assert NARRATOR_VOICE not in edge_voices
    assert "en-GB-RyanNeural" not in edge_voices, "reserved narrator fallback must not voice other characters"
    assert len(tts_env["edge_calls"]) == len(meta) - len(narrator_lines)

    on_disk = json.loads((tmp_path / "audio" / "line_meta.json").read_text(encoding="utf-8"))
    assert on_disk[next(iter(on_disk))]["provider"] in ("edge", "elevenlabs")
    # The trimmed WAV + sidecar exist for every line.
    for m in meta.values():
        assert Path(m["file"]).exists()
        assert Path(m["file"]).with_suffix(".json").exists()


def test_elevenlabs_fatal_error_trips_breaker_and_falls_back_per_line(make_config, tts_env, tmp_path):
    cfg, story = _story(make_config)
    cfg = make_config(elevenlabs_api_key="bad-key", overrides={"tts.concurrency": 1, "tts.max_retries": 1})
    fake_el = FakeElevenLabs(fail=ElevenLabsAuthError("ElevenLabs HTTP 401: invalid key"))
    meta = tts.synthesize_story(story, tmp_path, cfg, Logger(quiet=True), elevenlabs_client=fake_el)

    assert len(fake_el.calls) == 1, "a fatal error must stop further ElevenLabs calls in the batch"
    narrator_lines = _narrator_texts(story)
    by_text = {m["text"]: m for m in meta.values()}
    for text in narrator_lines:
        m = by_text[text]
        assert m["provider"] == "edge"
        assert m["voice"] == "en-GB-RyanNeural"
        assert m["rate"] == "+6%"
    edge_narrator_calls = [c for c in tts_env["edge_calls"] if c["voice"] == "en-GB-RyanNeural"]
    assert sorted(c["text"] for c in edge_narrator_calls) == sorted(narrator_lines)


def test_elevenlabs_transient_error_retries_then_falls_back(make_config, tts_env, tmp_path):
    cfg, story = _story(make_config)
    cfg = make_config(elevenlabs_api_key="test-key", overrides={"tts.concurrency": 1, "tts.max_retries": 2})
    fake_el = FakeElevenLabs(fail=ElevenLabsError("ElevenLabs HTTP 503: busy"))
    meta = tts.synthesize_story(story, tmp_path, cfg, Logger(quiet=True), elevenlabs_client=fake_el)

    narrator_lines = _narrator_texts(story)
    # Every narrator line exhausts its retry budget then falls back to Edge; the breaker
    # is NOT tripped because the error is retryable.
    assert len(fake_el.calls) == len(narrator_lines) * 2
    by_text = {m["text"]: m for m in meta.values()}
    for text in narrator_lines:
        assert by_text[text]["provider"] == "edge"
        assert by_text[text]["voice"] == "en-GB-RyanNeural"


def test_elevenlabs_optional_per_line_fallback(make_config, tts_env, tmp_path):
    cfg, story = _story(make_config)
    cfg = make_config(elevenlabs_api_key="test-key", overrides={"tts.concurrency": 1, "tts.max_retries": 2})
    fake_el = FakeElevenLabs(fail=ElevenLabsError("ElevenLabs HTTP 503: one-off"), fail_times=2)
    meta = tts.synthesize_story(story, tmp_path, cfg, Logger(quiet=True), elevenlabs_client=fake_el)

    narrator_lines = _narrator_texts(story)
    by_text = {m["text"]: m for m in meta.values()}
    # First line failed both attempts -> Edge; the client recovers for the rest.
    assert by_text[narrator_lines[0]]["provider"] == "edge"
    assert by_text[narrator_lines[1]]["provider"] == "elevenlabs"
    assert len(fake_el.calls) == 2 + (len(narrator_lines) - 1)


def test_cache_keys_separate_elevenlabs_and_edge_without_retry_waste(make_config, tts_env, tmp_path):
    story_cfg, story = _story(make_config)
    work = tmp_path / "work"

    # 1) With ElevenLabs: narrator lines cached under the ElevenLabs provider key.
    cfg_el = make_config(elevenlabs_api_key="test-key")
    fake_el = FakeElevenLabs()
    meta_el = tts.synthesize_story(story, work, cfg_el, Logger(quiet=True), elevenlabs_client=fake_el)
    narrator_mp3 = sorted(Path(m["mp3"]).name for m in meta_el.values() if m["speaker"] == "you")
    assert len(fake_el.calls) == len(_narrator_texts(story))

    # 2) Same story, no ElevenLabs key: narrator must be synthesized by Edge, NOT reused
    #    from the ElevenLabs cache, and must live in a different cache slot.
    cfg_edge = make_config(elevenlabs_api_key="")
    before = len(tts_env["edge_calls"])
    meta_edge = tts.synthesize_story(story, work, cfg_edge, Logger(quiet=True), elevenlabs_client=None)
    edge_narrator = [c for c in tts_env["edge_calls"][before:] if c["voice"] == "en-GB-RyanNeural"]
    assert len(edge_narrator) == len(_narrator_texts(story))
    narrator_edge = [m for m in meta_edge.values() if m["speaker"] == "you"]
    assert all(m["provider"] == "edge" and m["voice"] == "en-GB-RyanNeural" for m in narrator_edge)
    assert not (set(narrator_mp3) & {Path(m["mp3"]).name for m in narrator_edge})

    # 3) Back to ElevenLabs: the cached ElevenLabs narrator clips are reused (zero calls).
    fake_el2 = FakeElevenLabs()
    edge_before = len(tts_env["edge_calls"])
    meta_again = tts.synthesize_story(story, work, cfg_el, Logger(quiet=True), elevenlabs_client=fake_el2)
    assert fake_el2.calls == []
    assert len(tts_env["edge_calls"]) == edge_before
    assert all(m["provider"] == "elevenlabs" for m in meta_again.values() if m["speaker"] == "you")


def test_without_key_narrator_uses_edge_fallback_voice(make_config, tts_env, tmp_path):
    cfg, story = _story(make_config)
    cfg = make_config(elevenlabs_api_key="")
    meta = tts.synthesize_story(story, tmp_path, cfg, Logger(quiet=True), elevenlabs_client=None)
    narrator = [m for m in meta.values() if m["speaker"] == "you"]
    assert narrator and all(m["provider"] == "edge" and m["voice"] == "en-GB-RyanNeural" for m in narrator)
    assert all(c["voice"] != NARRATOR_VOICE for c in tts_env["edge_calls"])
