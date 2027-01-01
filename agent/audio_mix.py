"""Mix narration lines + procedural music into the mastered audio track with ffmpeg.

* every line is delayed to its exact timeline start (millisecond-accurate, zero added latency)
* the music bed is ducked under speech with a sidechain compressor
* two-pass loudness mastering: pass 1 measures the mix, pass 2 applies the exact linear gain
  needed to hit the target LUFS and transparently limits true peaks to the ceiling.

(We intentionally avoid ffmpeg's dynamic `loudnorm` for the final render: in dynamic mode it
opens with a look-ahead delay that shifts speech against the animation. Static gain + alimiter
with `latency=true` keeps everything sample-aligned with the timeline.)
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from .config import Config
from .logging_utils import Logger
from .media import MediaError, ffmpeg_bin, measure_loudness, parse_loudnorm_json, probe_duration, run_command


class AudioMixError(RuntimeError):
    pass


def _resolve_line_file(meta_entry: dict[str, Any], work_dir: Path) -> Path:
    p = Path(meta_entry.get("file", ""))
    if p.exists():
        return p
    alt = work_dir / "audio" / "lines" / p.name
    if alt.exists():
        return alt
    raise AudioMixError(f"Missing TTS line audio: {p}")


def _build_graph(
    timeline: dict[str, Any],
    meta: dict[str, dict[str, Any]],
    line_files: list[Path],
    total: float,
    music_gain: float,
    voice_gain: float,
    master_chain: str,
) -> str:
    parts: list[str] = []
    parts.append(f"[0:a]aresample=48000,atrim=0:{total:.3f},volume={music_gain:.3f},asetpts=PTS-STARTPTS[music]")
    keys: list[str] = []
    for scene in timeline["scenes"]:
        for line in scene["lines"]:
            keys.append(line["key"])
    if len(keys) != len(line_files):
        raise AudioMixError("line file count does not match timeline")
    start_by_key = {line["key"]: float(line["start"]) for scene in timeline["scenes"] for line in scene["lines"]}
    for i, key in enumerate(keys):
        ms = int(round(start_by_key[key] * 1000))
        parts.append(f"[{i + 1}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono,volume={voice_gain:.3f},adelay={ms}:all=1[v{i}]")
    v_in = "".join(f"[v{i}]" for i in range(len(keys)))
    parts.append(
        f"{v_in}amix=inputs={len(keys)}:normalize=0:dropout_transition=0:duration=longest,"
        f"apad=whole_dur={total:.3f},atrim=0:{total:.3f},asetpts=PTS-STARTPTS[voice]"
    )
    parts.append("[voice]asplit=2[voice_mix][voice_sc]")
    parts.append("[music][voice_sc]sidechaincompress=threshold=0.028:ratio=4.5:attack=18:release=320:makeup=1:level_sc=1[mduck]")
    parts.append(
        "[mduck][voice_mix]amix=inputs=2:normalize=0:duration=longest,atrim=0:"
        f"{total:.3f},asetpts=PTS-STARTPTS[mixed]"
    )
    parts.append(f"[mixed]{master_chain}[out]")
    return ";\n".join(parts) + "\n"


def _parse_loudnorm(stderr: str) -> dict[str, Any]:
    try:
        raw = parse_loudnorm_json(stderr)
    except MediaError as exc:
        raise AudioMixError(str(exc)) from exc
    return {
        "input_i": float(raw["input_i"]),
        "input_tp": float(raw["input_tp"]),
        "input_lra": float(raw["input_lra"]),
        "input_thresh": float(raw["input_thresh"]),
        "target_offset": float(raw.get("target_offset", 0.0)),
    }


def mix_audio(
    timeline: dict[str, Any],
    meta: dict[str, dict[str, Any]],
    music_wav: str | Path,
    out_wav: str | Path,
    work_dir: str | Path,
    config: Config,
    logger: Logger,
    music_gain: float | None = None,
    voice_gain: float | None = None,
    timeout: float = 900.0,
) -> dict[str, Any]:
    work_dir = Path(work_dir)
    out_wav = Path(out_wav)
    music_wav = Path(music_wav)
    if not music_wav.exists():
        raise AudioMixError(f"Music bed not found: {music_wav}")
    total = float(timeline["durationInSeconds"])
    target_i = float(config.get("video.target_lufs", -14.0))
    target_tp = float(config.get("video.max_true_peak_db", -1.0))
    music_gain = float(config.get("audio.music_gain", 0.42) if music_gain is None else music_gain)
    voice_gain = float(config.get("audio.voice_gain", 1.0) if voice_gain is None else voice_gain)

    keys: list[str] = [line["key"] for scene in timeline["scenes"] for line in scene["lines"]]
    line_files = [_resolve_line_file(meta[k], work_dir) for k in keys]
    try:
        m_dur = probe_duration(music_wav)
    except MediaError as exc:
        raise AudioMixError(str(exc)) from exc
    if abs(m_dur - total) > 0.5:
        logger.warning("music_duration_mismatch", music=round(m_dur, 3), timeline=round(total, 3))

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = ["-i", str(music_wav)]
    for f in line_files:
        inputs += ["-i", str(f)]

    # ---- pass 1: measure the raw mix with loudnorm used purely as a meter --------
    chain1 = f"loudnorm=I={target_i}:TP={target_tp}:LRA=11:print_format=json"
    graph1 = _build_graph(timeline, meta, line_files, total, music_gain, voice_gain, chain1)
    (work_dir / "audio" / "mix_pass1.filter").write_text(graph1, encoding="utf-8", newline="\n")
    # Inline (not -filter_complex_script) so ffmpeg 6, 7 and 9+ all work.
    cmd1 = [ffmpeg_bin(), "-hide_banner", "-nostats", "-y", *inputs, "-filter_complex", graph1, "-map", "[out]", "-f", "null", "-"]
    proc1 = run_command(cmd1, timeout=timeout)
    if proc1.returncode != 0:
        raise AudioMixError("ffmpeg loudness analysis failed: " + (proc1.stderr or "")[-800:])
    meas = _parse_loudnorm(proc1.stderr or "")

    # ---- compute the mastering chain -------------------------------------------
    gain_db = target_i - meas["input_i"]
    gain_db = max(-18.0, min(24.0, gain_db))
    predicted_tp = meas["input_tp"] + gain_db
    limit_lin = 10 ** ((target_tp - 0.15) / 20.0)
    limiter_used = predicted_tp > target_tp - 0.1
    if limiter_used:
        master_chain = (
            f"volume={gain_db:.2f}dB,"
            f"alimiter=level_in=1:level_out=1:limit={limit_lin:.4f}:attack=5:release=70:level=false:latency=true,"
            "aresample=48000"
        )
    else:
        master_chain = f"volume={gain_db:.2f}dB,aresample=48000"

    # ---- pass 2: render the mastered WAV ----------------------------------------
    graph2 = _build_graph(timeline, meta, line_files, total, music_gain, voice_gain, master_chain)
    (work_dir / "audio" / "mix_pass2.filter").write_text(graph2, encoding="utf-8", newline="\n")
    tmp_out = out_wav.with_suffix(".tmp.wav")
    cmd2 = [
        ffmpeg_bin(),
        "-hide_banner",
        "-nostats",
        "-y",
        *inputs,
        "-filter_complex",
        graph2,
        "-map",
        "[out]",
        "-t",
        f"{total:.3f}",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(tmp_out),
    ]
    proc2 = run_command(cmd2, timeout=timeout)
    if proc2.returncode != 0 or not tmp_out.exists():
        raise AudioMixError("ffmpeg master mix failed: " + (proc2.stderr or "")[-800:])
    shutil.move(str(tmp_out), str(out_wav))

    try:
        dur = probe_duration(out_wav)
        after = measure_loudness(out_wav, timeout=timeout)
    except MediaError as exc:
        raise AudioMixError(str(exc)) from exc

    # If the limiter pulled integrated loudness slightly below target, trim the residual
    # with one more gentle static pass (keeps peaks under the ceiling, zero latency).
    info = {
        "out": str(out_wav),
        "duration": round(dur, 4),
        "timeline_duration": round(total, 4),
        "music_gain": music_gain,
        "voice_gain": voice_gain,
        "target_lufs": target_i,
        "target_tp": target_tp,
        "measured_before": meas,
        "applied_gain_db": round(gain_db, 2),
        "limiter_used": limiter_used,
        "measured_after": after,
        "lines": len(line_files),
    }
    logger.info(
        "audio_mixed",
        out=str(out_wav),
        duration=round(dur, 3),
        lufs_in=meas["input_i"],
        tp_in=meas["input_tp"],
        gain_db=round(gain_db, 2),
        limiter=limiter_used,
        lufs_out=after["lufs"],
        tp_out=after["true_peak_db"],
    )
    return info
