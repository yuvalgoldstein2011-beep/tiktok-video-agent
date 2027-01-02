import copy
import json
import logging
import random

import pytest
import requests

from agent.config import load_config
from agent.gemini_client import (
    GeminiAuthError,
    GeminiClient,
    GeminiError,
    GeminiFormatError,
    GeminiUnavailableError,
)
from agent.logging_utils import Logger
from agent.story_generator import StoryGenerationError, build_story_prompt, generate_story


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json = json_data
        self.text = text if text else (json.dumps(json_data) if json_data is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._json is None:
            raise ValueError("no json body")
        return self._json


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, data=None, timeout=None):
        body = json
        if data is not None and hasattr(data, "read"):
            body = data.read()
        self.calls.append({"url": url, "headers": headers or {}, "json": json, "body": body, "timeout": timeout})
        if not self.responses:
            raise AssertionError(f"unexpected HTTP call to {url}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def gemini_ok(text):
    return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


def make_client(responses, **kw):
    slept = []
    session = FakeSession(responses)
    client = GeminiClient("test-gemini-key", logger=Logger(quiet=True), session=session, sleep_fn=slept.append, **kw)
    return client, session, slept


# ------------------------------------------------------------------ Gemini HTTP
def test_generate_json_parses_fenced_json_and_sends_expected_payload():
    client, session, _ = make_client([gemini_ok('```json\n{"title": "Toast", "n": 2}\n```')])
    data = client.generate_json("Write a story", system="You are a writer", temperature=0.4, max_tokens=512)
    assert data == {"title": "Toast", "n": 2}
    call = session.calls[0]
    assert call["url"].endswith("/models/gemini-3.5-flash:generateContent")
    assert call["headers"]["x-goog-api-key"] == "test-gemini-key"
    assert "test-gemini-key" not in call["url"]
    gen = call["json"]["generationConfig"]
    assert gen["responseMimeType"] == "application/json" and gen["temperature"] == 0.4 and gen["maxOutputTokens"] == 512
    assert call["json"]["systemInstruction"]["parts"][0]["text"] == "You are a writer"


def test_generate_json_extracts_object_from_prose():
    client, _, _ = make_client([gemini_ok('Here you go:\n{"a": [1, 2, 3]} -- enjoy')])
    assert client.generate_json("x") == {"a": [1, 2, 3]}


def test_not_configured_key_raises_auth_error():
    client = GeminiClient("", logger=Logger(quiet=True))
    assert client.available is False
    with pytest.raises(GeminiAuthError):
        client.generate_json("x")
    assert client.embed("x") is None


def test_404_falls_back_to_next_model():
    client, session, _ = make_client(
        [
            FakeResponse(404, {"error": {"message": "models/gemini-2.5-flash is not found"}}, headers={}),
            gemini_ok('{"ok": true}'),
        ],
        fallback_models=["gemini-flash-latest", "gemini-2.5-flash-lite"],
    )
    assert client.generate_json("x") == {"ok": True}
    assert "gemini-3.5-flash:generateContent" in session.calls[0]["url"]
    assert "gemini-flash-latest:generateContent" in session.calls[1]["url"]


def test_all_models_missing_raises_unavailable():
    client, session, _ = make_client([FakeResponse(404, {}), FakeResponse(404, {})], fallback_models=["gemini-flash-latest"])
    with pytest.raises(GeminiUnavailableError):
        client.generate_json("x")
    assert len(session.calls) == 2


def test_thinking_parts_are_ignored_when_extracting_json():
    resp = FakeResponse(
        200,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "Let me think about the story structure first...", "thought": True},
                            {"text": '{"title": "Toast", "ok": true}'},
                        ]
                    },
                    "finishReason": "STOP",
                }
            ]
        },
    )
    client, _, _ = make_client([resp])
    assert client.generate_json("x") == {"title": "Toast", "ok": True}


def test_503_on_primary_falls_back_to_next_model():
    client, session, _ = make_client(
        [FakeResponse(503, {}, text="busy")] * 3 + [gemini_ok('{"ok": true}')],
        fallback_models=["gemini-3.5-flash-lite"],
        max_retries=3,
    )
    assert client.generate_json("x") == {"ok": True}
    assert len(session.calls) == 4
    assert "gemini-3.5-flash:generateContent" in session.calls[0]["url"]
    assert "gemini-3.5-flash-lite:generateContent" in session.calls[3]["url"]


def test_all_models_unavailable_raises_unavailable():
    client, session, _ = make_client(
        [FakeResponse(503, {}, text="busy")] * 4,
        fallback_models=["gemini-3.5-flash-lite"],
        max_retries=2,
    )
    with pytest.raises(GeminiUnavailableError) as exc:
        client.generate_json("x")
    assert len(session.calls) == 4 and "503" in str(exc.value)


def test_truncated_json_error_reports_finish_reason_and_sizes():
    truncated = '{"title": "A very long story", "scenes": [{"lines": ["one", "two"'
    resp = FakeResponse(
        200,
        {
            "candidates": [{"content": {"parts": [{"text": truncated}]}, "finishReason": "MAX_TOKENS"}],
            "usageMetadata": {"thoughtsTokenCount": 9000, "candidatesTokenCount": 16384},
        },
    )
    client, _, _ = make_client([resp])
    with pytest.raises(GeminiFormatError) as exc:
        client.generate_json("x")
    msg = str(exc.value)
    assert "MAX_TOKENS" in msg and "chars=" in msg and "thoughtTokens=9000" in msg


def test_auth_and_permission_errors_do_not_retry():
    for resp in (FakeResponse(401, {"error": {"message": "unauthorized"}}), FakeResponse(403, {"error": {"message": "forbidden"}}), FakeResponse(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})):
        client, session, slept = make_client([resp])
        with pytest.raises(GeminiAuthError):
            client.generate_json("x")
        assert len(session.calls) == 1 and slept == []


def test_other_400_is_a_plain_error_and_mentions_body():
    client, _, _ = make_client([FakeResponse(400, {"error": {"message": "bad schema"}})])
    with pytest.raises(GeminiError) as exc:
        client.generate_json("x")
    assert not isinstance(exc.value, GeminiAuthError)


def test_429_and_5xx_are_retried_with_backoff_then_succeed():
    client, session, slept = make_client(
        [
            FakeResponse(429, {}, text="rate limited", headers={"Retry-After": "1.5"}),
            FakeResponse(503, {}, text="busy"),
            gemini_ok("recovered"),
        ],
        max_retries=3,
    )
    assert client.generate_text("hi") == "recovered"
    assert len(session.calls) == 3
    assert slept[0] == 1.5 and slept[1] >= 2


def test_retries_exhausted_raises_unavailable():
    client, session, slept = make_client([FakeResponse(500, {}, text="x")] * 3, max_retries=3)
    with pytest.raises(GeminiUnavailableError):
        client.generate_text("hi")
    assert len(session.calls) == 3 and len(slept) == 3


def test_network_exceptions_are_retried():
    client, session, slept = make_client([requests.ConnectionError("reset"), gemini_ok("ok")], max_retries=3)
    assert client.generate_text("hi") == "ok"
    assert len(session.calls) == 2


def test_blocked_or_empty_candidates_raise_format_error():
    client, _, _ = make_client([FakeResponse(200, {"promptFeedback": {"blockReason": "SAFETY"}})])
    with pytest.raises(GeminiFormatError) as exc:
        client.generate_text("x")
    assert "SAFETY" in str(exc.value)
    client, _, _ = make_client([FakeResponse(200, {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]})])
    with pytest.raises(GeminiFormatError) as exc:
        client.generate_text("x")
    assert "MAX_TOKENS" in str(exc.value)
    client, _, _ = make_client([gemini_ok("this is not json at all")])
    with pytest.raises(GeminiFormatError):
        client.generate_json("x")


def test_embed_and_embedding_failure_is_swallowed():
    client, session, _ = make_client([FakeResponse(200, {"embedding": {"values": [0.1, 0.2, 0.3]}})])
    assert client.embed("hello") == [0.1, 0.2, 0.3]
    assert session.calls[0]["url"].endswith("/models/gemini-embedding-001:embedContent")
    failing, _, _ = make_client([FakeResponse(500, {}, text="down")] * 3)
    assert failing.embed("hello") is None


def test_review_frames_sends_inline_jpeg_parts(tmp_path):
    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
    client, session, _ = make_client([gemini_ok('{"pass": true, "score": 88, "issues": []}')])
    verdict = client.review_frames([img, img], "Judge these frames")
    assert verdict == {"pass": True, "score": 88, "issues": []}
    parts = session.calls[0]["json"]["contents"][0]["parts"]
    assert parts[0]["text"] == "Judge these frames"
    assert parts[1]["inlineData"]["mimeType"] == "image/jpeg" and parts[1]["inlineData"]["data"]
    assert session.calls[0]["json"]["generationConfig"]["responseMimeType"] == "application/json"


# ------------------------------------------------------------ story generation
class FakeGemini:
    available = True

    def __init__(self, outputs, embeddings=None):
        self.outputs = list(outputs)
        self.prompts = []
        self.embeddings = list(embeddings) if embeddings is not None else None

    def generate_json(self, prompt, system=None, temperature=None, max_tokens=None):
        self.prompts.append(prompt)
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def embed(self, text):
        return self.embeddings.pop(0) if self.embeddings else None


# 24 new spoken sentences (~215 words) so the fresh story passes the 200-230 word contract.
FRESH_LINES = [
    "You open a barber shop inside a haunted lighthouse.",
    "The fog rolls through the door demanding a tidy fringe.",
    "Nobody warns you about damp customers with strong opinions.",
    "A seagull in a sailor cap insists he booked the first chair.",
    "You sharpen the scissors and the lamp starts to hum.",
    "The fog wants layers, volume and something for the gulls.",
    "Every snip sends a puff of cloud drifting across the bay.",
    "The gull storms back wearing a small blue cape.",
    "He says the fringe is crooked and the tide agrees.",
    "You turn the chair around and the fog has vanished.",
    "Instead a lighthouse beam sits in the mirror, waiting.",
    "It wants a perm for the shipping forecast.",
    "The gull hands out cards to passing boats.",
    "By noon the tide is queued along the harbour wall.",
    "You never asked who actually owns the lighthouse.",
    "The lamp flashes twice, which apparently means next.",
    "You pick up the comb and the whole bay holds its breath.",
    "One snip, and the fog returns with a perfect fringe.",
    "The gull gasps and drops his appointment book.",
    "It turns out the lighthouse has been the client all along.",
    "You take a bow as the beam sweeps across the water.",
    "The gull finally sits down for a trim.",
    "He asks for the same fringe as the fog.",
    "And now you know who books the first appointment.",
]


def _fresh_story(settings):
    """A second, fully different story built from the offline bank (different premise/cast/scenes)."""
    from agent.story_bank import offline_story_candidates

    raw = copy.deepcopy(offline_story_candidates()[0])
    raw["title"] = "The Lighthouse Barber"
    raw["logline"] = "A barber opens a salon inside a haunted lighthouse and the fog demands a fringe."
    raw["summary"] = "At dawn a barber sets up a chair inside a haunted lighthouse. The fog rolls in wanting a haircut, then the gulls form a queue. The lamp gets layered, the fog gets a fringe, and the tide books a perm for next Tuesday."
    raw["setting"] = "A windswept lighthouse on a harbour pier where the fog, gulls and tide all want appointments."
    raw["visual_concept"] = "Salt-spray chibi toy sailors with enormous eyes and huge scissors on a striped lighthouse set."
    raw["caption"] = "A haunted lighthouse barber shop opens at dawn and the fog wants a fringe. Original AI-assisted animation, voices and music made entirely with code. Would you let the fog cut your hair?"
    raw["hashtags"] = ["#Lighthouse", "#Barber", "#Chibi", "#ShortFilm", "#Comedy", "#AIAnimation", "#OriginalAnimation", "#FogLife"]
    raw["characters"] = [
        {"id": "you", "name": "You", "role": "protagonist / narrator", "description": "A chibi barber in a striped apron with towering ginger hair.", "personality": "Earnest and scissor-happy.", "appearance": {"skin": "#F1C27D", "shirt": "#00BCD4", "pants": "#263238", "hair": "#E65100", "accent": "#FFFFFF", "outfit": "apron", "hairStyle": "bob", "glasses": False, "gender": "female", "scale": 1.0}},
        {"id": "fog", "name": "The Fog", "role": "customer", "description": "A rolling cloud of fog with a single enormous eye and a comb.", "personality": "Moody, damp, particular about layers.", "appearance": {"skin": "#ECEFF1", "shirt": "#CFD8DC", "pants": "#90A4AE", "hair": "#FFFFFF", "accent": "#80DEEA", "outfit": "jumper", "hairStyle": "bald", "glasses": True, "gender": "male", "scale": 1.04}},
        {"id": "gull", "name": "Gilbert Gull", "role": "queue enforcer", "description": "A chibi seagull in a sailor cap.", "personality": "Bossy and impatient.", "appearance": {"skin": "#FFFFFF", "shirt": "#1E88E5", "pants": "#0D47A1", "hair": "#FFEB3B", "accent": "#1565C0", "outfit": "uniform", "hairStyle": "quiff", "glasses": False, "gender": "male", "scale": 0.96}},
    ]
    envs = ["harbour", "street", "theatre", "cafe", "office", "kitchen", "gym"]
    scenes = []
    for i, sc in enumerate(raw["scenes"]):
        sc = dict(sc)
        sc["title"] = f"Lighthouse beat {i + 1}"
        sc["environment"] = envs[i % len(envs)]
        sc["description"] = "A chibi lighthouse set with fog drifting across the boards and a barber chair under the lamp."
        sc["animation"] = "The fog swirls, the gull flaps and points at the barber chair while the lamp sweeps the room."
        sc["props"] = []
        first_speaker = "you" if i % 2 == 0 else ("fog" if i % 4 == 1 else "gull")
        lines = [{"speaker": first_speaker, "text": FRESH_LINES[i], "emotion": "deadpan", "action": "point", "highlight": []}]
        actors = ["you"] if first_speaker == "you" else ["you", first_speaker]
        if i < 7:
            second_speaker = "gull" if first_speaker == "fog" else "fog"
            lines.append({"speaker": second_speaker, "text": FRESH_LINES[17 + i], "emotion": "excited", "action": "wave", "highlight": []})
            if second_speaker not in actors:
                actors.append(second_speaker)
        sc["actors"] = actors
        sc["focus"] = first_speaker
        sc["lines"] = lines
        scenes.append(sc)
    raw["scenes"] = scenes
    return raw


def test_build_story_prompt_includes_history_and_constraints(settings, normalized_story):
    prompt0 = build_story_prompt(settings, [], None, None, random.Random(7))
    assert "This is episode one" in prompt0 and "Total spoken words" in prompt0
    assert "200 to 230" in prompt0
    prompt1 = build_story_prompt(settings, [{"script": normalized_story}], ["too similar to episode one"], None, random.Random(7))
    assert "PREVIOUS EPISODES" in prompt1 and "The Last Jammy Dodger" in prompt1
    assert "too similar to episode one" in prompt1
    assert "chibi_absurd_pov" in prompt1


def test_story_prompt_enforces_five_year_old_language(settings, repo_root):
    catalog = json.loads((repo_root / "config" / "style-catalog.json").read_text(encoding="utf-8-sig"))
    prompt = build_story_prompt(settings, [], None, catalog, random.Random(7))
    assert "five-year-old" in prompt
    assert "NEVER write a sentence longer than 12 words" in prompt
    assert "at most 18 words" in prompt
    assert "only everyday words a bright five-year-old knows" in prompt
    assert "No idioms" in prompt
    assert "one idea per sentence" in prompt.lower()
    # The style bible itself carries the simple-language contract.
    formula = json.dumps(catalog["story_formula"])
    assert "Five-year-old-friendly" in formula and "never more than 12 words" in formula
    from agent.story_generator import SYSTEM_PROMPT

    assert "five-year-old" in SYSTEM_PROMPT and "short sentences" in SYSTEM_PROMPT
    assert "bloody hell" not in SYSTEM_PROMPT


def test_generate_story_applies_runtime_narrator_override(make_config, clean_env):
    from agent.story_generator import _effective_settings

    clean_env.setenv("TTS_NARRATOR_VOICE", "en-GB-SoniaNeural")
    cfg = make_config()
    eff = _effective_settings(cfg)
    assert eff["tts"]["narrator_voice"] == "en-GB-SoniaNeural"
    assert cfg.settings["tts"]["narrator_voice"] == "Cx1u6YPIa1SPiAbYj3gJ", "config settings must not be mutated"

    # A story generated under the runtime override casts 'you' with the overridden voice.
    fake = FakeGemini([_fresh_story(cfg.settings)])
    story, _ = generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=False)
    you = next(c for c in story["characters"] if c["id"] == "you")
    assert you["voice"] == "en-GB-SoniaNeural"


def test_generate_story_offline_fallback_requires_opt_in(make_config, settings):
    from agent.story_schema import normalize_story

    cfg = make_config()
    logger = Logger(quiet=True)
    with pytest.raises(StoryGenerationError) as exc:
        generate_story(cfg, [], logger, allow_offline=False)
    assert "GEMINI_API_KEY" in str(exc.value)

    story, result = generate_story(cfg, [], logger, allow_offline=True)
    assert story["story_source"] == "offline_fallback"
    assert story["title"] == "The Last Jammy Dodger"
    assert story["originality"]["script_similarity"] == 0.0
    assert story["semantic_fingerprint"] and story["concept_terms"] and story["script_fingerprint"]
    assert story["embedding"] is None or isinstance(story["embedding"], list)

    # The same offline story in history is rejected, and the bank is then exhausted.
    prior = {"video_id": "v1", "title": story["title"], "caption": story["caption"], "script": story, "script_fingerprint": story["script_fingerprint"], "semantic_fingerprint": story["semantic_fingerprint"]}
    with pytest.raises(StoryGenerationError) as exc:
        generate_story(cfg, [prior], logger, allow_offline=True)
    assert "exhausted or rejected" in str(exc.value)
    assert normalize_story is not None


def test_generate_story_keeps_offline_story_off_when_flag_comes_from_config(make_config):
    cfg = make_config(allow_offline_story=True)
    story, _ = generate_story(cfg, [], Logger(quiet=True))
    assert story["story_source"] == "offline_fallback"


def test_generate_story_rejects_duplicate_then_accepts_fresh_one(make_config, normalized_story, offline_raw_story):
    cfg = make_config()
    logger = Logger(quiet=True)
    prior = {"video_id": "v1", "title": normalized_story["title"], "caption": normalized_story["caption"], "script": normalized_story, "script_fingerprint": normalized_story["script_fingerprint"], "semantic_fingerprint": normalized_story["semantic_fingerprint"]}
    fake = FakeGemini([copy.deepcopy(offline_raw_story), _fresh_story(cfg.settings)])
    story, result = generate_story(cfg, [prior], logger, client=fake, allow_offline=False)
    assert result.ok and story["title"] == "The Lighthouse Barber"
    assert len(fake.prompts) == 2
    assert "REJECTED as insufficiently original" in fake.prompts[1]
    assert story["originality"]["script_similarity"] < 0.62
    assert story["caption"] != normalized_story["caption"], "captions must be unique"


def test_generate_story_retries_invalid_json_output(make_config):
    cfg = make_config()
    fake = FakeGemini([{"title": "", "scenes": []}, _fresh_story(cfg.settings)])
    story, _ = generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=False)
    assert story["title"] == "The Lighthouse Barber"
    assert "failed validation" in fake.prompts[1]


def test_generate_story_gives_up_after_max_attempts(make_config):
    cfg = make_config({"story.max_generation_attempts": 2})
    fake = FakeGemini([RuntimeError("garbled"), RuntimeError("garbled again")])
    with pytest.raises(StoryGenerationError) as exc:
        generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=False)
    assert "2 attempts" in str(exc.value)
    assert len(fake.prompts) == 2


def test_generate_story_auth_error_is_fatal(make_config):
    cfg = make_config()
    fake = FakeGemini([GeminiAuthError("bad key")])
    with pytest.raises(StoryGenerationError) as exc:
        generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=True)
    assert "authentication" in str(exc.value).lower()


def test_generate_story_unavailable_falls_back_only_when_allowed(make_config):
    cfg = make_config()
    fake = FakeGemini([GeminiUnavailableError("503"), GeminiUnavailableError("503 again")])
    with pytest.raises(StoryGenerationError):
        generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=False)
    fake = FakeGemini([GeminiUnavailableError("503"), GeminiUnavailableError("503 again")])
    story, _ = generate_story(cfg, [], Logger(quiet=True), client=fake, allow_offline=True)
    assert story["story_source"] == "offline_fallback"


def test_generate_story_embeds_and_passes_vectors_to_checker(make_config, normalized_story):
    cfg = make_config()
    prior = {"video_id": "v1", "title": normalized_story["title"], "caption": "old caption", "script": normalized_story, "script_fingerprint": normalized_story["script_fingerprint"], "semantic_fingerprint": normalized_story["semantic_fingerprint"], "embedding": [1.0, 0.0, 0.0]}
    # Every attempt is semantically near-identical to the prior episode, so all are rejected.
    fake = FakeGemini([_fresh_story(cfg.settings) for _ in range(5)], embeddings=[[0.99, 0.01, 0.0]] * 5)
    with pytest.raises(StoryGenerationError) as exc:
        generate_story(cfg, [prior], Logger(quiet=True), client=fake, allow_offline=False)
    assert "embedding similarity" in str(exc.value)
    fake = FakeGemini([_fresh_story(cfg.settings)], embeddings=[[0.0, 1.0, 0.0]])
    story, _ = generate_story(cfg, [prior], Logger(quiet=True), client=fake, allow_offline=False)
    assert story["embedding"] == [0.0, 1.0, 0.0]
    assert story["originality"]["embedding_checked"] is True


def test_duplicate_caption_is_made_unique(make_config, normalized_story):
    cfg = make_config()
    prior = {"video_id": "v1", "title": "x", "caption": "A haunted lighthouse barber shop opens at dawn and the fog wants a fringe. Original AI-assisted animation, voices and music made entirely with code. Would you let the fog cut your hair?"[:120], "script": normalized_story, "script_fingerprint": normalized_story["script_fingerprint"], "semantic_fingerprint": normalized_story["semantic_fingerprint"]}
    fake = FakeGemini([_fresh_story(cfg.settings)])
    story, _ = generate_story(cfg, [prior], Logger(quiet=True), client=fake, allow_offline=False)
    assert "New episode: The Lighthouse Barber." in story["caption"]
