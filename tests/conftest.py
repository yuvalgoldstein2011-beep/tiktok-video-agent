"""Shared pytest fixtures for the TikTok Video Agent test-suite."""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ENV_KEYS_TO_CLEAR = (
    "GEMINI_API_KEY",
    "BUFFER_API_KEY",
    "BUFFER_ORGANIZATION_ID",
    "BUFFER_CHANNEL_ID",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "TVA_WORK_DIR",
    "TVA_SETTINGS",
    "ALLOW_OFFLINE_STORY",
    "GEMINI_MODEL",
    "TTS_NARRATOR_VOICE",
    "TTS_NARRATOR_RATE",
    "TTS_NARRATOR_PROVIDER",
    "ELEVENLABS_API_KEY",
    "ELEVENLABS_VOICE_ID",
    "ELEVENLABS_MODEL",
)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def base_settings() -> dict[str, Any]:
    return json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8-sig"))


@pytest.fixture
def settings(base_settings) -> dict[str, Any]:
    return copy.deepcopy(base_settings)


@pytest.fixture
def clean_env(monkeypatch):
    for key in ENV_KEYS_TO_CLEAR:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


@pytest.fixture
def make_config(tmp_path, clean_env):
    """Build a Config rooted at tmp_path (state/, work/, out/, public/ all live there)."""
    from agent.config import Config

    (tmp_path / "config").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "config" / "settings.json", tmp_path / "config" / "settings.json")
    shutil.copyfile(ROOT / "config" / "style-catalog.json", tmp_path / "config" / "style-catalog.json")

    def _make(overrides: dict[str, Any] | None = None, **kwargs: Any) -> Config:
        settings = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8-sig"))
        for dotted, value in (overrides or {}).items():
            cur = settings
            parts = dotted.split(".")
            for part in parts[:-1]:
                cur = cur[part]
            cur[parts[-1]] = value
        return Config(
            root=tmp_path,
            settings=settings,
            gemini_api_key=kwargs.get("gemini_api_key", ""),
            buffer_api_key=kwargs.get("buffer_api_key", ""),
            buffer_organization_id=kwargs.get("buffer_organization_id", ""),
            buffer_channel_id=kwargs.get("buffer_channel_id", ""),
            github_token=kwargs.get("github_token", ""),
            elevenlabs_api_key=kwargs.get("elevenlabs_api_key", ""),
            allow_offline_story=kwargs.get("allow_offline_story", False),
        )

    return _make


@pytest.fixture(scope="session")
def offline_raw_story(base_settings) -> dict[str, Any]:
    from agent.story_bank import offline_story_candidates

    return copy.deepcopy(offline_story_candidates()[0])


@pytest.fixture
def normalized_story(offline_raw_story, settings) -> dict[str, Any]:
    from agent.originality import semantic_fingerprint
    from agent.story_schema import normalize_story

    story = normalize_story(copy.deepcopy(offline_raw_story), settings, source="offline_fallback")
    # generate_story() attaches these in _finalize; mirror that here for tests that use the raw normaliser.
    story["semantic_fingerprint"] = semantic_fingerprint(story)
    story["embedding"] = None
    return story


# --------------------------------------------------------------------------- fake TTS
def fake_meta_for(story: dict[str, Any], work_dir: Path, sec_per_word: float = 0.292, pad: float = 0.46) -> dict[str, dict[str, Any]]:
    """Deterministic stand-in for Edge TTS output: word timings scaled from the text."""
    meta: dict[str, dict[str, Any]] = {}
    cast = {c["id"]: c for c in story["characters"]}
    for si, scene in enumerate(story["scenes"]):
        for li, line in enumerate(scene["lines"]):
            key = f"s{si + 1:02d}_l{li + 1}"
            words = [w for w in line["text"].split() if w]
            duration = round(sec_per_word * len(words) + pad, 3)
            step = duration / max(1, len(words))
            timings = []
            for i, w in enumerate(words):
                timings.append({"text": w, "start": round(i * step, 3), "duration": round(step, 3)})
            speaker = cast[line["speaker"]]
            meta[key] = {
                "key": key,
                "scene": si,
                "line": li,
                "speaker": line["speaker"],
                "text": line["text"],
                "voice": speaker["voice"],
                "provider": "edge",
                "model": "",
                "rate": speaker.get("voiceRate", "+5%"),
                "rateBump": 0,
                "file": str(work_dir / "audio" / "lines" / f"{key}.wav"),
                "mp3": str(work_dir / "audio" / "lines" / f"{key}.mp3"),
                "duration": duration,
                "rawDuration": duration + 0.2,
                "words": timings,
            }
    return meta


@pytest.fixture
def fake_meta(normalized_story, tmp_path_factory) -> dict[str, dict[str, Any]]:
    work = tmp_path_factory.mktemp("fake_tts")
    return fake_meta_for(normalized_story, work)


@pytest.fixture
def fake_timeline(normalized_story, fake_meta, make_config) -> dict[str, Any]:
    from agent.timeline import build_timeline

    return build_timeline(normalized_story, fake_meta, make_config(), audio_src="audio/master.wav")
