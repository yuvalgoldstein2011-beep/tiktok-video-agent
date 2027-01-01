"""Thin subprocess helpers around ffmpeg / ffprobe."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence


class MediaError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    return os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("FFPROBE_BIN") or shutil.which("ffprobe") or "ffprobe"


def node_bin() -> str:
    return os.environ.get("NODE_BIN") or shutil.which("node") or "node"


def run_command(cmd: Sequence[str], timeout: float | None = None, cwd: str | Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            env={**os.environ, **(env or {})},
        )
    except FileNotFoundError as exc:
        raise MediaError(f"Executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"Command timed out after {timeout}s: {cmd[0]} {cmd[1] if len(cmd) > 1 else ''}") from exc


def ffprobe_json(path: str | Path, timeout: float = 60.0) -> dict[str, Any]:
    if not Path(path).exists():
        raise MediaError(f"File does not exist: {path}")
    proc = run_command(
        [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise MediaError(f"ffprobe failed for {path}: {proc.stderr.strip()[:300]}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise MediaError(f"ffprobe returned invalid JSON for {path}") from exc


def probe_duration(path: str | Path) -> float:
    info = ffprobe_json(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MediaError(f"No duration in ffprobe output for {path}") from exc


def run_ffmpeg(args: Sequence[str], timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    proc = run_command([ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", *args], timeout=timeout)
    if proc.returncode != 0:
        raise MediaError(f"ffmpeg failed ({proc.returncode}): {proc.stderr.strip()[-600:]}")
    return proc


def parse_loudnorm_json(stderr: str) -> dict[str, Any]:
    """Extract the loudnorm JSON block ffmpeg prints to stderr."""
    import re

    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr or "", flags=re.S)
    if not blocks:
        raise MediaError("No loudnorm JSON found in ffmpeg output: " + (stderr or "")[-400:])
    raw = json.loads(blocks[-1])
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if isinstance(value, str) and value not in ("-inf", "inf"):
            try:
                out[key] = float(value)
            except ValueError:
                out[key] = value
        else:
            out[key] = value
    return out


def measure_loudness(path: str | Path, timeout: float = 180.0) -> dict[str, Any]:
    """EBU R128 integrated loudness (LUFS) and true peak (dBTP) of a media file."""
    proc = run_command(
        [ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise MediaError(f"Loudness measurement failed for {path}: {(proc.stderr or '')[-300:]}")
    raw = parse_loudnorm_json(proc.stderr or "")
    return {
        "lufs": raw.get("input_i"),
        "true_peak_db": raw.get("input_tp"),
        "lra": raw.get("input_lra"),
        "threshold": raw.get("input_thresh"),
    }
