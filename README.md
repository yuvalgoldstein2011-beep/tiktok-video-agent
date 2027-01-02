# TikTok Video Agent

A fully autonomous AI agent that produces and schedules an original 80–90 second chibi-style 3D TikTok video every day at **04:00** and **14:00 Asia/Jerusalem** — with no paid hosting, no stock footage, and no per-video API bills: every stage runs on free tiers or code. The narrator uses the owner's own ElevenLabs voice when an `ELEVENLABS_API_KEY` is configured (free-tier credits or the owner's plan), and automatically falls back to the free Edge TTS voice when it is not.

Every frame, voice line, music note, caption, cut and camera move is generated from code and original text, using **very simple language written for a bright five-year-old**:

| Stage | Tool |
| --- | --- |
| Story, script, characters, scenes, caption, hashtags | Google Gemini API free tier (`gemini-3.5-flash` + `gemini-embedding-001`), five-year-old language contract |
| Originality check (script / concept / semantic) | Pure Python + Gemini embeddings |
| Narrator voice ("you") | Owner's ElevenLabs voice **Cavendish** (`Cx1u6YPIa1SPiAbYj3gJ`, your own account) via `/v1/text-to-speech/{voice_id}/with-timestamps`; automatic free fallback to Edge TTS `en-GB-RyanNeural` |
| Other character voices | Microsoft Edge TTS via `edge-tts` (free, no key) — distinct voice per character |
| Word-level subtitle timings | ElevenLabs character alignment (narrator) and Edge TTS `WordBoundary` events (characters) |
| Music + sound effects | Procedural synthesis in `scripts/synth_music.mjs` (Node, no samples) |
| 3D characters, environments, props, animation | React Three Fiber / Three.js inside Remotion (all procedural) |
| Staging & camera | Collision-free per-shot solver (`src/three/staging.ts`): solo close-ups, real over-the-shoulder two-shots, group line-ups; every actor and prop is projected into screen space and must stay in frame and non-overlapping for the whole camera move |
| Lip-sync | Measured mouth envelope of each line's real audio (`agent/lip_sync.py` → timeline `mouth` → `src/lipsync.ts`), frame-accurate to the mixed WAV; word-timing fallback for old timelines |
| Video render | Remotion 4 supersampled 1.5× (1620×2880, CRF 8 intermediate, soft 2048 shadows) → FFmpeg Lanczos downscale to 1080×1920, H.264 CRF 14 `slow`, AAC 256 kbps 48 kHz, BT.709 `yuv420p`, `+faststart` |
| Audio mastering | FFmpeg loudness normalisation to −14 LUFS |
| Quality control | FFmpeg/ffprobe measurements + optional Gemini vision review |
| Scheduling / publishing | Buffer official GraphQL + tus API (free plan) |
| Automation | GitHub Actions (15-minute poll with cheap gate job, daily slots) + committed history in `state/history.json` |

**Repository:** <https://github.com/yuvalgoldstein2011-beep/tiktok-video-agent> (public, branch `main`)

---

## How it works

```
every 15 min ──► gate: evaluate_slots(now, Asia/Jerusalem)
                        │  slots: YYYY-MM-DD-0400 and YYYY-MM-DD-1400
                        │  opens 360 min early · late guard 10 min · catch-up 120 min
                        ▼
              for each due slot (idempotent, file-locked)
  1. story       Gemini JSON → five-year-old language + schema validation → originality gate
                 reject → feedback & regenerate (max 5) · never reuses a previous premise
  2. tts         narrator lines: ElevenLabs Cavendish (Cx1u6YPIa1SPiAbYj3gJ) at ~+6 % speed,
                 with per-line automatic Edge TTS fallback (en-GB-RyanNeural +6 %);
                 other characters: unique Edge TTS voices; auto pacing bumps (+6 % steps)
                 until the story fits 80–90 s
  3. timeline    frame-accurate scenes/shots/lines/captions + subtitle cues; cuts snap to line
                 starts; each line carries the measured mouth envelope of its exact WAV
  4. audio       procedural music + SFX → ducked mix → loudnorm −14 LUFS, −1 dBTP → master.wav
  5. render      Remotion supersampled 1.5× (Three.js/WebGL via swangle, collision-free staging)
                 → FFmpeg premium master: Lanczos 1080×1920, H.264 CRF 14 slow, 256K AAC, faststart
  6. QC          ffprobe/ffmpeg gates + Gemini visual review → retry render once if failed
  7. history     record video, fingerprints, files, QA, status in state/history.json
  8. publish     Buffer: create post (tus upload → poll asset → createPost with dueAt UTC)
                 verify post exists in Buffer, store post ID, mark slot scheduled
```

A slot is **never published unless QC passes**. A failed slot is retried on the next run that finds it due, up to `max_attempts_per_slot` (2). A prepared video whose file is still in the workspace (e.g. a dry run followed by a publish run on the same checkout) is published without re-rendering; on GitHub's ephemeral runners the render and the Buffer schedule always happen in the same job, and the final MP4 is uploaded as a workflow artifact for inspection. A published/scheduled slot is never produced again.

---

## Repository layout

```
tiktok-video-agent/
├─ agent/                      Python agent (one module per responsibility)
│  ├─ config.py                settings.json + environment (+ git-ignored .env)
│  ├─ scheduler.py             Asia/Jerusalem slots via zoneinfo, DST-safe
│  ├─ history.py               permanent history DB (state/history.json), atomic writes
│  ├─ story_schema.py          story JSON schema validation + normalisation
│  ├─ originality.py           exact / script / concept / embedding similarity gates
│  ├─ gemini_client.py         Gemini REST client (free tier), model fallback, embeddings
│  ├─ story_generator.py       prompts, validation loop, originality loop, offline fallback opt-in
│  ├─ story_bank.py            one deterministic offline test story (200+ words)
│  ├─ characters.py            character casting, distinct outfits/hair/voices
│  ├─ elevenlabs_client.py     ElevenLabs /with-timestamps REST client (narrator voice, alignment → word timings)
│  ├─ tts.py                   per-line synthesis: ElevenLabs narrator + Edge TTS fallback/characters, cache
│  ├─ timeline.py              duration fitting, scene/line frames, camera shots, captions,
│  │                           measured lip-sync mouth envelopes per line
│  ├─ lip_sync.py              per-frame mouth envelope from each line's real trimmed WAV
│  ├─ subtitles.py             SRT + styled ASS sidecars from the exact caption cues
│  ├─ audio_mix.py             procedural music, ducking, loudness mastering
│  ├─ media.py                 ffmpeg/ffprobe helpers, black/freeze/audio detection
│  ├─ validate.py              pre-publish QC gates (+ AI visual review)
│  ├─ buffer_client.py         Buffer GraphQL + tus upload + post verification
│  ├─ pipeline.py              orchestration: run_slot / run_due / prepare_slot / reconcile
│  ├─ lock.py                  single-run file lock + slot idempotency
│  └─ cli.py                   doctor · status · slots · run-due · prepare · test-buffer · validate
├─ src/                        Remotion + React Three Fiber renderer
│  ├─ ChibiVideo.tsx · Captions.tsx · Overlays.tsx · EndCard.tsx · shots.ts · lipsync.ts · theme.ts
│  ├─ three/ChibiCharacter.tsx procedural chibi rigs (eyes, blink, audio lipsync, brows, arms, hair, outfit)
│  ├─ three/staging.ts         collision-free per-shot staging + camera solver (in-frame, no overlap)
│  ├─ three/environments.tsx   10 procedural 3D sets (office, church, cafe, lab, supermarket, gym,
│  │                           street, harbour, kitchen, theatre)
│  ├─ three/Props.tsx          20 procedural props
│  ├─ three/Stage.tsx          scene graph, per-shot staging, lighting, shadows, camera rig
│  └─ three/camera.ts          side/seed/entrance helpers (+ legacy shot presets)
├─ scripts/
│  ├─ synth_music.mjs          original procedural score + SFX (no samples)
│  └─ secret_scan.py           pre-push secret scanner (CI gate)
├─ config/settings.json        all tunables (slots, durations, thresholds, models, quality render)
├─ config/style-catalog.json   the chibi_absurd_pov style bible + story formula
├─ tests/                      189 pytest tests (unit + integration + fake-network e2e)
├─ tests-ts/                   17 Node/tsx tests (staging geometry, shot cuts, lip-sync)
├─ docs/architecture.md        internals, data flow, history schema, failure handling
├─ docs/reference-style.md     visual/audio style guide derived from the reference video
├─ state/history.json          the permanent production history (tracked in git)
└─ .github/workflows/
   ├─ ci.yml                   secret scan + pytest + TypeScript typecheck + TS staging/lip-sync tests
   ├─ autonomous.yml           15-minute poll: gate job + produce & schedule due slots, commit history
   └─ verify-live.yml          manual live key checks (Gemini, Buffer, Edge TTS, ElevenLabs narrator; optional real publish)
```

---

## Local setup

Requirements: Python 3.10+ (3.12 recommended), Node.js 20+ (22 recommended), FFmpeg + ffprobe on `PATH`.

```bash
python -m venv .venv
# Windows: .venv\Scripts\python.exe   ·  macOS/Linux: .venv/bin/python
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
npm ci
npx remotion browser ensure

cp .env.example .env      # then fill in real keys (or leave blank for offline dry runs)
```

Check the installation:

```bash
python -m agent doctor --probe-tts
python -m agent slots --publish
```

Useful commands:

```bash
# dry run: produce every due slot, never touches Buffer
python -m agent run-due --allow-offline --now 2026-06-01T10:00:00+03:00

# produce + schedule for real (Buffer key required; pipeline gates on QC)
python -m agent run-due --publish

# produce one specific slot now (dry-run unless --publish --yes)
python -m agent prepare --slot 2026-06-01-1400

# verify Buffer credentials & list your TikTok channel (creates nothing)
python -m agent test-buffer --json

# schedule a REAL test post from an existing rendered file
python -m agent test-buffer --upload out/2026-06-01-1400/final.mp4 \
  --due 2026-06-01T14:00:00+03:00 --text "Test post" --yes

# inspect history and integrity
python -m agent status

# QC an existing file
python -m agent validate out/2026-06-01-1400/final.mp4 --timeline work/2026-06-01-1400/timeline.json

# tests
python -m pytest -q
npm run typecheck
npm test
python scripts/secret_scan.py --root .
```

> `--allow-offline` uses the single deterministic offline test story. It exists for local tests/dry runs only and is **off by default** (also off in the workflows). Real episodes always come from Gemini.

---

## GitHub Actions configuration

Secrets (Settings → Secrets and variables → Actions):

| Secret | Required | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | yes | free-tier key from <https://aistudio.google.com/apikey> |
| `BUFFER_API_KEY` | yes for publishing | Buffer personal API key, scopes `assets:read`, `assets:write`, `posts:write` (<https://publish.buffer.com/settings/api>) |
| `BUFFER_CHANNEL_ID` | recommended | TikTok channel id in Buffer (shown by `test-buffer`); if blank the first TikTok channel is used |
| `BUFFER_ORGANIZATION_ID` | optional | discovered automatically from the key when blank |
| `ELEVENLABS_API_KEY` | optional (recommended) | your own ElevenLabs API key with Text to Speech access (<https://elevenlabs.io/app/settings/api-keys>). Used **only for the narrator**. When missing, invalid, out of credits or the voice is unavailable, the narrator automatically falls back to the free Edge TTS voice `en-GB-RyanNeural` (+6 %). |
| `ELEVENLABS_VOICE_ID` | optional | overrides the narrator voice ID (default Cavendish `Cx1u6YPIa1SPiAbYj3gJ` from `config/settings.json`; set it if adding the shared voice to your account returns a different ID) |

Workflows:

- **`ci.yml`** — on push/PR: secret scan, pytest suite, `tsc --noEmit`, `npm test` (TS staging, shot-cut and lip-sync tests).
- **`autonomous.yml`** — `cron: "*/15 * * * *"` plus manual dispatch. GitHub's cron triggers are best-effort and can be delayed by hours under load, so the workflow polls often but cheaply: a small **gate** job (checkout + Python deps + `evaluate_slots`, ~40 s) checks whether any slot is due, newly missed, or a scheduled post is pending reconciliation; only then does the **run** job start. The run job installs ffmpeg, Node and the Remotion browser, runs `doctor`, `slots`, `run-due --publish --skip-idle` when `BUFFER_API_KEY` is present (otherwise dry-run), uploads `out/` + QA/log artifacts, and commits `state/history.json` back to `main` only when it changed. The serialized concurrency group prevents overlapping runs; the file lock plus per-slot status checks make re-runs idempotent. The job fails visibly if `run-due` fails, but artifacts and history are still saved.
- **`verify-live.yml`** — manual only, read-only by default: `doctor --probe-tts`, Gemini JSON+embedding probe, `story_probe` (one real `generate_story` call, no render/publish), `test-buffer --json`. Optional inputs: `dry_run_slot` renders + QCs a slot end-to-end in a sandboxed history without publishing; `publish_slot` runs the real `prepare --slot … --publish --yes` path end-to-end and commits the resulting history.

No secrets are committed: `.env` is git-ignored, `.env.example` holds placeholders only, and `scripts/secret_scan.py` runs in CI and locally before pushes.

### Narrator voice (ElevenLabs Cavendish) and fallback

- Voice: **Cavendish**, ID `Cx1u6YPIa1SPiAbYj3gJ` (<https://elevenlabs.io/voices/Cx1u6YPIa1SPiAbYj3gJ>), set as `tts.narrator_voice` in `config/settings.json`.
- API: `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128` with the `xi-api-key` header and model `eleven_multilingual_v2` (override with `ELEVENLABS_MODEL`, e.g. `eleven_flash_v2_5` to use fewer credits). Word timings come from the returned character alignment.
- Speed: the narrator's rate (`+6 %` default, plus pacing bumps) is mapped to ElevenLabs `voice_settings.speed`, clamped to 0.7–1.2.
- Scope: **only the narrator ("you") uses ElevenLabs**. Every other character keeps a distinct free Edge TTS voice, and `en-GB-RyanNeural` is reserved as the narrator's Edge fallback.
- Fallback: if `ELEVENLABS_API_KEY` is missing, the narrator is voiced by Edge TTS `en-GB-RyanNeural` from the start. If a narrator line fails transiently it is retried, then that line is voiced by Edge; a fatal error (401/403/404/422 — bad key, missing voice, exhausted quota) stops further ElevenLabs calls for that run and all remaining narrator lines use Edge. Either way the run completes; logs record `elevenlabs_fallback_edge`/`elevenlabs_unavailable_fallback_edge`.
- Caching: audio is cached per provider + model + voice + rate + text, so ElevenLabs and Edge versions of the same line never collide.
- Controls: `TTS_NARRATOR_PROVIDER=edge` forces the free Edge narrator (useful for local dry runs); an Edge voice in `TTS_NARRATOR_VOICE` does the same; `ELEVENLABS_VOICE_ID` overrides the voice ID. `python -m agent doctor --probe-tts` live-probes both Edge and ElevenLabs when configured.
- Cost: the ElevenLabs call uses your own account — on the free tier it consumes your monthly credits (a ~210-word episode is roughly 1–1.5k characters). Set `TTS_NARRATOR_PROVIDER=edge` or leave `ELEVENLABS_API_KEY` unset to spend nothing.

### Five-year-old language contract

Every episode is written for a bright five-year-old to follow the first time they hear it:

- Prompt + `config/style-catalog.json` `story_formula`: only everyday words; one idea per sentence; most sentences 3–8 words and **never more than 12 words**; each spoken line 1–2 short sentences and **at most 18 words**; no idioms, sarcasm, abstract/corporate words or wordplay that needs reading; jokes are visible (silly surprises, repetition, funny names, slapstick, characters being obviously wrong); no swearing.
- Enforced in `agent/story_schema.py` (`simple_language_issues`): a line longer than `story.max_line_words` (18) or a sentence longer than `story.max_sentence_words` (12) fails validation, and the feedback is sent back to Gemini so it rewrites (up to 5 attempts). The bundled offline story obeys the same limits. Limits live under `story` in `config/settings.json` (`audience_age: 5`).

---

## Scheduling & timezone behaviour

All schedule logic uses Python's `zoneinfo.ZoneInfo("Asia/Jerusalem")` with the `tzdata` package (no hard-coded UTC offsets, DST-safe). A slot ID is the local wall-clock time, e.g. `2026-06-01-0400` or `2026-06-01-1400`.

- **Prepare in advance:** a slot becomes due `lead_minutes` (360, six hours) before its local time — the 04:00 slot opens at 22:00 the night before and the 14:00 slot opens at 08:00 — so the supersampled quality render has time to finish. The first poll that finds it due renders the video and schedules it in Buffer for the exact slot instant (`dueAt` in UTC).
- **Too late to render?** If a run starts within `late_guard_minutes` (10) before the slot or after it, the video is produced and scheduled for `now + late_publish_offset_minutes` (4) rounded up to the next minute.
- **Catch-up window:** a slot with no prepared video remains eligible for `late_catchup_minutes` (120) after its time; after that it is marked `missed`.
- **No duplicates:** slots with a `prepared`/`scheduled`/`published` video are never produced again; at most `max_slots_per_run` (2) slots are processed per run; at most `max_attempts_per_slot` (2) failed attempts per slot.
- **Reconciliation:** scheduled posts whose due time has passed are polled in Buffer; when Buffer reports `sent`/`published`, the video and slot become `published` with `published_at`.
- **New-history guard:** slots that ended before the history database was first created are ignored, so a fresh install does not back-fill old slots.

---

## History database (`state/history.json`)

A single JSON document, committed by the workflow after every run (never stored only in ephemeral runner storage):

```jsonc
{
  "schema_version": 1,
  "created_at": "…", "updated_at": "…",
  "videos": [ /* every prepared / scheduled / published / failed attempt */ ],
  "rejected": [ /* story candidates rejected before/at validation */ ],
  "slots": { "2026-06-01-1400": { "status": "scheduled", "attempts": 1, … } },
  "runs": [ /* last 200 run summaries */ ]
}
```

Per-video fields: `video_id`, `slot_id`, `created_at`, `updated_at`, `scheduled_for_local`, `scheduled_for_utc`, `title`, `logline`, `summary`, `setting`, `visual_concept`, `concept`, `concept_terms`, `script` (full structured story), `script_text`, `characters`, `scenes`, `caption`, `hashtags`, `publish_text`, `story_source`, `word_count`, `file_hash` (SHA-256), `file_size_bytes`, `video_path`, `artifacts`, `duration_seconds`, `frames`, `status`, `script_fingerprint`, `semantic_fingerprint`, `embedding`, `originality`, `audio`, `tts`, `render`, `qa`, `timings`, `buffer_post_id`, `buffer_asset_id`, `buffer_channel_id`, `buffer_due_at_utc`, `buffer_verified`, `published_at`, `error`.

Statuses: `prepared` → `scheduled` → `published`; failures recorded as `failed` (video attempts and slots) and `rejected` (story candidates). History is append-only: videos and rejected entries are never deleted; writes are atomic (`tmp` + `fsync` + `os.replace`); `python -m agent status` and `doctor` run `history.verify()` to report any integrity problems. A failed render/QC attempt is itself kept as a `failed` video, and its script/fingerprints block the same story from being regenerated later.

### Originality gate

Before any generation, and on every candidate, `OriginalityChecker` compares the new story with all previous videos on four levels: exact script fingerprint, token/sequence script similarity (threshold 0.62), concept similarity from environment sequences/cast/props (0.55), and Gemini embedding cosine similarity (0.86). Failed candidates are sent back to Gemini as feedback and regenerated (up to 5 attempts); captions are also checked for duplicates.

---

## Quality control gates (all must pass before publishing)

- **Container/streams:** 1080×1920, 30 fps, H.264 High, AAC LC 48 kHz stereo, `pix_fmt=yuv420p`, `color_range=tv`, `color_space/transfer/primaries=bt709`.
- **Duration contract:** 80–90 s, A/V duration match ≤ 0.25 s.
- **Full decode:** whole file decodes without errors.
- **Frames:** no black segments ≥ 0.15 s (excluding the 2 s end card), no frozen video ≥ 2.5 s.
- **Audio:** integrated loudness −17…−11 LUFS (target −14), true peak ≤ −0.5 dBTP.
- **Timeline coverage:** every scene/line inside its bounds, captions within their scenes, end card at the end.
- **AI visual review** (when `GEMINI_API_KEY` is set): sample frames + script go to Gemini for a structured critique; a failure triggers a re-render (max 2 render attempts) and is recorded.
- A failed QC never reaches Buffer; the slot is marked failed and retried on the next run that finds it due, within the attempt budget.

---

## Buffer API integration

`agent/buffer_client.py` uses the official Buffer API:

- GraphQL `POST https://api.buffer.com` with `Authorization: Bearer $BUFFER_API_KEY` — `account { organizations { id name } }`, `channels(input: {organizationId})`.
- Upload: single tus `POST https://uploads.buffer.com/uploads` (≤ 100 MB) with `Upload-Length`, `Upload-Metadata` and the file bytes; then polls `assets` until `ready`.
- Schedule: `createPost` mutation with `channelId`, `text`, `schedulingType: automatic`, `mode: customScheduled`, `dueAt` (UTC instant from the Israel-time slot), `assets[0].video.id`, `assets[0].thumbnailOffset`.
- Verify: the created post is read back via `posts(input: organizationId)` before the result is accepted; `buffer_post_id`, due time and verification flag are stored in history.
- Errors: 429 honours `Retry-After`; 5xx/network are retried with exponential backoff; 401/403 fail fast with a clear scope message; 413/415 are permanent request errors. Secrets are redacted from all logs.

**Verify your account before going live:** run `verify-live.yml` (or `python -m agent test-buffer --json` locally). It prints organizations, channels, the chosen TikTok channel and the channel/discovery mode without creating anything. Once that succeeds, the optional `publish_slot` input performs one real end-to-end render + schedule.

---

## Testing

```bash
python -m pytest -q            # 189 Python tests
npm test                       # 17 TypeScript tests (staging geometry, shot cuts, lip-sync)
npm run typecheck              # tsc --noEmit
python scripts/secret_scan.py  # 0 findings
```

The Python suite covers: config/lock/secret scanning (including ElevenLabs `sk_…` keys), scheduler & DST/late windows, history integrity, schema validation + five-year-old language limits, conceptual/script/embedding originality, Gemini/ElevenLabs/Buffer clients with fake HTTP sessions (retries, auth, tus, polling, verification), TTS provider routing with ElevenLabs narrator + Edge fallback/breaker/cache separation, timeline fitting and subtitles, measured lip-sync envelopes (real synthetic WAVs, stereo/8-bit handling, timeline embedding and validation), audio/QC gates with real ffmpeg-generated fixtures, render/finalize command construction plus a real-ffmpeg downscale test, and end-to-end pipeline runs with fake renderer/TTS/Buffer (dry run, idempotency, QC failure → no publish, retry budgets, prepared-video publish without re-render, late-window scheduling, Buffer failures, log redaction).

The TypeScript suite (`node --import tsx --test`) proves the staging solver on every shot type, 1–4 actors, both sides and 0–3 props: every projected actor/prop box is in frame and pairwise disjoint across the whole camera move, close-ups isolate one speaker, over-the-shoulder is a real two-shot, ground silhouettes keep clearance, shot cuts land one frame before the next speaker, and `mouthAt` follows the measured envelope with a word-timing fallback.

A real production render was verified locally and on GitHub Actions: 89.75 s, 1080×1920, 30 fps, H.264/AAC, 53.8 MB, 23/23 QC checks passed, contact sheet visually reviewed. That baseline run took 1358.1 s on a 4-vCPU runner; the supersampled quality master is rendered and checked separately (see below).

---

## Quality pipeline

The renderer was upgraded from "fast draft" to a premium pipeline while keeping every extra stage free:

- **Audio-driven lip-sync:** when the timeline is built, `agent/lip_sync.py` reads each line's exact trimmed WAV (the same file `audio_mix` mixes into the master) and measures a per-frame RMS mouth envelope (gamma-shaped, 10th/95th percentiles, fast attack / slower release). It is stored as `line.mouth`. `ChibiCharacter` no longer fakes chatter with sine jitter; the mouth opening is driven only by the measured audio (`src/lipsync.ts`), with word timings as a fallback for old timelines. Lines without audio get no envelope and a validator rejects malformed ones.
- **Collision-free staging:** `src/three/staging.ts` plans each shot from the actual cast list, character scales and props. Close-ups and extremes isolate exactly one character (the speaker of the line that fills the shot). `over_shoulder` is a real two-shot with the listener in the left foreground facing the speaker. Group shots line the cast up with the featured actor centred and companion gaps widening until the camera solve fits. Props are placed outside every actor's clearance circle and are included in the camera framing. The camera distance is found by binary search and verified by projecting bounding boxes (radius 0.98·scale, height 2.72·scale) into screen space at sampled phases of the push-in/orbit: everything must sit inside the frame with a margin and no two boxes may overlap. `tests-ts/staging.test.ts` locks this contract in CI.
- **Sentence-aligned cuts:** `src/shots.ts` snaps interior cuts to one frame before the next line starts, so each close-up shows a complete line from the same speaker instead of cutting mid-sentence.
- **Premium render & encode:** `config/settings.json` renders Remotion at `supersample: 1.5` (1620×2880, CSS layout stays 1080×1920, ThreeCanvas `dpr=1.5`), intermediate `crf: 8`, `fast` x264 preset, 320K audio and JPEG quality 100, with soft shadows at a 2048 shadow map. A second FFmpeg step downscales with Lanczos to 1080×1920 and encodes the delivery master: `libx264 -preset slow -crf 14`, `yuv420p`, BT.709 tags, AAC 256 kbps at 48 kHz and `+faststart`. QC still verifies the exact delivery container.
- **Time budget:** `render.timeout_seconds` is 7200, `max_attempts` is 2, `schedule.lead_minutes` is 360 and the `autonomous.yml` run job has `timeout-minutes: 330` (the gate job stays tiny). This gives the slower quality render room to finish on a GPU-less 4-vCPU runner while keeping the 6-hour lead before each slot.

---

## Operational notes & limits

- GitHub Actions cron is best-effort and was observed to start hours late under load, which is why `autonomous.yml` polls every 15 minutes behind a ~40 s gate job. With the 6-hour lead window, the 10-minute late guard and the 2-hour catch-up window, a delayed trigger still produces and schedules the slot (late runs publish at `now + 4 min`). The first 1080p production render took 1358 s on a 4-vCPU runner; the supersampled quality render is expected to take roughly an hour or more, which is why the slot opens 6 hours early, the render timeout is 120 minutes and the run job allows 330 minutes. While GitHub's cron is delayed, a slot can also be produced on demand with `workflow_dispatch` on `autonomous.yml` (publish `auto`) or `verify-live.yml` (`publish_slot`).
- TikTok's own review/moderation after Buffer hands off the post is outside the agent's control; the agent records Buffer's `scheduled`/`published` statuses.
- The workflow needs `permissions: contents: write` (already set) to commit `state/history.json` using the built-in `GITHUB_TOKEN`; no PAT is needed at runtime.
- The free Gemini tier has rate limits; the client retries with backoff, falls back to `gemini-3.5-flash-lite` / `gemini-flash-latest` on 404 or outage, and fails the slot cleanly (never publishes) if it cannot get an original, valid story. `GEMINI_MODEL` overrides the primary model. As of January 2027 the older `gemini-2.5-flash` / `gemini-2.5-flash-lite` models return 404 for new API keys, which is why `gemini-3.5-flash` is the default.
