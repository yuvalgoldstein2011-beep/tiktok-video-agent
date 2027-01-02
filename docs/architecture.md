# Architecture

This document describes how the agent is put together and why. For setup and usage see the [README](../README.md).

## Module map

| Module | Responsibility |
| --- | --- |
| `agent/config.py` | Loads `config/settings.json` + env vars (optional git-ignored `.env`), exposes typed `Config`. Never logs secrets. |
| `agent/logging_utils.py` | Structured key=value logger with secret redaction; run logs under `work/runs/*.log`. |
| `agent/scheduler.py` | `Asia/Jerusalem` slots (`YYYY-MM-DD-0400`, `YYYY-MM-DD-1400`) via `zoneinfo` + `tzdata`; computes `due` / `upcoming` / `done` / `missed`, late windows and publish times. |
| `agent/lock.py` | `FileLock` (stale detection via mtime + dead PID) so only one run touches history at a time. |
| `agent/history.py` | Permanent append-only history DB (`state/history.json`), atomic saves, `verify()`, `active_video_for_slot()`. |
| `agent/story_schema.py` | Strict normalisation/validation of Gemini JSON: word counts, scene/line counts, characters, references, highlight phrases, hashtags, caption disclosure, five-year-old language limits (max 12 words per sentence, max 18 per line). |
| `agent/originality.py` | Script fingerprints & sequence similarity, concept terms (environment sequence, cast, props), semantic fingerprint, embedding cosine similarity. |
| `agent/gemini_client.py` | Free-tier Gemini REST client: JSON generation with model fallback, retries, embeddings. |
| `agent/story_generator.py` | Five-year-old-language prompt construction with previous-episode briefs and feedback, validation + originality loop, optional offline fallback (opt-in only); applies runtime narrator overrides so story casting matches TTS. |
| `agent/story_bank.py` | Single deterministic offline story used for tests and `--allow-offline` dry runs. |
| `agent/characters.py` | Cast normalisation: protagonist `you`, up to 6 characters, unique voices, appearance defaults. Accepts the configured ElevenLabs narrator voice ID; supporting characters use only Edge character voices (the narrator's Edge fallback `en-GB-RyanNeural` is reserved). |
| `agent/elevenlabs_client.py` | ElevenLabs REST client: `POST /v1/text-to-speech/{voice_id}/with-timestamps`, `xi-api-key` auth, model/voice settings, speed clamp 0.7–1.2, base64 MP3 decode, character alignment → word timings; typed retryable/fatal errors. |
| `agent/tts.py` | Per-line speech synthesis: narrator lines use ElevenLabs (Cavendish by default) with character-alignment timings, per-line Edge TTS fallback and a fatal-error breaker; other characters use distinct Edge TTS voices. Cache key includes provider + model + voice + rate + text; rate bumps. |
| `agent/timeline.py` | Fits speech into 80–90 s via layout tiers; assigns frames to scenes/lines/words, camera shots (2 per line), caption cues; validates timeline. |
| `agent/subtitles.py` | Emits `captions.srt` and styled `captions.ass` from caption cues. |
| `agent/audio_mix.py` | Generates the music score via `scripts/synth_music.mjs`, mixes voice + music with ducking, two-pass loudness normalisation to −14 LUFS / −1 dBTP, 48 kHz WAV. |
| `agent/media.py` | ffmpeg/ffprobe helpers, frame/audio extraction, black/freeze/loudness analysis. |
| `agent/validate.py` | Pre-publish QC report: container/colour/stream checks, duration contract, full decode, black/freeze, audio loudness/peak, timeline coverage, optional AI visual review. |
| `agent/buffer_client.py` | Buffer GraphQL client, tus upload, asset polling, `createPost`, post verification, channel resolution; typed errors and retry policy. |
| `agent/pipeline.py` | Checkpointed `run_slot` (story → TTS → timeline → mix → render → QC → publish), `run_due`, `prepare_slot`, `reconcile_published`, render/QC retry loop. |
| `agent/cli.py` | `doctor`, `status`, `slots`, `run-due`, `prepare`, `test-buffer`, `validate`. |

## Slot lifecycle

```
(no record) ──due──► preparing ──► prepared ──publish──► scheduled ──reconcile──► published
                          │             │                   │
                          └─► failed ◄──┴──publish error───┘
(no record, past catch-up) ──► missed
```

- `attempts` increments on each fresh production attempt and on each publish-of-prepared attempt.
- `max_attempts_per_slot` (2) bounds retries. Once exhausted (or `failed`), `evaluate_slots` reports the slot as done.
- A `prepared` video is published by hash-verified reuse of `out/<slot>/final.mp4` — no re-render.
- `reconcile_published` only checks posts whose `buffer_due_at_utc` is at least 15 minutes in the past.

## Checkpoints and artifacts

Per slot, `work/<slot_id>/` holds: `story.json`, `script.txt`, `caption.txt`, `originality.json`, `audio/lines/*` + `tts-meta.json`, `timeline.json`, `audio/music.wav`, `audio/master.wav`, `mix_info.json`, `captions.srt`, `captions.ass`, `render-props.json`, `final.mp4`, `qa.json`, `render_meta.json`, `contact_sheet.png`, `buffer-result.json`, `run.log`.

Finished artifacts are copied to `out/<slot_id>/` (final.mp4, captions, story, timeline, qa, contact sheet). `work/` and `out/` are git-ignored and uploaded as GitHub Actions artifacts; the authoritative long-term record is `state/history.json`.

## Renderer (`src/`)

- `ChibiVideo.tsx` receives the timeline as props and drives all animation from the current Remotion frame (`useCurrentFrame()`), so rendering is deterministic and frame-accurate.
- `three/Stage.tsx` builds the scene graph for the active scene: environment set, actors, props, lighting (warm key, cool fill, rim, soft shadows), fog/background; it animates actors per line (gesture from `action`, expression from `emotion`, lip-sync from the line's word timings, blinking, saccades, breathing) and moves the camera through the scene's shots.
- `three/ChibiCharacter.tsx` is a procedural chibi rig: oversized head, glossy eyes with highlights, brows, button nose, mouth shapes, hair styles (`dreads`, `crop`, `bun`, `bob`, `spiky`, `quiff`, `braids`, `bald`), outfits (`hoodie`, `suit`, `cassock`, `labcoat`, `apron`, `dress`, `jumper`, `jacket`, `uniform`), glasses, colour palette per character.
- `three/environments.tsx` — 10 sets built from primitives with foreground/midground/background and environmental motion.
- `three/Props.tsx` — 20 props. `three/camera.ts` — shot presets and moves.
- `Captions.tsx` — word-by-word bold captions, yellow highlight words, auto-fit/wrap. `Overlays.tsx` — progress header, scene labels. `EndCard.tsx` — animated end card with AI disclosure.
- Fonts are bundled via `@fontsource` (no network at render time). Remotion renders with `--gl=swangle` (software WebGL) so it works on GPU-less CI runners.

## Colour pipeline

Remotion's default JPEG-frame → H.264 path produced full-range `yuvj420p`. Setting `--color-space=bt709` (and `Config.setColorSpace('bt709')` in `remotion.config.ts`) produces limited-range `yuv420p` tagged BT.709, verified with ffprobe on a real render. QC enforces exactly that.

## Failure handling

- **Story:** auth error is fatal for the slot; invalid/repetitive output is fed back and retried; after N attempts the slot fails without consuming render time; rejection reasons are stored in `rejected`.
- **TTS/timeline:** narrator lines go to ElevenLabs first when `ELEVENLABS_API_KEY` and an ElevenLabs voice ID are configured. Missing key → Edge fallback voice from the start. Transient ElevenLabs errors retry then fall back per line; fatal errors (401/403/404/422) trip a batch breaker and every remaining narrator line uses the reserved Edge fallback voice (`en-GB-RyanNeural`). Other characters always use Edge TTS. If speech cannot fit 80–90 s, all voices are bumped in +6 % steps (up to 4); persistent failure (after retries and fallbacks) fails the slot before rendering.
- **Render:** each attempt is isolated; crashed attempt (non-zero exit, missing/short file) retried up to `render.max_attempts`; both attempts failing raises `render_failed`.
- **QC:** failed QC triggers one re-render; persistent failure records a `failed` video with QA report and never publishes.
- **Buffer:** publish failure keeps the prepared video record in history, marks the slot `failed` with `error_stage: publish`, and is retried on the next run that finds the slot due (budget permitting).
- **Locking:** a stale lock (mtime older than `stale_seconds` or dead PID) is broken; the lock also protects history writes in CLI commands that mutate state.
- **Idempotency:** repeated `run_due` calls with the same `now` do nothing after the first success; repeated publishes are prevented by status checks, the hash check of prepared files, and Buffer post verification.

## History schema (`state/history.json`)

Top level: `schema_version` (1), `created_at`, `updated_at`, `videos`, `rejected`, `slots` (dict keyed by slot id), `runs` (last 200).

Required per-video fields are enforced on insert (`REQUIRED_VIDEO_FIELDS` in `agent/history.py`). Optional rich fields recorded by the pipeline: `logline`, `setting`, `visual_concept`, `concept_terms`, `script_text`, `publish_text`, `story_source`, `word_count`, `artifacts`, `duration_seconds`, `frames`, `embedding`, `originality`, `audio`, `tts`, `render`, `qa`, `timings`, `buffer_*`, `published_at`, `error`. Failed videos add `error_stage`. `update_video` cannot rewrite identity/timestamps. `verify()` checks required fields, valid statuses, unique IDs, slot references and hash lengths.

## Tests

`tests/` (179 tests):

- `test_characters.py`, `test_story_schema.py`, `test_originality.py` — validation and originality logic.
- `test_history.py` — persistence, integrity, immutable fields, append-only behaviour.
- `test_scheduler.py` — slot windows, DST, late guard/offset, catch-up, missed, tracking-since guard.
- `test_timeline_subtitles.py` — layout fitting, cue chunking/highlights, SRT/ASS output.
- `test_lock_config_scan.py` — file lock stale handling, config/env loading, secret scanner patterns.
- `test_validate.py` — QC gates against real ffmpeg-generated good/bad fixtures (colour range, fps, black, freeze, audio).
- `test_clients.py` — Gemini HTTP client and story generation loops with fake responses; five-year-old prompt contract and runtime narrator override.
- `test_elevenlabs_tts.py` — ElevenLabs HTTP client (request shape, speed clamp, error mapping, alignment → words) and TTS provider routing (narrator on ElevenLabs, characters on Edge, fatal breaker, per-line transient fallback, provider-separated cache, timing helpers).
- `test_buffer_client.py` — GraphQL queries/mutations, upload retries/status codes, asset polling, verification.
- `test_pipeline.py` — end-to-end orchestration with fake TTS/renderer/Buffer: dry run, idempotency, QC failures, retry budgets, prepared publish, late window, Buffer errors, log redaction, reconciler.
