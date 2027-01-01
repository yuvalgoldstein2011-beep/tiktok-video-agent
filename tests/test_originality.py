import copy

from agent.originality import (
    OriginalityChecker,
    concept_similarity,
    concept_terms,
    concept_text,
    cosine,
    lexical_similarity,
    script_fingerprint,
    semantic_fingerprint,
)
from agent.story_schema import normalize_story


def _synth_story(title: str, premise: str, envs: list[str], lines: list[str], cast: list[str]) -> dict:
    """Small hand-built story (no word-count rules) for originality maths."""
    chars = [{"id": "you", "name": "You", "role": "narrator", "personality": premise, "description": premise}]
    chars += [{"id": c, "name": c.title(), "role": "support", "personality": premise} for c in cast]
    scenes = []
    for i, text in enumerate(lines):
        env = envs[i % len(envs)]
        speaker = "you" if i % 2 == 0 else cast[(i // 2) % len(cast)]
        scenes.append(
            {
                "id": f"s{i + 1:02d}",
                "title": f"{env} beat {i + 1}",
                "environment": env,
                "actors": ["you", speaker] if speaker != "you" else ["you"],
                "focus": speaker,
                "camera_shots": ["wide", "closeup"],
                "lines": [{"speaker": speaker, "text": text}],
            }
        )
    return {
        "title": title,
        "logline": premise,
        "summary": premise,
        "setting": premise,
        "visual_concept": premise,
        "characters": chars,
        "scenes": scenes,
    }


def _history_record(story: dict, video_id: str = "v1", embedding=None) -> dict:
    story = {**story, "script_fingerprint": script_fingerprint(story), "semantic_fingerprint": semantic_fingerprint(story)}
    return {"video_id": video_id, "title": story["title"], "script": story, "script_text": "", "script_fingerprint": story["script_fingerprint"], "semantic_fingerprint": story["semantic_fingerprint"], "embedding": embedding}


THRESH = {"script_similarity_threshold": 0.62, "concept_similarity_threshold": 0.55, "embedding_similarity_threshold": 0.86}


def test_empty_history_accepts_anything(normalized_story):
    res = OriginalityChecker(THRESH).check(normalized_story, [])
    assert res.ok and res.reasons == []
    assert res.script_fingerprint == script_fingerprint(normalized_story)
    assert res.semantic_fingerprint == semantic_fingerprint(normalized_story)
    assert res.nearest_video_id is None


def test_exact_duplicate_is_rejected(normalized_story):
    history = [{"video_id": "v1", "title": normalized_story["title"], "script": normalized_story, "script_text": "", "script_fingerprint": normalized_story["script_fingerprint"], "semantic_fingerprint": semantic_fingerprint(normalized_story)}]
    res = OriginalityChecker(THRESH).check(copy.deepcopy(normalized_story), history)
    assert not res.ok
    assert any("exact script fingerprint" in r for r in res.reasons)
    assert any("semantic story fingerprint" in r for r in res.reasons)
    assert res.script_similarity > 0.99
    assert res.nearest_video_id == "v1"


def test_history_without_script_dict_uses_script_text():
    story = _synth_story("Toast Tax", "A council inspector taxes toast across the street.", ["street", "kitchen"], ["You burnt the toast.", "The inspector demands a form."], ["inspector"])
    from agent.story_schema import script_text

    rec = {"video_id": "old", "title": "Toast Tax", "script_text": script_text(story), "script_fingerprint": "x", "semantic_fingerprint": "y", "story_summary": "toast tax"}
    res = OriginalityChecker(THRESH).check(story, [rec])
    assert res.script_similarity > 0.99
    assert not res.ok


def test_light_paraphrase_is_rejected():
    base = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office", "kitchen"], ["You fill the kettle at nine sharp.", "The kettle refuses to boil.", "A union rep hands you a leaflet about steam rights."], ["rep"])
    para = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office", "kitchen"], ["You fill the kettle at nine sharp.", "The kettle refuses to boil.", "A union rep hands you a leaflet about steam rights!"], ["rep"])
    res = OriginalityChecker(THRESH).check(para, [_history_record(base)])
    assert not res.ok
    assert res.script_similarity > 0.9


def test_same_premise_new_words_is_caught_by_concept_check():
    base = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office", "kitchen"], ["You fill the kettle at nine sharp.", "The kettle refuses to boil."], ["rep"])
    restyled = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office", "kitchen"], ["At dawn the electric jug downed tools and walked out.", "Management panicked and called the regional manager."], ["manager"])
    res = OriginalityChecker(THRESH).check(restyled, [_history_record(base)])
    assert res.concept_similarity >= THRESH["concept_similarity_threshold"]
    assert any("concept similarity" in r for r in res.reasons)
    assert not res.ok


def test_unrelated_story_passes_even_with_similar_style_words():
    base = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office", "kitchen"], ["You fill the kettle at nine sharp.", "The kettle refuses to boil."], ["rep"])
    fresh = _synth_story("Lighthouse Haircut", "A barber opens a salon inside a haunted lighthouse and the fog wants a fringe.", ["harbour", "theatre"], ["The beam sweeps the bay every midnight.", "A gull demands layered curtains over its beak.", "The fog signs the appointment book with salt."], ["gull", "fog"])
    res = OriginalityChecker(THRESH).check(fresh, [_history_record(base)])
    assert res.ok, res.reasons
    assert res.script_similarity < 0.4
    assert res.concept_similarity < THRESH["concept_similarity_threshold"]


def test_embedding_gate_blocks_near_identical_vectors():
    a = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office"], ["You fill the kettle at nine sharp."], ["rep"])
    b = _synth_story("Lighthouse Haircut", "A barber opens a salon inside a haunted lighthouse.", ["harbour"], ["The beam sweeps the bay."], ["gull"])
    vec_prev = [1.0, 0.0, 0.0, 0.0]
    vec_same = [0.99, 0.05, 0.0, 0.0]
    vec_diff = [0.0, 1.0, 0.0, 0.0]
    history = [_history_record(a, embedding=vec_prev)]
    checker = OriginalityChecker(THRESH, embed_fn=lambda _t: vec_same)
    res = checker.check(b, history)
    assert res.embedding_checked and not res.ok
    assert any("embedding similarity" in r for r in res.reasons)
    assert res.embedding == vec_same
    checker2 = OriginalityChecker(THRESH, embed_fn=lambda _t: vec_diff)
    res2 = checker2.check(b, history)
    assert res2.embedding_checked and res2.ok, res2.reasons


def test_embedding_failure_is_non_fatal():
    a = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office"], ["You fill the kettle at nine sharp."], ["rep"])
    b = _synth_story("Lighthouse Haircut", "A barber opens a salon inside a haunted lighthouse.", ["harbour"], ["The beam sweeps the bay."], ["gull"])

    def boom(_text):
        raise RuntimeError("quota exhausted")

    res = OriginalityChecker(THRESH, embed_fn=boom).check(b, [_history_record(a, embedding=[1.0, 0.0])])
    assert res.ok and res.embedding is None and not res.embedding_checked


def test_compare_last_n_limits_history_window():
    a = _synth_story("The Kettle Mutiny", "Every kettle in the office declares a tea break strike.", ["office"], ["You fill the kettle at nine sharp."], ["rep"])
    b = _synth_story("Lighthouse Haircut", "A barber opens a salon inside a haunted lighthouse.", ["harbour"], ["The beam sweeps the bay."], ["gull"])
    checker = OriginalityChecker({**THRESH, "compare_last_n": 1})
    rec_a = _history_record(a, "old")
    rec_b = _history_record(b, "new")
    res = checker.check(copy.deepcopy(a), [rec_a, rec_b])
    assert res.ok, "only the latest video is compared when compare_last_n=1"


def test_concept_helpers():
    story = _synth_story("Lighthouse Haircut", "A barber opens a salon inside a lighthouse.", ["harbour", "harbour", "theatre", "harbour"], ["The beam sweeps the bay."], ["gull"])
    terms = concept_terms(story)
    assert "envseq:harbour" in terms and "lighthouse" in terms
    assert terms == sorted(terms)
    assert semantic_fingerprint(story) == semantic_fingerprint(copy.deepcopy(story))
    assert len(script_fingerprint(story)) == 64
    assert concept_similarity(concept_text(story), concept_text(story)) > 0.99
    assert cosine([1, 0], [0, 1]) == 0.0
    assert cosine([1, 0], [1, 0]) == 1.0
    assert cosine([1], [1, 2]) == 0.0
    assert lexical_similarity("", "") == 0.0
