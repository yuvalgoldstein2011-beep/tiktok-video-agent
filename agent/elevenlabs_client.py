"""Minimal ElevenLabs text-to-speech client with character-level timings.

Uses the official REST endpoint ``POST /v1/text-to-speech/{voice_id}/with-timestamps``
with the ``xi-api-key`` header. Only the owner's configured narrator lines use this
client; every other character keeps the free Edge TTS path. Any failure is surfaced as
a typed exception so ``agent.tts`` can fall back to Edge TTS cleanly.
"""
from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import requests

DEFAULT_BASE_URL = "https://api.elevenlabs.io"
DEFAULT_MODEL = "eleven_multilingual_v2"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"


class ElevenLabsError(RuntimeError):
    """Retryable ElevenLabs service/network error."""


class ElevenLabsFatalError(ElevenLabsError):
    """Non-retryable error (bad key, missing voice, invalid request, exhausted quota)."""


class ElevenLabsAuthError(ElevenLabsFatalError):
    """The API key is missing, invalid or lacks the required permission."""


def alignment_to_words(alignment: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Convert ElevenLabs character alignment into word timings (seconds).

    ``alignment`` carries parallel arrays for characters and their start/end times.
    Words are split on anything that is not a letter, digit or apostrophe, matching the
    tokenisation used by the timeline/caption code. Returns an empty list when the
    alignment is missing or unusable; the caller then estimates word timings.
    """
    if not isinstance(alignment, dict):
        return []
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    if not isinstance(chars, list) or not isinstance(starts, list) or not isinstance(ends, list):
        return []
    count = min(len(chars), len(starts), len(ends))
    if count <= 0:
        return []

    words: list[dict[str, Any]] = []
    cur: list[str] = []
    cur_start: float | None = None
    cur_end: float | None = None

    def flush() -> None:
        nonlocal cur, cur_start, cur_end
        if cur and cur_start is not None and cur_end is not None:
            duration = max(0.04, cur_end - cur_start)
            words.append({"text": "".join(cur), "start": round(cur_start, 4), "duration": round(duration, 4)})
        cur = []
        cur_start = None
        cur_end = None

    for idx in range(count):
        try:
            start = float(starts[idx])
            end = float(ends[idx])
        except (TypeError, ValueError):
            continue
        token = str(chars[idx])
        # ElevenLabs normally returns one character per entry; handle multi-character entries too.
        for ch in token:
            if ch.isalnum() or (ch in ("'", "\u2019") and cur):
                if cur_start is None:
                    cur_start = start
                cur_end = end if cur_end is None else max(cur_end, end)
                cur.append(ch)
            else:
                flush()
    flush()
    return words


class ElevenLabsClient:
    """Small requests-based ElevenLabs client (one HTTP attempt per call; TTS layer retries)."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        model_id: str = DEFAULT_MODEL,
        voice_settings: dict[str, Any] | None = None,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        timeout: float = 60.0,
        session: Any | None = None,
    ):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.model_id = model_id or DEFAULT_MODEL
        self.voice_settings = dict(voice_settings or {})
        self.output_format = output_format or DEFAULT_OUTPUT_FORMAT
        self.timeout = float(timeout)
        self._session = session

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _http(self) -> Any:
        return self._session if self._session is not None else requests

    def synthesize_with_timestamps(
        self, text: str, voice_id: str, *, speed: float = 1.0
    ) -> tuple[bytes, list[dict[str, Any]]]:
        """Return (mp3_bytes, word_timings) for one line. Raises ElevenLabsError on failure."""
        if not self.available:
            raise ElevenLabsAuthError("ELEVENLABS_API_KEY is not configured")
        if not (voice_id or "").strip():
            raise ElevenLabsFatalError("ElevenLabs voice_id is empty")
        url = (
            f"{self.base_url}/v1/text-to-speech/{quote(str(voice_id).strip(), safe='')}/with-timestamps?"
            + urlencode({"output_format": self.output_format})
        )
        settings = dict(self.voice_settings)
        settings["speed"] = round(max(0.7, min(1.2, float(speed))), 3)
        payload = {"text": text, "model_id": self.model_id, "voice_settings": settings}
        headers = {"xi-api-key": self.api_key, "Content-Type": "application/json", "Accept": "application/json"}
        try:
            resp = self._http().post(url, headers=headers, json=payload, timeout=self.timeout)
        except Exception as exc:
            raise ElevenLabsError(f"network error: {type(exc).__name__}: {str(exc)[:160]}") from exc

        status = int(getattr(resp, "status_code", 0) or 0)
        if status != 200:
            detail = str(getattr(resp, "text", "") or "").replace("\n", " ")[:300]
            message = f"ElevenLabs HTTP {status}: {detail}"
            if status in (401, 403):
                raise ElevenLabsAuthError(message)
            if 400 <= status < 500 and status != 429:
                raise ElevenLabsFatalError(message)
            raise ElevenLabsError(message)

        try:
            data = resp.json()
        except Exception as exc:
            raise ElevenLabsError("ElevenLabs returned a non-JSON response") from exc
        if not isinstance(data, dict):
            raise ElevenLabsError("ElevenLabs returned an unexpected response body")
        b64 = data.get("audio_base64")
        if not isinstance(b64, str) or not b64:
            raise ElevenLabsError("ElevenLabs response did not include audio_base64")
        try:
            audio = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ElevenLabsError("ElevenLabs returned invalid base64 audio") from exc
        if len(audio) < 1200:
            raise ElevenLabsError(f"ElevenLabs returned too little audio ({len(audio)} bytes)")
        alignment = data.get("alignment")
        if not alignment:
            alignment = data.get("normalized_alignment")
        words = alignment_to_words(alignment)
        if not words:
            normalized = data.get("normalized_alignment")
            if normalized and normalized is not alignment:
                words = alignment_to_words(normalized)
        return audio, words

    def synthesize_to_file(self, text: str, voice_id: str, speed: float, out_mp3: Path) -> list[dict[str, Any]]:
        """Synthesize one line and atomically write the MP3 bytes to ``out_mp3``."""
        audio, words = self.synthesize_with_timestamps(text, voice_id, speed=speed)
        out_path = Path(out_mp3)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(".part")
        tmp.write_bytes(audio)
        tmp.replace(out_path)
        return words
