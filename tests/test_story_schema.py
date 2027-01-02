import copy

import pytest

from agent.story_bank import offline_story_candidates
from agent.story_schema import StoryValidationError, count_words, normalize_story, script_text, story_brief, word_tokens


def test_offline_bank_has_one_valid_story(settings):
    cands = offline_story_candidates()
    assert len(cands) == 1
    story = normalize_story(copy.deepcopy(cands[0]), settings, source="offline_fallback")
    assert 200 <= story["word_count"] <= 230
    assert 12 <= len(story["scenes"]) <= 20
    assert story["story_source"] == "offline_fallback"
    assert len(story["characters"]) >= 4
    assert story["characters"][0]["id"] == "you"
    assert len({c["voice"] for c in story["characters"]}) == len(story["characters"])


def test_normalized_story_fields_and_scene_contract(normalized_story, settings):
    s = normalized_story
    for key in ("title", "logline", "summary", "setting", "visual_concept", "caption", "hashtags", "characters", "scenes", "word_count", "script_fingerprint", "style_id"):
        assert s.get(key), f"missing {key}"
    assert s["style_id"] == "chibi_absurd_pov"
    assert count_words(s) == s["word_count"]
    assert script_text(s) == " ".join(line["text"] for sc in s["scenes"] for line in sc["lines"])
    ids = {c["id"] for c in s["characters"]}
    for i, sc in enumerate(s["scenes"], start=1):
        assert sc["id"] == f"s{i:02d}"
        assert sc["environment"] in settings["story"]["allowed_environments"]
        assert 2 <= len(sc["camera_shots"]) <= 4
        assert all(cam in settings["story"]["allowed_cameras"] for cam in sc["camera_shots"])
        assert sc["focus"] in sc["actors"] and len(sc["actors"]) <= 4
        assert set(sc["actors"]) <= ids
        assert sc["lines"], "every scene needs dialogue"
        for line in sc["lines"]:
            assert line["speaker"] in ids
            assert line["emotion"] in settings["story"]["allowed_emotions"]
            assert isinstance(line["highlight"], list) and len(line["highlight"]) <= 4
            # Highlights must be real words from the line.
            line_words = {w.lower() for w in word_tokens(line["text"])}
            for phrase in line["highlight"]:
                assert any(w.lower() in line_words for w in word_tokens(phrase))


def test_hashtags_are_normalised_unique_and_capped(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    raw["hashtags"] = ["3D Animation", "#chibi", "#CHIBI", "", "x", "#" + "a" * 40, "biscuit tok", "#funny"] + [f"#tag{i}" for i in range(30)]
    raw["caption"] = raw["caption"] + " #InlineTag"
    story = normalize_story(raw, settings)
    tags = story["hashtags"]
    assert 7 <= len(tags) <= 12
    assert len({t.lower() for t in tags}) == len(tags)
    assert all(t.startswith("#") and 3 <= len(t) <= 31 and " " not in t for t in tags)
    assert "#chibi" in [t.lower() for t in tags]


def test_bad_environment_and_unknown_speaker_are_rejected(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    raw["scenes"][0]["environment"] = "moon_base"
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    assert any("environment" in issue for issue in exc.value.issues)

    raw = copy.deepcopy(offline_raw_story)
    raw["scenes"][0]["lines"][0]["speaker"] = "ghost"
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    assert any("unknown speaker" in issue for issue in exc.value.issues)


def test_wrong_length_and_scene_count_are_rejected(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    raw["scenes"] = raw["scenes"][:5]
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    issues = " ".join(exc.value.issues)
    assert "scene count" in issues
    assert "word count" in issues

    raw = copy.deepcopy(offline_raw_story)
    raw["title"] = "  "
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    assert any("title" in i for i in exc.value.issues)


def test_missing_scenes_and_non_dict_raise(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    raw["scenes"] = []
    with pytest.raises(StoryValidationError):
        normalize_story(raw, settings)
    with pytest.raises(StoryValidationError):
        normalize_story(["not", "a", "dict"], settings)  # type: ignore[arg-type]


def test_defaults_repair_cameras_mood_props_and_action(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    sc = raw["scenes"][1]
    sc["camera_shots"] = ["impossible_angle"]
    sc["props"] = ["none", "laser_shark", "cake"]
    sc["mood"] = "furious"
    sc["lines"][0]["emotion"] = "mega-angry"
    sc["lines"][0]["action"] = ""
    story = normalize_story(raw, settings)
    s1 = story["scenes"][1]
    assert len(s1["camera_shots"]) >= 2 and all(c in settings["story"]["allowed_cameras"] for c in s1["camera_shots"])
    assert s1["props"] == ["cake"]
    assert s1["mood"] == s1["lines"][0]["emotion"] == "deadpan"
    assert s1["lines"][0]["action"] == "idle"
    assert s1["id"] == "s02"


def test_five_year_old_language_settings_are_present(settings):
    s = settings["story"]
    assert s["audience_age"] == 5
    assert s["max_sentence_words"] == 12
    assert s["max_line_words"] == 18
    # The bundled offline story is written to the same contract.
    from agent.story_schema import simple_language_issues, script_text

    story = normalize_story(copy.deepcopy(offline_story_candidates()[0]), settings)
    for scene in story["scenes"]:
        for line in scene["lines"]:
            assert simple_language_issues(line["text"], s, "offline") == [], line["text"]


def test_sentence_longer_than_twelve_words_is_rejected(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    raw["scenes"][0]["lines"][0]["text"] = (
        "This is a very long and winding sentence that keeps going and going far past what a five year old can follow."
    )
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    issues = " ".join(exc.value.issues)
    assert "sentence has" in issues and "max 12 for a five-year-old" in issues
    assert "scene 1 line 1" in issues


def test_line_longer_than_eighteen_words_is_rejected_even_when_sentences_are_short(settings, offline_raw_story):
    raw = copy.deepcopy(offline_raw_story)
    long_line = " ".join(f"Word{i}." for i in range(19))  # 19 one-word sentences
    raw["scenes"][0]["lines"][0]["text"] = long_line
    with pytest.raises(StoryValidationError) as exc:
        normalize_story(raw, settings)
    issues = " ".join(exc.value.issues)
    assert "line has 19 words (max 18 for a five-year-old)" in issues
    assert "sentence has" not in issues


def test_simple_language_issues_accepts_short_text_and_respects_overrides(settings):
    from agent.story_schema import simple_language_issues

    cfg = {"max_sentence_words": 12, "max_line_words": 18}
    assert simple_language_issues("You see a cake. It is big. You smile.", cfg, "x") == []
    assert simple_language_issues("One two three four five six seven eight nine ten eleven twelve thirteen.", cfg, "x")
    assert simple_language_issues("One. Two. Three.", {"max_sentence_words": 12, "max_line_words": 2}, "x")


def test_fingerprints_are_deterministic(normalized_story, offline_raw_story, settings):
    again = normalize_story(copy.deepcopy(offline_raw_story), settings)
    assert again["script_fingerprint"] == normalized_story["script_fingerprint"]
    assert len(again["script_fingerprint"]) == 64
    brief = story_brief(normalized_story)
    assert brief["title"] == normalized_story["title"]
    assert len(brief["summary"]) <= 320
    assert brief["characters"][0] == "You"
