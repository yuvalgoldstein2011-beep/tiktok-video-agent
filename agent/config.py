"""Configuration loading: settings.json + environment variables (+ optional .env).

Secrets are only ever read from the environment (or a local, git-ignored .env).
Nothing in this module ever logs a secret value.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .characters import ALL_VOICES as EDGE_VOICES
from .characters import EDGE_NARRATOR_VOICE, is_elevenlabs_voice_id, is_valid_narrator_voice

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader. Existing environment variables always win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _deep_get(data: dict[str, Any], dotted: str, default: Any = None) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


@dataclass
class Config:
    """Typed view over config/settings.json and the runtime environment."""

    root: Path
    settings: dict[str, Any]

    # --- secrets / runtime (never persisted into git-tracked files) ---
    gemini_api_key: str
    buffer_api_key: str
    buffer_organization_id: str
    buffer_channel_id: str
    github_token: str
    elevenlabs_api_key: str
    allow_offline_story: bool

    @property
    def state_dir(self) -> Path:
        return self.root / "state"

    @property
    def work_dir(self) -> Path:
        return Path(os.environ.get("TVA_WORK_DIR", str(self.root / "work")))

    @property
    def out_dir(self) -> Path:
        return self.root / "out"

    @property
    def public_dir(self) -> Path:
        return self.root / "public"

    @property
    def style_catalog(self) -> dict[str, Any]:
        return json.loads((self.root / "config" / "style-catalog.json").read_text(encoding="utf-8-sig"))

    def get(self, dotted: str, default: Any = None) -> Any:
        return _deep_get(self.settings, dotted, default)

    @property
    def video(self) -> dict[str, Any]:
        return self.settings["video"]

    @property
    def timezone_name(self) -> str:
        return self.settings["project"]["timezone"]

    @property
    def style_id(self) -> str:
        return self.settings["project"]["style_id"]

    @property
    def narrator_provider(self) -> str:
        """'elevenlabs' (default) or 'edge'; TTS_NARRATOR_PROVIDER overrides settings."""
        value = os.environ.get("TTS_NARRATOR_PROVIDER", "").strip().lower()
        if value not in ("elevenlabs", "edge"):
            value = str(self.settings.get("tts", {}).get("narrator_provider", "elevenlabs")).strip().lower()
        return value if value in ("elevenlabs", "edge") else "elevenlabs"

    @property
    def narrator_fallback_voice(self) -> str:
        """Free Edge voice used when ElevenLabs is unconfigured or unavailable."""
        fallback = self.settings.get("tts", {}).get("narrator_fallback_voice", EDGE_NARRATOR_VOICE)
        return fallback if fallback in EDGE_VOICES else EDGE_NARRATOR_VOICE

    @property
    def narrator_voice(self) -> str:
        """Configured narrator voice (Cavendish by default), overridable by env.

        TTS_NARRATOR_VOICE wins (use an Edge voice to force the free Edge narrator).
        For the ElevenLabs provider, ELEVENLABS_VOICE_ID can override the voice ID.
        """
        env_voice = os.environ.get("TTS_NARRATOR_VOICE", "").strip()
        if not env_voice and self.narrator_provider == "elevenlabs":
            env_voice = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
        configured = env_voice or str(self.settings["tts"]["narrator_voice"]).strip()
        if is_valid_narrator_voice(configured):
            return configured
        return self.narrator_fallback_voice

    @property
    def edge_narrator_voice(self) -> str:
        """The Edge narrator voice: the configured voice if it is Edge, else the fallback."""
        voice = self.narrator_voice
        return voice if voice in EDGE_VOICES else self.narrator_fallback_voice

    @property
    def elevenlabs_voice_id(self) -> str | None:
        """The ElevenLabs narrator voice ID when the provider is ElevenLabs and a valid ID is set."""
        if self.narrator_provider != "elevenlabs":
            return None
        voice = self.narrator_voice
        return voice if is_elevenlabs_voice_id(voice) else None

    @property
    def narrator_rate(self) -> str:
        return os.environ.get("TTS_NARRATOR_RATE", self.settings["tts"]["narrator_rate"])

    @property
    def elevenlabs_config(self) -> dict[str, Any]:
        cfg = self.settings.get("tts", {}).get("elevenlabs", {})
        return cfg if isinstance(cfg, dict) else {}

    @property
    def elevenlabs_model(self) -> str:
        return os.environ.get("ELEVENLABS_MODEL", "").strip() or str(self.elevenlabs_config.get("model_id") or "eleven_multilingual_v2")

    @property
    def elevenlabs_output_format(self) -> str:
        return str(self.elevenlabs_config.get("output_format") or "mp3_44100_128")

    @property
    def elevenlabs_voice_settings(self) -> dict[str, Any]:
        cfg = self.elevenlabs_config
        out: dict[str, Any] = {}
        for key in ("stability", "similarity_boost", "style", "use_speaker_boost", "speed"):
            if key in cfg:
                out[key] = cfg[key]
        return out

    @property
    def elevenlabs_timeout(self) -> float:
        try:
            return float(self.elevenlabs_config.get("timeout_seconds", 60))
        except (TypeError, ValueError):
            return 60.0

    @property
    def gemini_model(self) -> str:
        return os.environ.get("GEMINI_MODEL", self.settings["gemini"]["model"])

    def secret_status(self) -> dict[str, bool]:
        """Presence-only view of credentials, safe to print."""
        return {
            "GEMINI_API_KEY": bool(self.gemini_api_key),
            "BUFFER_API_KEY": bool(self.buffer_api_key),
            "BUFFER_ORGANIZATION_ID": bool(self.buffer_organization_id),
            "BUFFER_CHANNEL_ID": bool(self.buffer_channel_id),
            "GITHUB_TOKEN": bool(self.github_token),
            "ELEVENLABS_API_KEY": bool(self.elevenlabs_api_key),
        }


def load_config(root: Path | str | None = None) -> Config:
    root_path = Path(root).resolve() if root else ROOT
    _load_dotenv(root_path / ".env")
    settings_path = root_path / "config" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
    if os.environ.get("TVA_SETTINGS"):
        # Test hook: override the settings file path.
        settings = json.loads(Path(os.environ["TVA_SETTINGS"]).read_text(encoding="utf-8-sig"))
    return Config(
        root=root_path,
        settings=settings,
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        buffer_api_key=os.environ.get("BUFFER_API_KEY", "").strip(),
        buffer_organization_id=os.environ.get("BUFFER_ORGANIZATION_ID", "").strip(),
        buffer_channel_id=os.environ.get("BUFFER_CHANNEL_ID", "").strip(),
        github_token=os.environ.get("GITHUB_TOKEN", "").strip() or os.environ.get("GH_TOKEN", "").strip(),
        elevenlabs_api_key=os.environ.get("ELEVENLABS_API_KEY", "").strip(),
        allow_offline_story=_env_bool("ALLOW_OFFLINE_STORY", False),
    )
