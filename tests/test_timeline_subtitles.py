import math

import pytest

from agent.subtitles import build_ass, build_srt, caption_cues, write_subtitles
from agent.timeline import TimelineError, align_display_words, build_line_cues, build_timeline, check_fit


# ------------------------------------------------------------------ timeline
def test_fake_timeline_contract(fake_timeline, normalized_story, make_config):
    tl = fake_timeline
    config = make_config()
    fps = config.get("video.fps")
    assert tl["fps"] == fps and tl["width"] == 1080 and tl["height"] == 1920
    assert tl["title"] == normalized_story["title"]
    assert tl["audioSrc"] == "audio/master.wav"
    assert tl["styleId"] == "chibi_absurd_pov"
    assert abs(tl["durationInSeconds"] - tl["durationInFrames"] / fps) < 0.001
    assert 80.0 <= tl["durationInSeconds"] <= 90.0
    assert len(tl["scenes"]) == len(normalized_story["scenes"])

    scenes = tl["scenes"]
    assert scenes[0]["startFrame"] == 0
    for i, sc in enumerate(scenes):
        assert sc["index"] == i
        assert sc["endFrame"] > sc["startFrame"]
        assert 2.0 <= (sc["endFrame"] - sc["startFrame"]) / fps <= 13.0
        if i:
            assert sc["startFrame"] == scenes[i - 1]["endFrame"], "scenes must be contiguous"
        assert sc["focus"] in sc["actors"]
        assert 2 <= len(sc["cameraShots"]) <= 4
        assert sc["lines"], "every scene keeps its lines"
        for line in sc["lines"]:
            assert sc["start"] - 1e-6 <= line["start"] < line["end"] <= sc["end"] + 1e-6
            assert line["words"], "lines carry word timings"
            assert all(w["end"] > w["start"] for w in line["words"])

    ec = tl["endCard"]
    assert ec["startFrame"] == tl["contentEndFrame"]
    assert scenes[-1]["endFrame"] <= ec["startFrame"] < ec["endFrame"] == tl["durationInFrames"]
    assert ec["title"] == normalized_story["title"]

    caps = tl["captions"]
    assert len(caps) >= 15
    assert caps == sorted(caps, key=lambda c: (c["start"], c["end"]))
    for a, b in zip(caps, caps[1:]):
        assert a["end"] <= b["start"] + 1e-9, "caption cues never overlap"
        assert a["end"] > a["start"]
    assert all(c["end"] <= ec["start"] + 0.5 for c in caps), "captions finish before/at the end card"
    assert any(c["highlight"] for c in caps), "punchline words are highlighted"
    for c in caps:
        assert len(c["words"]) >= 1 and c["sceneIndex"] >= 0
        assert c["text"].strip()
        assert len(c["text"]) <= 64
        assert c["end"] - c["start"] >= 0.2
    # Every spoken line appears in the captions (no narration is dropped).
    caption_text = " ".join(c["text"] for c in caps).lower()
    for sc in scenes:
        for line in sc["lines"]:
            first = line["text"].split()[0].strip(".,!?;:\"'").lower()
            assert first in caption_text


def test_timeline_contains_all_layout_metadata(fake_timeline):
    layout = fake_timeline["layout"]
    for key in ("lead", "lineGap", "sceneTail", "hold", "endcard", "tailHold", "contentEnd", "total"):
        assert key in layout
    assert layout["endcard"] == round(fake_timeline["endCard"]["end"] - fake_timeline["endCard"]["start"], 3) or abs((fake_timeline["endCard"]["end"] - fake_timeline["endCard"]["start"]) - layout["endcard"]) < 0.05


def test_build_timeline_accepts_custom_audio_src(normalized_story, fake_meta, make_config):
    tl = build_timeline(normalized_story, fake_meta, make_config(), audio_src="")
    assert tl["audioSrc"] == ""


def test_build_timeline_missing_meta_raises(normalized_story, fake_meta, make_config):
    meta = {k: v for k, v in fake_meta.items() if k != "s03_l1"}
    with pytest.raises(TimelineError):
        build_timeline(normalized_story, meta, make_config())


def test_check_fit_detects_too_long_and_too_short(normalized_story, fake_meta, make_config):
    config = make_config()
    ok, total, msg = check_fit(normalized_story, fake_meta, config)
    assert ok and 80.0 <= total <= 90.0 and msg == "ok"

    slow = {k: {**v, "duration": v["duration"] * 1.6} for k, v in fake_meta.items()}
    ok, _total, msg = check_fit(normalized_story, slow, config)
    assert not ok and "too long" in msg.lower()

    fast = {k: {**v, "duration": max(0.2, v["duration"] * 0.35)} for k, v in fake_meta.items()}
    ok, total, _msg = check_fit(normalized_story, fast, config)
    assert ok and total >= 80.0, "short speech is stretched with breathing room to reach the minimum length"

    ok, _total, msg = check_fit(normalized_story, {k: v for k, v in fake_meta.items() if k != "s01_l1"}, config)
    assert not ok and "missing" in msg


def test_align_display_words_restores_script_punctuation():
    words = [{"text": t, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, t in enumerate(["Hello", "world", "it's", "three", "o'clock"])]
    display = align_display_words("Hello, world! It's three o'clock.", words)
    assert [w["text"] for w in display] == ["Hello,", "world!", "It's", "three", "o'clock."]
    assert [w["start"] for w in display] == [w["start"] for w in words]


def test_build_line_cues_chunks_long_sentences_and_marks_highlights():
    words = []
    text = "You just wanted a biscuit at three o'clock but the entire company has opinions about it and nobody will admit who took the last one from the tin"
    for i, w in enumerate(text.split()):
        words.append({"text": w, "start": i * 0.25, "end": i * 0.25 + 0.22})
    line = {"speaker": "you", "text": text, "highlight": ["the last one"], "start": 0.0, "end": len(words) * 0.25}
    cues = build_line_cues(line, words)
    assert len(cues) >= 3, "long line is chunked into readable caption phrases"
    assert all(len(c["words"]) <= 6 for c in cues)
    assert all(len(c["text"]) <= 40 for c in cues)
    hl = [w["text"] for c in cues for w in c["words"] if w["highlight"]]
    assert [h.lower() for h in hl] == ["the", "last", "one"]
    assert sum(1 for c in cues if c["highlight"]) >= 1
    # chunks follow each other in order with readable durations (build_timeline resolves any
    # sub-200ms overlap between neighbouring cues globally, which is covered by the timeline test)
    for a, b in zip(cues, cues[1:]):
        assert a["start"] < b["start"]
        assert a["start"] < a["end"] and b["start"] < b["end"]
        assert a["end"] <= b["start"] + 0.25


def test_validate_timeline_flags_broken_timelines(fake_timeline, make_config):
    from agent.timeline import validate_timeline

    config = make_config()
    assert validate_timeline(fake_timeline, config) == []
    broken = {**fake_timeline, "scenes": [dict(fake_timeline["scenes"][0], endFrame=fake_timeline["scenes"][0]["startFrame"])] + fake_timeline["scenes"][1:]}
    problems = validate_timeline(broken, config)
    assert any("no frames" in p or "gap/overlap" in p for p in problems)
    assert validate_timeline({**fake_timeline, "scenes": []}, config) == ["timeline has no scenes"]


# ----------------------------------------------------------------- subtitles
def test_caption_cues_cover_all_timeline_captions(fake_timeline):
    cues = caption_cues(fake_timeline)
    assert len(cues) == len(fake_timeline["captions"])
    assert cues[0]["start"] == fake_timeline["captions"][0]["start"]
    assert cues[-1]["end"] == max(c["end"] for c in fake_timeline["captions"])
    assert all(c["text"] for c in cues)


def test_srt_output_is_valid(fake_timeline):
    srt = build_srt(fake_timeline)
    blocks = srt.strip().split("\n\n")
    assert len(blocks) == len(fake_timeline["captions"])
    first = blocks[0].splitlines()
    assert first[0] == "1"
    assert first[1].startswith("00:00:") and " --> " in first[1]
    assert first[1].split(" --> ")[0].endswith(",xxx") is False and first[1].count(",") == 2
    assert first[2].strip() == fake_timeline["captions"][0]["text"].strip()
    # last cue ends before 00:02:00,000 for a < 90 s video
    last_times = blocks[-1].splitlines()[1].split(" --> ")
    assert last_times[1].startswith("00:01:")


def test_ass_output_has_styles_and_highlight_overrides(fake_timeline):
    ass = build_ass(fake_timeline)
    assert "[Script Info]" in ass and "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "Style: Default,Montserrat,86" in ass
    assert "Style: Highlight,Montserrat,86" in ass
    assert "PrimaryColour" in ass and "OutlineColour" in ass
    dialogue = [ln for ln in ass.splitlines() if ln.startswith("Dialogue: 0,")]
    assert len(dialogue) == len(fake_timeline["captions"])
    assert any("{\\c&H003FD2FF&}" in ln for ln in dialogue), "highlighted words use the yellow accent override"
    # The renderer wraps captions itself; the ASS sidecar keeps every cue on its logged line.
    assert all("\\N" not in ln for ln in dialogue)
    # No raw braces that would break ASS override parsing.
    for ln in dialogue:
        assert ln.count("{") == ln.count("}")


def test_write_subtitles_writes_srt_and_ass(fake_timeline, tmp_path):
    paths = write_subtitles(fake_timeline, tmp_path / "subs")
    assert paths["srt"].endswith("captions.srt") and paths["ass"].endswith("captions.ass")
    from pathlib import Path

    assert Path(paths["srt"]).read_text(encoding="utf-8").startswith("1\n")
    assert "[Events]" in Path(paths["ass"]).read_text(encoding="utf-8")
