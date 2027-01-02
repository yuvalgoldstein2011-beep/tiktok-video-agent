"""Schema validation and normalisation for stories produced by Gemini or the offline bank."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from .characters import assign_characters

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)?")
SLUG_RE = re.compile(r"[^a-z0-9_]+")
SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")
DEFAULT_HASHTAGS = ["#3DAnimation", "#Chibi", "#ShortFilm", "#BritishHumour", "#AIAnimation", "#OriginalAnimation", "#Comedy"]


class StoryValidationError(ValueError):
    """Raised when a candidate story does not meet the format or length contract."""

    def __init__(self, message: str, issues: list[str] | None = None):
        super().__init__(message)
        self.issues = issues or [message]


def word_tokens(text: str) -> list[str]:
    return WORD_RE.findall(text or "")


def count_words(story: dict[str, Any]) -> int:
    return sum(len(word_tokens(line.get("text", ""))) for scene in story.get("scenes", []) for line in scene.get("lines", []))


def script_text(story: dict[str, Any]) -> str:
    """All spoken words in order (what the audience actually hears)."""
    parts = []
    for scene in story.get("scenes", []):
        for line in scene.get("lines", []):
            parts.append(str(line.get("text", "")).strip())
    return " ".join(p for p in parts if p)


def _clean_str(value: Any, limit: int, default: str = "") -> str:
    s = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    return s[:limit] if s else default


def _normalize_hashtags(raw: Any, caption: str) -> list[str]:
    tags: list[str] = []
    source = raw if isinstance(raw, list) else re.findall(r"#\w+", str(raw or "") + " " + caption)
    for t in source:
        tag = re.sub(r"[^A-Za-z0-9_]", "", str(t).lstrip("#"))
        if tag and 2 <= len(tag) <= 30 and f"#{tag}".lower() not in {x.lower() for x in tags}:
            tags.append(f"#{tag}")
    for d in DEFAULT_HASHTAGS:
        if len(tags) >= 7:
            break
        if d.lower() not in {x.lower() for x in tags}:
            tags.append(d)
    return tags[:12]


def simple_language_issues(text: str, story_cfg: dict[str, Any], where: str) -> list[str]:
    """Enforce the measurable part of the five-year-old language contract.

    Vocabulary is guided by the prompt; here we hard-limit spoken sentence length and
    line length so long, winding sentences are rejected and regenerated. The limits are
    configurable under ``settings.story`` (``max_sentence_words`` / ``max_line_words``).
    """
    issues: list[str] = []
    max_sentence = int(story_cfg.get("max_sentence_words", 12))
    max_line = int(story_cfg.get("max_line_words", 18))
    total = len(word_tokens(text))
    if total > max_line:
        issues.append(f"{where}: line has {total} words (max {max_line} for a five-year-old); shorten it")
    for sentence in SENTENCE_SPLIT_RE.split(text):
        n = len(word_tokens(sentence))
        if n > max_sentence:
            snippet = " ".join(sentence.split())[:60]
            issues.append(f"{where}: sentence has {n} words (max {max_sentence} for a five-year-old); split it up ('{snippet}')")
    return issues


def _highlight_list(raw: Any, text: str) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    present = {w.lower() for w in word_tokens(text)}
    out: list[str] = []
    for item in raw:
        phrase = _clean_str(item, 40)
        if not phrase:
            continue
        if all(w.lower() in present for w in word_tokens(phrase)) or any(w.lower() in present for w in word_tokens(phrase)):
            if phrase not in out:
                out.append(phrase)
    return out[:4]


def normalize_story(raw: dict[str, Any], settings: dict[str, Any], source: str = "gemini") -> dict[str, Any]:
    """Validate and normalise a candidate story. Raises StoryValidationError on any hard issue."""
    if not isinstance(raw, dict):
        raise StoryValidationError("Story is not a JSON object")

    story_cfg = settings["story"]
    allowed_envs: list[str] = list(story_cfg["allowed_environments"])
    allowed_props: list[str] = list(story_cfg["allowed_props"])
    allowed_cameras: list[str] = list(story_cfg["allowed_cameras"])
    allowed_emotions: list[str] = list(story_cfg["allowed_emotions"])

    issues: list[str] = []

    title = _clean_str(raw.get("title"), 80)
    logline = _clean_str(raw.get("logline"), 260)
    summary = _clean_str(raw.get("summary") or raw.get("story_summary"), 700)
    setting = _clean_str(raw.get("setting"), 220)
    visual_concept = _clean_str(raw.get("visual_concept"), 400)
    if not title:
        issues.append("missing title")
    if not logline:
        issues.append("missing logline")
    if not setting:
        setting = logline
    if not visual_concept:
        visual_concept = logline

    caption = _clean_str(raw.get("caption"), 1800)
    hashtags = _normalize_hashtags(raw.get("hashtags"), caption)

    cast_story = assign_characters({"characters": raw.get("characters")}, settings, settings["tts"]["narrator_voice"], settings["tts"]["narrator_rate"])
    characters = cast_story["characters"]
    char_ids = {c["id"] for c in characters}

    raw_scenes = raw.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise StoryValidationError("Story has no scenes", issues + ["no scenes"])

    scenes: list[dict[str, Any]] = []
    for idx, rs in enumerate(raw_scenes):
        if not isinstance(rs, dict):
            issues.append(f"scene {idx + 1} is not an object")
            continue
        env = _clean_str(rs.get("environment"), 30).lower()
        if env not in allowed_envs:
            issues.append(f"scene {idx + 1}: environment '{env}' not allowed")
            env = "office"
        raw_lines = rs.get("lines") or rs.get("dialogue") or []
        lines: list[dict[str, Any]] = []
        for raw_line in raw_lines if isinstance(raw_lines, list) else []:
            if not isinstance(raw_line, dict):
                continue
            text = _clean_str(raw_line.get("text"), 240)
            if not text:
                continue
            issues.extend(simple_language_issues(text, story_cfg, f"scene {idx + 1} line {len(lines) + 1}"))
            speaker = _clean_str(raw_line.get("speaker") or raw_line.get("character"), 30).lower()
            speaker = SLUG_RE.sub("_", speaker).strip("_")
            if speaker not in char_ids:
                issues.append(f"scene {idx + 1}: unknown speaker '{speaker}'")
                continue
            emotion = _clean_str(raw_line.get("emotion"), 20).lower()
            if emotion not in allowed_emotions:
                emotion = "deadpan"
            lines.append(
                {
                    "speaker": speaker,
                    "text": text,
                    "emotion": emotion,
                    "action": _clean_str(raw_line.get("action") or raw_line.get("gesture"), 40, "idle").lower(),
                    "highlight": _highlight_list(raw_line.get("highlight"), text),
                }
            )
        if not lines:
            issues.append(f"scene {idx + 1}: no dialogue")
            continue

        speakers_in_scene = []
        for ln in lines:
            if ln["speaker"] not in speakers_in_scene:
                speakers_in_scene.append(ln["speaker"])

        raw_actors = rs.get("actors")
        actors: list[str] = []
        if isinstance(raw_actors, list):
            for a in raw_actors:
                aid = SLUG_RE.sub("_", _clean_str(a, 30).lower()).strip("_")
                if aid in char_ids and aid not in actors:
                    actors.append(aid)
        for sp in speakers_in_scene:
            if sp not in actors and len(actors) < 4:
                actors.append(sp)
        if not actors:
            actors = ["you"]
        actors = actors[:4]
        focus = SLUG_RE.sub("_", _clean_str(rs.get("focus"), 30).lower()).strip("_")
        if focus not in actors:
            focus = next((s for s in speakers_in_scene if s in actors), actors[0])

        shots_raw = rs.get("camera_shots") or rs.get("camera")
        if isinstance(shots_raw, str):
            shots_raw = [shots_raw]
        shots: list[str] = []
        for s in shots_raw if isinstance(shots_raw, list) else []:
            s2 = _clean_str(s, 20).lower().replace("-", "_").replace(" ", "_")
            if s2 in allowed_cameras and s2 not in shots:
                shots.append(s2)
        if not shots:
            shots = ["wide", "closeup"] if idx % 2 == 0 else ["medium", "closeup"]
        while len(shots) < 2:
            shots.append("closeup" if shots[-1] != "closeup" else "medium")
        shots = shots[:4]

        props: list[str] = []
        raw_props = rs.get("props")
        for p in raw_props if isinstance(raw_props, list) else []:
            p2 = _clean_str(p, 24).lower().replace(" ", "_").replace("-", "_")
            if p2 in allowed_props and p2 != "none" and p2 not in props:
                props.append(p2)
        props = props[:3]

        mood = _clean_str(rs.get("mood"), 20).lower()
        if mood not in allowed_emotions:
            mood = lines[0]["emotion"]

        scenes.append(
            {
                "id": f"s{idx + 1:02d}",
                "title": _clean_str(rs.get("title"), 60, f"Scene {idx + 1}"),
                "environment": env,
                "description": _clean_str(rs.get("description"), 500),
                "actors": actors,
                "focus": focus,
                "camera_shots": shots,
                "props": props,
                "animation": _clean_str(rs.get("animation"), 400),
                "mood": mood,
                "lines": lines,
            }
        )

    min_scenes = int(story_cfg.get("min_scenes", 12))
    max_scenes = int(story_cfg.get("max_scenes", 20))
    if not (min_scenes <= len(scenes) <= max_scenes):
        issues.append(f"scene count {len(scenes)} out of range {min_scenes}-{max_scenes}")

    story: dict[str, Any] = {
        "schema_version": 1,
        "style_id": settings["project"]["style_id"],
        "story_source": source,
        "title": title,
        "logline": logline,
        "summary": summary or logline,
        "setting": setting,
        "visual_concept": visual_concept,
        "characters": characters,
        "scenes": scenes,
        "caption": caption,
        "hashtags": hashtags,
    }

    words = count_words(story)
    min_words = int(story_cfg.get("min_words", 208))
    max_words = int(story_cfg.get("max_words", 232))
    if not (min_words <= words <= max_words):
        issues.append(f"spoken word count {words} out of range {min_words}-{max_words}")

    for c in characters:
        if len([x for x in characters if x["voice"] == c["voice"]]) > 1:
            issues.append(f"duplicate voice assigned to {c['id']}")
            break
    if next(c for c in characters if c["id"] == "you")["voice"] != settings["tts"]["narrator_voice"]:
        issues.append("narrator voice mismatch")

    if issues:
        raise StoryValidationError("Story failed validation: " + "; ".join(issues[:8]), issues)

    story["word_count"] = words
    story["script_fingerprint"] = hashlib.sha256(" ".join(script_text(story).lower().split()).encode("utf-8")).hexdigest()
    return story


def story_brief(story: dict[str, Any]) -> dict[str, Any]:
    """Compact view used to tell Gemini what has already been made."""
    return {
        "title": story.get("title", ""),
        "logline": story.get("logline", ""),
        "setting": story.get("setting", ""),
        "summary": story.get("summary", "")[:320],
        "environments": sorted({s.get("environment", "") for s in story.get("scenes", [])}),
        "characters": [c.get("name", "") for c in story.get("characters", [])],
    }
