"""Minimal Gemini REST client (free tier): JSON generation, embeddings and vision review."""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from .logging_utils import Logger, redact

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiError(RuntimeError):
    pass


class GeminiAuthError(GeminiError):
    pass


class GeminiFormatError(GeminiError):
    pass


class GeminiUnavailableError(GeminiError):
    pass


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash",
        fallback_models: list[str] | None = None,
        embedding_model: str = "gemini-embedding-001",
        temperature: float = 1.0,
        max_output_tokens: int = 16384,
        max_retries: int = 3,
        logger: Logger | None = None,
        session: requests.Session | None = None,
        base_url: str = BASE_URL,
        sleep_fn=time.sleep,
    ):
        self.api_key = (api_key or "").strip()
        self.models = [m for m in [model, *(fallback_models or [])] if m]
        self.embedding_model = embedding_model
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.max_retries = max_retries
        self.logger = logger or Logger(quiet=True)
        self.session = session or requests.Session()
        self.base_url = base_url.rstrip("/")
        self._sleep = sleep_fn

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    # ------------------------------------------------------------------ HTTP
    def _request(self, model: str, method: str, payload: dict[str, Any], timeout: float = 180.0) -> dict[str, Any]:
        url = f"{self.base_url}/models/{model}:{method}"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.post(url, headers=headers, json=payload, timeout=timeout)
            except requests.RequestException as exc:
                last_err = GeminiUnavailableError(f"network error contacting Gemini: {type(exc).__name__}")
                self._sleep(min(2 ** attempt, 20))
                continue

            if resp.status_code in (400, 401, 403):
                body = redact(resp.text[:300], [self.api_key])
                if "API key not valid" in body or resp.status_code in (401, 403):
                    raise GeminiAuthError(f"Gemini authentication/permission error ({resp.status_code})")
                raise GeminiError(f"Gemini rejected the request ({resp.status_code}): {body}")
            if resp.status_code == 404:
                raise _ModelNotFound(f"Gemini model '{model}' not found")
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.replace(".", "", 1).isdigit() else min(2 ** attempt, 30)
                last_err = GeminiUnavailableError(f"Gemini {resp.status_code} on {model}")
                self.logger.warning("gemini_retry", model=model, status=resp.status_code, attempt=attempt, delay=delay)
                self._sleep(min(delay, 60))
                continue
            if resp.status_code != 200:
                raise GeminiError(f"Gemini HTTP {resp.status_code}: {redact(resp.text[:200], [self.api_key])}")
            try:
                return resp.json()
            except ValueError as exc:
                raise GeminiError("Gemini returned invalid JSON envelope") from exc
        raise last_err or GeminiUnavailableError("Gemini request failed")

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            fb = (data.get("promptFeedback") or {}).get("blockReason")
            raise GeminiFormatError(f"Gemini returned no candidates{f' (blocked: {fb})' if fb else ''}")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        # Thinking models (Gemini 2.5/3.x) may return internal reasoning as parts flagged {"thought": true}.
        # Those are not part of the answer; including them would corrupt the JSON payload.
        answer_parts = [p for p in parts if isinstance(p, dict) and not p.get("thought")]
        text = "".join(p.get("text", "") for p in answer_parts)
        if not text.strip():
            reason = cand.get("finishReason", "unknown")
            raise GeminiFormatError(f"Gemini returned empty text (finishReason={reason})")
        return text

    @staticmethod
    def _candidate_meta(data: dict[str, Any]) -> dict[str, Any]:
        cand = (data.get("candidates") or [{}])[0]
        usage = data.get("usageMetadata") or {}
        return {
            "finishReason": cand.get("finishReason", "unknown"),
            "thoughtsTokenCount": usage.get("thoughtsTokenCount"),
            "candidatesTokenCount": usage.get("candidatesTokenCount"),
        }

    @staticmethod
    def _parse_json(text: str) -> Any:
        cleaned = text.strip()
        fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.S)
        if fence:
            cleaned = fence.group(1)
        try:
            return json.loads(cleaned)
        except ValueError:
            start, end = cleaned.find("{"), cleaned.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except ValueError:
                    pass
            raise GeminiFormatError("Gemini output was not valid JSON")

    def _parse_json_with_context(self, data: dict[str, Any], text: str) -> Any:
        """Parse JSON and enrich failures with finish reason / usage so truncation is diagnosable."""
        try:
            return self._parse_json(text)
        except GeminiFormatError as exc:
            meta = self._candidate_meta(data)
            snippet = text.replace("\n", " ")[:80]
            tail = text.replace("\n", " ")[-80:]
            raise GeminiFormatError(
                f"Gemini output was not valid JSON (finishReason={meta['finishReason']}, chars={len(text)}, "
                f"thoughtTokens={meta['thoughtsTokenCount']}, answerTokens={meta['candidatesTokenCount']}, "
                f"start='{snippet}', end='{tail}')"
            ) from exc

    # ------------------------------------------------------------- public API
    def generate_text(self, prompt: str, system: str | None = None, temperature: float | None = None, max_tokens: int | None = None) -> str:
        if not self.available:
            raise GeminiAuthError("GEMINI_API_KEY is not configured")
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": self.temperature if temperature is None else temperature, "maxOutputTokens": max_tokens or self.max_output_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        last_err: Exception | None = None
        for model in self.models:
            try:
                data = self._request(model, "generateContent", payload)
                return self._extract_text(data)
            except _ModelNotFound as exc:
                last_err = exc
                self.logger.warning("gemini_model_missing", model=model)
                continue
            except GeminiUnavailableError as exc:
                # Overloaded / rate-limited model: try the next configured fallback model.
                last_err = exc
                self.logger.warning("gemini_model_unavailable_next", model=model, error=str(exc))
                continue
        raise GeminiUnavailableError(f"No configured Gemini model was usable: {last_err}")

    def generate_json(self, prompt: str, system: str | None = None, temperature: float | None = None, max_tokens: int | None = None) -> Any:
        if not self.available:
            raise GeminiAuthError("GEMINI_API_KEY is not configured")
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature if temperature is None else temperature,
                "maxOutputTokens": max_tokens or self.max_output_tokens,
                "responseMimeType": "application/json",
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        last_err: Exception | None = None
        for model in self.models:
            try:
                data = self._request(model, "generateContent", payload)
                return self._parse_json_with_context(data, self._extract_text(data))
            except _ModelNotFound as exc:
                last_err = exc
                self.logger.warning("gemini_model_missing", model=model)
                continue
            except GeminiUnavailableError as exc:
                # Overloaded / rate-limited model: try the next configured fallback model.
                last_err = exc
                self.logger.warning("gemini_model_unavailable_next", model=model, error=str(exc))
                continue
        raise GeminiUnavailableError(f"No configured Gemini model was usable: {last_err}")

    def embed(self, text: str) -> list[float] | None:
        """Return an embedding or None (embeddings are an optional enhancement)."""
        if not self.available:
            return None
        payload = {"model": f"models/{self.embedding_model}", "content": {"parts": [{"text": text[:8000]}]}}
        try:
            data = self._request(self.embedding_model, "embedContent", payload, timeout=45)
            values = (data.get("embedding") or {}).get("values")
            return [float(v) for v in values] if values else None
        except Exception as exc:  # embeddings are best-effort, never a hard dependency
            self.logger.warning("gemini_embedding_skipped", reason=type(exc).__name__)
            return None

    def review_frames(self, frame_paths: list[Path], rubric: str, temperature: float = 0.2) -> Any:
        """Send extracted video frames to Gemini for a structured visual QA pass."""
        if not self.available:
            raise GeminiAuthError("GEMINI_API_KEY is not configured")
        parts: list[dict[str, Any]] = [{"text": rubric}]
        for p in frame_paths:
            data = base64.b64encode(Path(p).read_bytes()).decode("ascii")
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": data}})
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 2048, "responseMimeType": "application/json"},
        }
        last_err: Exception | None = None
        for model in self.models:
            try:
                data = self._request(model, "generateContent", payload, timeout=180)
                return self._parse_json_with_context(data, self._extract_text(data))
            except _ModelNotFound as exc:
                last_err = exc
                continue
            except GeminiUnavailableError as exc:
                last_err = exc
                self.logger.warning("gemini_model_unavailable_next", model=model, error=str(exc))
                continue
        raise GeminiUnavailableError(f"No configured Gemini model was usable: {last_err}")


class _ModelNotFound(GeminiError):
    pass
