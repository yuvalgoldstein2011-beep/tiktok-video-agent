"""Structured logging with secret redaction and a persistent error log."""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRET_PATTERNS = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9_\-\.]{10,}"),
    re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?)[A-Za-z0-9_\-\.]{12,}"),
]


def redact(text: str, secrets: list[str] | None = None) -> str:
    """Remove known secret values and anything that looks like a credential."""
    out = str(text)
    for value in secrets or []:
        if value and len(value) >= 6:
            out = out.replace(value, "***REDACTED***")
    for pat in SECRET_PATTERNS:
        out = pat.sub(lambda m: (m.group(1) if m.groups() else "") + "***REDACTED***", out)
    return out


class Logger:
    """Tiny JSONL + console logger. Every failure is recorded, never swallowed."""

    def __init__(self, log_path: Path | None = None, secrets: list[str] | None = None, quiet: bool = False):
        self.log_path = log_path
        self.secrets = [s for s in (secrets or []) if s]
        self.quiet = quiet
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, level: str, event: str, **fields: Any) -> dict[str, Any]:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "level": level,
            "event": event,
            **{k: (redact(v, self.secrets) if isinstance(v, str) else v) for k, v in fields.items()},
        }
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        if not self.quiet:
            extra = " ".join(f"{k}={v}" for k, v in fields.items() if v not in (None, "", [], {}))
            extra = redact(extra, self.secrets)
            stream = sys.stderr if level in ("error", "warning") else sys.stdout
            print(f"[{level.upper()}] {event}" + (f" {extra}" if extra else ""), file=stream, flush=True)
        return record

    def info(self, event: str, **fields: Any) -> dict[str, Any]:
        return self._write("info", event, **fields)

    def warning(self, event: str, **fields: Any) -> dict[str, Any]:
        return self._write("warning", event, **fields)

    def error(self, event: str, **fields: Any) -> dict[str, Any]:
        return self._write("error", event, **fields)


class StageTimer:
    """Context manager that records elapsed seconds into a dict."""

    def __init__(self, timings: dict[str, float], name: str):
        self.timings = timings
        self.name = name

    def __enter__(self) -> "StageTimer":
        self.start = time.monotonic()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.timings[self.name] = round(time.monotonic() - self.start, 2)
