"""AI story generation with Gemini, originality gating and a clearly-labelled offline fallback."""
from __future__ import annotations

import copy
import json
import random
import re
from typing import Any, Callable

from . import story_bank
from .config import Config
from .gemini_client import GeminiAuthError, GeminiClient, GeminiError, GeminiUnavailableError
from .logging_utils import Logger
from .originality import OriginalityChecker, OriginalityResult
from .story_schema import StoryValidationError, normalize_story, script_text, story_brief


class StoryGenerationError(RuntimeError):
    pass


SYSTEM_PROMPT = """You are the head writer and showrunner of a daily, fully code-animated 3D TikTok comedy series for a five-year-old audience.
The visual style is "chibi_absurd_pov": toy-like chibi 3D characters with oversized heads, huge glossy eyes, chunky sculpted hair and distinct outfits; saturated candy-coloured storybook sets; fast cinematic camera cuts; bold outlined captions; deadpan British second-person narration that escalates into joyful surreal chaos.

EVERY episode must use very simple language that a bright five-year-old can follow the first time they hear it. Use everyday words a five-year-old knows, short sentences with one idea at a time, and concrete, visible jokes. No idioms, sarcasm, abstract or corporate words, or wordplay that needs reading. Jokes come from silly surprises, repetition, funny names, slapstick and characters being obviously wrong.

You write ORIGINAL 80-90 second stories. You never reuse a premise, title, character name, joke, twist or location idea from the list of previous episodes, and you never produce a re-skinned version of an earlier story. Every script has a strong first-line hook, clear escalation, surprising twist and a circular punchline that calls back to the opening. No profanity, slurs, sexual content, real brands or graphic violence.

Write ONLY valid JSON matching the requested schema."""


def _effective_settings(config: Config) -> dict[str, Any]:
    """Copy settings with runtime narrator overrides applied, so story casting matches TTS."""
    settings = copy.deepcopy(config.settings)
    tts = settings.setdefault("tts", {})
    tts["narrator_voice"] = config.narrator_voice
    tts["narrator_rate"] = config.narrator_rate
    return settings


def _schema_hint(settings: dict[str, Any]) -> str:
    s = settings["story"]
    max_sentence = int(s.get("max_sentence_words", 12))
    max_line = int(s.get("max_line_words", 18))
    return f"""
Return one JSON object with EXACTLY these keys:
{{
  "title": "string (max 70 chars, original, simple words)",
  "logline": "one simple sentence pitch",
  "summary": "4-6 simple sentences summarising the full story including the ending",
  "setting": "one simple sentence describing the world/locations",
  "visual_concept": "one simple sentence describing the signature visual idea for this episode",
  "caption": "TikTok caption in the same simple five-year-old-friendly words: short hook line, 2-3 short sentences of context, a simple question, and the sentence 'Original AI-assisted animation, voices and music made entirely with code.' Do not put hashtags inside the caption text.",
  "hashtags": ["#Tag", "... 8 to 10 original, relevant hashtags"],
  "characters": [
    {{
      "id": "you  (the protagonist/narrator MUST have id 'you'; other ids are lowercase slug names like 'barry' or 'dr_nettle')",
      "name": "display name",
      "role": "story role",
      "description": "one sentence visual description: skin tone, hair style, outfit, accessories",
      "personality": "one sentence",
      "voice": "optional preferred voice from the verified list below (skip for 'you')",
      "appearance": {{
        "skin": "#RRGGBB", "shirt": "#RRGGBB", "pants": "#RRGGBB", "hair": "#RRGGBB", "accent": "#RRGGBB",
        "eyeShadow": "#RRGGBB", "outfit": "one of {s['allowed_outfits']}",
        "hairStyle": "one of {s['allowed_hair_styles']}",
        "glasses": true or false, "gender": "male or female", "scale": 0.93 to 1.05
      }}
    }}
  ],
  "scenes": [
    {{
      "title": "short scene title",
      "environment": "one of {s['allowed_environments']}",
      "description": "what the set looks like and where the characters are",
      "actors": ["ids of 1-4 characters visible in this scene; include 'you' when present"],
      "focus": "id of the character the camera loves most here",
      "camera_shots": ["2 to 4 camera set-ups, e.g. wide, closeup, low, orbit; use 2 per line"],
      "props": ["0-2 props from {s['allowed_props']}"],
      "animation": "one or two sentences of precise visible action/gesture/expression notes for this scene",
      "mood": "one of {s['allowed_emotions']}",
      "lines": [
        {{
          "speaker": "character id",
          "text": "1-2 very short spoken sentences a five-year-old understands, at most {max_line} words total and no sentence over {max_sentence} words",
          "emotion": "one of {s['allowed_emotions']}",
          "action": "one short verb/gesture, e.g. point, shrug, wave, freeze, reach",
          "highlight": ["1 to 3 exact words or short phrases copied from this line that should appear yellow in the captions (the punchline)"]
        }}
      ]
    }}
  ]
}}

The narrator 'you' is voiced by the separately configured narrator voice; do NOT choose a voice for 'you'.
Verified working Edge TTS voices for OTHER characters only (never reuse the narrator's reserved Edge fallback en-GB-RyanNeural; give each speaking character a different voice):
female: en-GB-SoniaNeural, en-GB-MaisieNeural, en-GB-LibbyNeural, en-GB-HollieNeural, en-IE-EmilyNeural, en-AU-NatashaNeural
male: en-GB-ThomasNeural, en-GB-OliverNeural, en-IE-ConnorNeural, en-AU-WilliamMultilingualNeural
"""


ENVIRONMENT_GUIDE = """
You can only use these procedural 3D environments (the renderer builds them in code):
- office: open-plan office desks, monitors, plants, big windows, wall clock, staff biscuit tin
- church: stained-glass windows with gold circle-crosses, wooden pews, red carpet, candles, pulpit
- cafe: warm cafe counter, espresso machine, pastries, pendant lamps, chalkboard, round tables
- laboratory: secret lab with bubbling flasks, laser scanner, tiny vault door, hazard stripes, dials
- supermarket: bright aisles of colourful products, shelves, trolley, checkouts, spotlight pedestal
- gym: school gym with basketball hoop, wall bars, treadmill, mats, bunting
- street: colourful British high street, townhouses, shop signs, lamp posts, zebra crossing, cone trees
- harbour: sunny seaside pier with wooden boards, animated blue sea, lighthouse, pedal boats, bunting
- kitchen: cosy kitchen with cabinets, stove, hanging pans, teapot, fridge, tiled walls
- theatre: red-curtained stage, spotlights, golden footlights, velvet seats, starry backdrop
"""


def _history_block(videos: list[dict[str, Any]], limit: int = 40) -> str:
    if not videos:
        return "No previous episodes exist yet. This is episode one."
    briefs = []
    for rec in videos[-limit:]:
        if rec.get("script"):
            briefs.append(story_brief(rec["script"]))
        else:
            briefs.append({"title": rec.get("title", ""), "logline": rec.get("logline", ""), "setting": rec.get("setting", ""), "summary": rec.get("story_summary", "")[:200]})
    return "PREVIOUS EPISODES - never reuse, repeat or re-skin any of these premises, titles, casts, settings, jokes or twists:\n" + json.dumps(briefs, ensure_ascii=False, indent=1)


def build_story_prompt(
    settings: dict[str, Any],
    history: list[dict[str, Any]],
    feedback: list[str] | None = None,
    style_catalog: dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> str:
    s = settings["story"]
    rng = rng or random.Random()
    envs = list(s["allowed_environments"])
    n_env = rng.randint(5, min(8, len(envs)))
    chosen_envs = rng.sample(envs, n_env)
    seed_kicker = rng.choice(
        [
            "Set it around an everyday object a child knows (a kettle, a wobbly chair, a lost sock, a birthday cake, a red bus, a packed lunch).",
            "Set it around a familiar place (a shop, a school, a library, a cafe, a park, a kitchen).",
            "Set it around a small silly problem (a missing sock, burnt toast, a locked shed, a grumpy cat, a runaway balloon).",
        ]
    )
    scenes_hint = rng.randint(14, 18)
    words_hint = s["target_words"]
    max_sentence = int(s.get("max_sentence_words", 12))
    max_line = int(s.get("max_line_words", 18))
    prompt = f"""Write today's episode of the series for a five-year-old audience.

STYLE: chibi_absurd_pov - deadpan British second-person POV comedy with joyful surreal escalation, exactly like this style bible:
{json.dumps((style_catalog or {}).get("story_formula", {}), ensure_ascii=False)}

{ENVIRONMENT_GUIDE}

Today's creative kicker (for freshness only, do not follow it literally): {seed_kicker}
Use 5 to 7 of these environments across the story (one environment per scene; move the story between them as it escalates): {chosen_envs}

HARD REQUIREMENTS:
- Total spoken words across ALL lines: {s['min_words']} to {s['max_words']} (aim for {words_hint}). Count every word carefully.
- Number of scenes: between {s['min_scenes']} and {s['max_scenes']} (aim for {scenes_hint}). Every scene has 1 or 2 short spoken lines. No silent scenes.
- Characters: 'you' (protagonist/narrator, voiced by the narrator) plus 2 to 4 other speaking characters. Each other character must speak at least once and have a distinct look and personality.
- LANGUAGE FOR A FIVE-YEAR-OLD (non-negotiable):
  * Use only everyday words a bright five-year-old knows the first time they hear them.
  * One idea per sentence. Most sentences are 3-8 words. NEVER write a sentence longer than {max_sentence} words. Split long ideas into separate short sentences.
  * Each spoken line has 1-2 short sentences and at most {max_line} words.
  * No idioms, sarcasm, puns that need reading, corporate or abstract words (for example 'HR', 'tribunal', 'bureaucracy', 'consequences', 'existential', 'leverage'). Say the concrete thing instead: 'the boss', 'the big rule', 'the silly machine'.
  * Jokes must be visible or obvious: a silly surprise, something repeating, a funny name, slapstick, a character being wrong about something simple.
  * If there is a twist, say plainly what is happening. Do not be clever at the expense of being clear.
- The narrator ('you') speaks in second person present tense with simple words. Other characters speak in first person with short, simple sentences. Friendly British words like 'mate', 'love', 'brilliant' and 'silly' are fine. No swearing (no 'bloody hell' either).
- Structure: opening hook in the first 8 seconds; three escalating complications; a confident twist; a final line that loops back to the opening line or image.
- camera_shots: 2-4 entries per scene; vary them: wide, closeup, extreme, low, orbit, topdown, side, over_shoulder, medium. Always include close-up reaction shots.
- Every scene needs a clear physical `animation` note and each line an `action` verb. Characters must be doing things we can see.
- highlight: 1-3 exact words/phrases per line copied from that line's text. These become yellow caption words. Put them on the joke/punchline.
- Title, premise, character names, locations used, jokes and twist must all be brand new compared with the previous episodes below.
- caption: simple, friendly and honest, using the same five-year-old-friendly words; 2-3 short sentences and a simple question; no hashtags inside; include the AI-disclosure sentence exactly once.
- Return JSON only.

{_history_block(history)}

{_schema_hint(settings)}
"""
    if feedback:
        prompt += "\nYOUR PREVIOUS ATTEMPTS WERE REJECTED. Fix every problem listed and choose a clearly different idea:\n" + "\n".join(f"- {f}" for f in feedback[-6:])
    return prompt


def _caption_is_duplicate(caption: str, videos: list[dict[str, Any]]) -> bool:
    norm = re.sub(r"\s+", " ", caption.strip().lower())
    if not norm:
        return False
    for rec in videos:
        prev = re.sub(r"\s+", " ", str(rec.get("caption", "")).strip().lower())
        if prev and (prev == norm or prev[:120] == norm[:120]):
            return True
    return False


def _ensure_unique_caption(story: dict[str, Any], videos: list[dict[str, Any]]) -> None:
    if not story.get("caption"):
        story["caption"] = f"{story['logline']} Who saw that ending coming? Original AI-assisted animation, voices and music made entirely with code."
    if _caption_is_duplicate(story["caption"], videos):
        story["caption"] = (story["caption"].rstrip() + f"\n\nNew episode: {story['title']}.")[:1900]


def _finalize(story: dict[str, Any], videos: list[dict[str, Any]], result: OriginalityResult) -> dict[str, Any]:
    _ensure_unique_caption(story, videos)
    story["originality"] = {
        "script_similarity": result.script_similarity,
        "concept_similarity": result.concept_similarity,
        "embedding_similarity": result.embedding_similarity,
        "embedding_checked": result.embedding_checked,
        "nearest_title": result.nearest_title,
        "nearest_video_id": result.nearest_video_id,
    }
    story["semantic_fingerprint"] = result.semantic_fingerprint
    story["concept_terms"] = result.concept_terms
    story["embedding"] = result.embedding if result.embedding else None
    return story


def generate_story(
    config: Config,
    videos: list[dict[str, Any]],
    logger: Logger,
    client: GeminiClient | None = None,
    allow_offline: bool | None = None,
    embed_fn: Callable[[str], list[float] | None] | None = None,
    rng: random.Random | None = None,
    offline_candidates: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], OriginalityResult]:
    """Generate a validated, original story or raise StoryGenerationError."""
    settings = _effective_settings(config)
    allow_offline = config.allow_offline_story if allow_offline is None else allow_offline
    rng = rng or random.Random()
    checker = OriginalityChecker(settings["originality"], embed_fn=embed_fn)

    if client is None and config.gemini_api_key:
        g = settings["gemini"]
        client = GeminiClient(
            config.gemini_api_key,
            model=config.gemini_model,
            fallback_models=g.get("fallback_models", []),
            embedding_model=g.get("embedding_model", "gemini-embedding-001"),
            temperature=float(g.get("temperature", 1.0)),
            max_output_tokens=int(g.get("max_output_tokens", 16384)),
            max_retries=int(g.get("max_retries", 3)),
            logger=logger,
        )
    if embed_fn is None and client is not None and client.available:
        embed_fn = client.embed
    if embed_fn is not None:
        checker.embed_fn = embed_fn

    def try_offline(reason: str) -> tuple[dict[str, Any], OriginalityResult]:
        if not allow_offline:
            raise StoryGenerationError(reason + " Offline fallback is disabled (set ALLOW_OFFLINE_STORY=1 only for tests or local dry runs).")
        candidates = list(offline_candidates or []) + story_bank.offline_story_candidates()
        last_reasons: list[str] = []
        for cand in candidates:
            try:
                story = normalize_story(cand, settings, source="offline_fallback")
            except StoryValidationError as exc:
                last_reasons.append(f"invalid offline story: {exc}")
                continue
            result = checker.check(story, videos)
            if result.ok:
                logger.warning("offline_story_used", reason=reason, title=story["title"])
                return _finalize(story, videos, result), result
            last_reasons.append(f"'{cand.get('title')}' rejected: {'; '.join(result.reasons)}")
        raise StoryGenerationError("Offline story bank is exhausted or rejected: " + " | ".join(last_reasons or [reason]))

    if client is None or not client.available:
        return try_offline("GEMINI_API_KEY is not configured.")

    max_attempts = int(settings["story"].get("max_generation_attempts", 5))
    feedback: list[str] = []
    catalog = config.style_catalog

    for attempt in range(1, max_attempts + 1):
        prompt = build_story_prompt(settings, videos, feedback, catalog, rng)
        logger.info("story_generation_attempt", attempt=attempt, max_attempts=max_attempts, history=len(videos))
        try:
            raw = client.generate_json(prompt, system=SYSTEM_PROMPT)
        except GeminiAuthError as exc:
            raise StoryGenerationError(f"Gemini authentication failed: {exc}") from exc
        except GeminiUnavailableError as exc:
            logger.error("gemini_unavailable", attempt=attempt, error=str(exc))
            if attempt >= 2:
                return try_offline(f"Gemini was unavailable after {attempt} attempts ({exc}).")
            feedback.append("The previous request failed due to a temporary Gemini error; write the story again.")
            continue
        except (GeminiError, Exception) as exc:
            logger.error("gemini_story_error", attempt=attempt, error=f"{type(exc).__name__}: {exc}")
            feedback.append(f"The previous output could not be used ({type(exc).__name__}: {str(exc)[:160]}). Return valid JSON only.")
            continue

        try:
            story = normalize_story(raw, settings, source="gemini")
        except StoryValidationError as exc:
            logger.warning("story_invalid", attempt=attempt, issues=exc.issues[:6])
            feedback.append("Your previous JSON failed validation: " + "; ".join(exc.issues[:8]) + ". Fix every issue, keep the launched premise fresh if needed, and return the complete JSON again.")
            continue

        result = checker.check(story, videos)
        if not result.ok:
            logger.warning("story_rejected_not_original", attempt=attempt, reasons=result.reasons, title=story.get("title"))
            feedback.append(
                f"Your previous story '{story.get('title')}' was REJECTED as insufficiently original: "
                + "; ".join(result.reasons)
                + ". Invent a completely different premise, title, cast, setting, jokes and twist. Do not paraphrase it."
            )
            continue

        logger.info(
            "story_accepted",
            title=story["title"],
            words=story["word_count"],
            scenes=len(story["scenes"]),
            script_similarity=result.script_similarity,
            concept_similarity=result.concept_similarity,
        )
        return _finalize(story, videos, result), result

    raise StoryGenerationError("Gemini did not produce an original, valid story after " + str(max_attempts) + " attempts. Last feedback: " + " | ".join(feedback[-3:]))
