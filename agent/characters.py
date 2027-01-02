"""Character normalisation, appearance defaults and unique voice casting."""
from __future__ import annotations

import re
from typing import Any

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
# ElevenLabs voice IDs are short alphanumeric tokens (the narrator voice is in settings).
ELEVENLABS_VOICE_RE = re.compile(r"^[A-Za-z0-9]{16,32}$")

DEFAULT_APPEARANCE: dict[str, Any] = {
    "skin": "#8D5524",
    "shirt": "#FF6B1A",
    "pants": "#3B4A6B",
    "hair": "#231A2B",
    "accent": "#FFFFFF",
    "eyeShadow": "#F48FB1",
    "outfit": "hoodie",
    "hairStyle": "dreads",
    "glasses": False,
    "gender": "male",
    "scale": 1.0,
}

# Verified working Edge TTS voices (probed live against the Edge endpoint).
FEMALE_VOICES = [
    "en-GB-SoniaNeural",
    "en-GB-MaisieNeural",
    "en-GB-LibbyNeural",
    "en-GB-HollieNeural",
    "en-IE-EmilyNeural",
    "en-AU-NatashaNeural",
]
MALE_VOICES = [
    "en-GB-ThomasNeural",
    "en-GB-OliverNeural",
    "en-IE-ConnorNeural",
    "en-AU-WilliamMultilingualNeural",
]
# Edge voices used by supporting characters. en-GB-RyanNeural is reserved for the
# narrator's Edge fallback and is never assigned to another speaker.
CHARACTER_VOICES = MALE_VOICES + FEMALE_VOICES
EDGE_NARRATOR_VOICE = "en-GB-RyanNeural"
ALL_VOICES = [EDGE_NARRATOR_VOICE] + CHARACTER_VOICES

RATE_PATTERN = re.compile(r"^[+-]\d{1,2}%$")


def is_edge_voice(voice: Any) -> bool:
    return isinstance(voice, str) and voice in ALL_VOICES


def is_elevenlabs_voice_id(voice: Any) -> bool:
    return isinstance(voice, str) and bool(ELEVENLABS_VOICE_RE.match(voice))


def is_valid_narrator_voice(voice: Any) -> bool:
    """A narrator is either a verified Edge voice or an ElevenLabs voice ID."""
    return is_edge_voice(voice) or is_elevenlabs_voice_id(voice)

# A small palette of pleasing outfit colours used when a model gives us junk.
FALLBACK_SHIRTS = ["#FF6B1A", "#3D5AFE", "#C2185B", "#00897B", "#F9A825", "#6A1B9A", "#2E7D32", "#D84315"]
FALLBACK_SKINS = ["#F1C27D", "#E0AC69", "#C68642", "#8D5524", "#FFDBAC", "#6B4226"]
FALLBACK_HAIR = ["#231A2B", "#3E2723", "#5D4037", "#C9A227", "#E8E8EE", "#1B1B1F"]


def _hex(value: Any, fallback: str) -> str:
    if isinstance(value, str) and HEX_COLOR.match(value.strip()):
        return value.strip().upper()
    return fallback


def _slug(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", str(value).strip().lower()).strip("_")
    return slug[:24] or fallback


def normalize_appearance(raw: dict[str, Any] | None, settings: dict[str, Any] | None = None, index: int = 0) -> dict[str, Any]:
    """Return a complete, renderer-safe appearance object."""
    raw = raw if isinstance(raw, dict) else {}
    settings = settings or {}
    hair_styles = settings.get("allowed_hair_styles", list(DEFAULT_APPEARANCE["hairStyle"] for _ in [0]) + ["crop", "bun", "bob", "spiky", "quiff", "braids", "bald"])
    outfits = settings.get("allowed_outfits", ["hoodie", "suit", "cassock", "labcoat", "apron", "dress", "jumper", "jacket", "uniform"])

    hair_style = str(raw.get("hairStyle") or raw.get("hair_style") or DEFAULT_APPEARANCE["hairStyle"]).lower().strip()
    if hair_style not in hair_styles:
        hair_style = DEFAULT_APPEARANCE["hairStyle"] if index == 0 else ["crop", "bob", "quiff", "bun", "spiky", "braids"][index % 6]
    outfit = str(raw.get("outfit") or DEFAULT_APPEARANCE["outfit"]).lower().strip()
    if outfit not in outfits:
        outfit = ["hoodie", "suit", "dress", "labcoat", "apron", "jumper", "jacket", "cassock", "uniform"][index % 9]

    gender = str(raw.get("gender") or "").lower().strip()
    if gender not in ("male", "female"):
        gender = "female" if hair_style in ("bob", "bun") or outfit == "dress" else "male"

    try:
        scale = float(raw.get("scale", 1.0))
    except (TypeError, ValueError):
        scale = 1.0

    return {
        "skin": _hex(raw.get("skin"), FALLBACK_SKINS[index % len(FALLBACK_SKINS)]),
        "shirt": _hex(raw.get("shirt"), FALLBACK_SHIRTS[index % len(FALLBACK_SHIRTS)]),
        "pants": _hex(raw.get("pants"), "#3B4A6B"),
        "hair": _hex(raw.get("hair"), FALLBACK_HAIR[index % len(FALLBACK_HAIR)]),
        "accent": _hex(raw.get("accent"), "#FFFFFF"),
        "eyeShadow": _hex(raw.get("eyeShadow") or raw.get("eye_shadow"), "#F48FB1" if gender == "female" else "#6B4F6B"),
        "outfit": outfit,
        "hairStyle": hair_style,
        "glasses": bool(raw.get("glasses", hair_style in ("bun", "bob") and index % 2 == 1)),
        "gender": gender,
        "scale": round(max(0.92, min(1.08, scale)), 3),
    }


def _rate_for(index: int, base_rate: str, narrator_rate: str, is_narrator: bool) -> str:
    if is_narrator:
        return narrator_rate if RATE_PATTERN.match(narrator_rate) else "+6%"
    if not RATE_PATTERN.match(base_rate):
        base_rate = "+5%"
    base = int(base_rate.strip("%+")) if base_rate.lstrip("+").rstrip("%").lstrip("-").isdigit() else 5
    offsets = [0, 2, -1, 1, -2, 3]
    return f"{base + offsets[index % len(offsets)]:+d}%"


def assign_characters(story: dict[str, Any], settings: dict[str, Any], narrator_voice: str, narrator_rate: str) -> dict[str, Any]:
    """Normalise the cast, guarantee the 'you' avatar, and give every speaker a unique voice."""
    story_cfg = settings.get("story", {})
    tts_cfg = settings.get("tts", {})
    # Supporting characters may only use Edge character voices; the narrator's voice is reserved.
    verified = [v for v in tts_cfg.get("verified_voices", CHARACTER_VOICES) if v in CHARACTER_VOICES]
    max_chars = int(story_cfg.get("max_characters", 6))

    raw_chars = story.get("characters")
    if not isinstance(raw_chars, list) or not raw_chars:
        raw_chars = [{"id": "you", "name": "You", "role": "narrator"}]

    cast: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, rc in enumerate(raw_chars[:max_chars]):
        if not isinstance(rc, dict):
            continue
        cid = _slug(rc.get("id") or rc.get("name") or f"char{idx}", f"char{idx}")
        if cid in seen_ids:
            cid = f"{cid}_{idx}"
        seen_ids.add(cid)
        cast.append({**rc, "id": cid, "_index": idx})

    if not any(c["id"] == "you" for c in cast):
        cast.insert(0, {"id": "you", "name": "You", "role": "narrator", "description": "The protagonist and narrator whose day this is.", "_index": -1})
    elif cast[0]["id"] != "you":
        cast.sort(key=lambda c: (c["id"] != "you",))
    # Inserting the guaranteed 'you' avatar must never push the cast over the cap.
    cast = cast[:max_chars]

    fallback_voice = tts_cfg.get("narrator_fallback_voice", EDGE_NARRATOR_VOICE)
    if fallback_voice not in ALL_VOICES:
        fallback_voice = EDGE_NARRATOR_VOICE
    narrator_cfg = tts_cfg.get("narrator_voice", fallback_voice)
    narrator = narrator_voice if is_valid_narrator_voice(narrator_voice) else narrator_cfg
    if not is_valid_narrator_voice(narrator):
        narrator = fallback_voice
    # Reserve both the configured narrator voice and the Edge fallback so no supporting
    # character can ever borrow either one.
    used: set[str] = {narrator, fallback_voice}

    # Pass 1: honour requested voices when they are valid and free.
    chosen: dict[str, str] = {}
    for c in cast:
        if c["id"] == "you":
            chosen[c["id"]] = narrator
            continue
        requested = str(c.get("voice") or "").strip()
        if requested in verified and requested not in used:
            chosen[c["id"]] = requested
            used.add(requested)

    # Pass 2: assign the remaining characters a free voice matching their gender.
    female = [v for v in tts_cfg.get("female_voices", FEMALE_VOICES) if v in ALL_VOICES]
    male = [v for v in tts_cfg.get("male_voices", MALE_VOICES) if v in ALL_VOICES]
    pool_cursor = {"male": 0, "female": 0}
    for c in cast:
        if c["id"] in chosen:
            continue
        appearance = normalize_appearance(c.get("appearance"), settings, max(0, c["_index"]))
        gender = appearance["gender"]
        pool = female if gender == "female" else male
        pick = None
        for _ in range(len(pool)):
            cand = pool[pool_cursor[gender] % len(pool)]
            pool_cursor[gender] += 1
            if cand not in used:
                pick = cand
                break
        if pick is None:  # extremely unlikely: fall back to any unused voice
            pick = next((v for v in ALL_VOICES if v not in used), narrator)
        chosen[c["id"]] = pick
        used.add(pick)

    out: list[dict[str, Any]] = []
    char_rate = tts_cfg.get("character_rate", "+5%")
    for idx, c in enumerate(cast):
        is_narrator = c["id"] == "you"
        appearance = normalize_appearance(c.get("appearance"), settings, max(0, c["_index"]))
        # 'You' is the orange-hoodie hero unless the model gave explicit clothes.
        if is_narrator and not isinstance(c.get("appearance"), dict):
            appearance.update({"outfit": "hoodie", "shirt": "#FF6B1A", "hairStyle": "dreads", "hair": "#231A2B", "skin": "#8D5524", "gender": "male", "glasses": False})
        out.append(
            {
                "id": c["id"],
                "name": str(c.get("name") or ("You" if is_narrator else c["id"].replace("_", " ").title()))[:40],
                "role": str(c.get("role") or ("protagonist / narrator" if is_narrator else "supporting character"))[:80],
                "description": str(c.get("description") or "A distinctive chibi character.")[:400],
                "personality": str(c.get("personality") or "Expressive and memorable.")[:240],
                "voice": chosen[c["id"]],
                "voiceRate": _rate_for(idx, char_rate, narrator_rate, is_narrator),
                "isNarrator": is_narrator,
                "appearance": appearance,
            }
        )
    return {"characters": out}


def voice_summary(characters: list[dict[str, Any]]) -> dict[str, str]:
    return {c["id"]: c["voice"] for c in characters}
