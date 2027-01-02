# Quality Upgrade Implementation Plan (Option 1)

Goal: highest practical quality for the twice-daily TikTok video — no character overlap,
mouths driven by the real narrator audio, and a premium render/encode pipeline.

## 1. Audio-driven lip-sync (`agent/lip_sync.py`, `agent/timeline.py`, `src/lipsync.ts`)
- New pure-Python module `agent/lip_sync.py`: `mouth_envelope(wav_path, duration, fps) -> list[float]`.
  - Reads PCM WAV with stdlib `wave`; computes per-frame RMS at video fps; normalises between
    the line's noise floor (10th percentile) and loud reference (95th percentile); gamma 0.6;
    fast attack / release smoothing (0.55); returns 0..1 values rounded to 3 decimals.
  - Returns `[]` on missing/short/unreadable/ silent audio (renderer falls back to word timing).
- `timeline.build_timeline` stores `mouth: [...]` on every line (relative to `line.startFrame`).
- `validate_timeline` rejects non-numeric / out-of-range / too-long envelopes.
- `src/lipsync.ts`: `mouthAt(line, frame, fps)` returns `line.mouth[frame - line.startFrame]`
  when present (linearly interpolated and clamped), else the old syllable estimate.
- `ChibiCharacter.tsx`: remove fake `sin(t*31)` jitter and mouth-width wobble; mouth opening is
  driven only by the audio envelope.

## 2. Collision-free staging (`src/three/staging.ts`, `Stage.tsx`, `camera.ts`, `shots.ts`)
- New pure-TS module `src/three/staging.ts`:
  - `characterRadius(scale) = 0.88 * scale`, `characterHeight(scale) = 2.72 * scale`.
  - `featuredActor(scene, shot)`: speaker of the line with the largest overlap with the shot,
    else scene focus, else first actor.
  - `closeup` / `extreme`: solo staging — only the featured actor is visible and framed by the
    solo camera; no companion can appear in frame.
  - `over_shoulder`: real two-shot — featured speaker right-of-centre, one listener in the left
    foreground turned toward the speaker; camera solved so both bounding boxes are in frame and
    never overlap.
  - Group shots (`wide`, `medium`, `low`, `orbit`, `topdown`, `side`): all actors placed in a
    single line perpendicular to the shot's mean camera azimuth, spaced by
    `r_i + r_j + gap` with `gap = 0.36` (featured actor in the middle). Formation is widened and
    the camera distance found by binary search until every projected bounding box of every cast
    member (and prop) is inside the frame with a margin AND no two boxes overlap, at every
    sampled phase of the shot's camera move.
  - Props placed in dedicated spots outside the cast's ground circles (right, left, far right),
    included in framing and overlap checks.
- `Stage.tsx` computes the staging plan once per shot, renders only `plan.visible` actors at their
  shot positions/rotations, and feeds the solved camera pose into `CameraRig`.
- `camera.ts`: keeps solo closeup/extreme poses and shared drift/zoom helpers; group poses come
  from the staging solver. `over_shoulder` is a real case.

## 3. Render / encode quality (`agent/pipeline.py`, `config/settings.json`, workflows)
- `render.supersample = 1.5`: Remotion renders with `--scale=1.5` (1620x2880) and `--dpr`-aware
  ThreeCanvas (`dpr = supersample`, 1.5x WebGL buffer), CRF 8 intermediate, 2048 shadow map,
  `shadows="soft"`.
- `finalize_video()` runs ffmpeg: Lanczos downscale to 1080x1920, `libx264 -preset slow -crf 14`,
  yuv420p BT.709, AAC 256k 48 kHz, `+faststart`. Falls back to the raw render only if ffmpeg is
  unavailable.
- `render.timeout_seconds = 7200`, `render.max_attempts = 2`, job timeout 330 min,
  `schedule.lead_minutes = 360`.
- Timeline carries `renderScale` and `shadowMapSize` so the composition knows the quality mode.

## 4. Tests & verification
- Python: `tests/test_lip_sync.py` (synthetic WAV bursts/silence, timeline integration,
  validation), `tests/test_pipeline.py` render argv + finalize command; update existing asserts.
- TS: `tests-ts/staging.test.ts` (all shot types x 1–4 actors x seeds: in-frame, no overlap,
  ground separation, solo closeups, prop clearance) and `tests-ts/mouth.test.ts`.
- CI: run `npm test` after typecheck.
- Local: `pytest`, `npm run typecheck`, `npm test`, secret scan, `npm run build` check, render a
  few stills if Chromium is available.
- Docs: README quality/render section + architecture notes.
