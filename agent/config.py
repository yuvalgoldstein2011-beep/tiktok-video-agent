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
    def narrator_voice(self) -> str:
        return os.environ.get("TTS_NARRATOR_VOICE", self.settings["tts"]["narrator_voice"])

    @property
    def narrator_rate(self) -> str:
        return os.environ.get("TTS_NARRATOR_RATE", self.settings["tts"]["narrator_rate"])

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
        allow_offline_story=_env_bool("ALLOW_OFFLINE_STORY", False),
    )
