from agent.characters import ALL_VOICES, CHARACTER_VOICES, EDGE_NARRATOR_VOICE, assign_characters, is_valid_narrator_voice, normalize_appearance, voice_summary


def test_assign_characters_gives_every_character_a_unique_voice(settings):
    raw = {
        "characters": [
            {"id": "you", "name": "You", "appearance": {"outfit": "hoodie"}},
            {"id": "barry", "name": "Barry", "appearance": {"gender": "male", "outfit": "suit"}},
            {"id": "patricia", "name": "Patricia", "appearance": {"gender": "female", "outfit": "suit"}},
            {"id": "dr_nettle", "name": "Dr Nettle", "appearance": {"gender": "female", "outfit": "labcoat"}},
            {"id": "nan", "name": "Nan", "appearance": {"gender": "female", "outfit": "jumper"}},
            {"id": "vicar", "name": "Vicar", "appearance": {"gender": "male", "outfit": "cassock"}},
        ]
    }
    narrator_voice = settings["tts"]["narrator_voice"]
    cast = assign_characters(raw, settings, narrator_voice, settings["tts"]["narrator_rate"])["characters"]
    voices = [c["voice"] for c in cast]
    assert len(voices) == len(set(voices)), "every speaker must have a distinct voice"
    assert all(v in ALL_VOICES or is_valid_narrator_voice(v) for v in voices)
    assert cast[0]["id"] == "you"
    # Default narrator voice is the owner's ElevenLabs voice (Cavendish); supporting
    # characters stay on the free Edge pool.
    assert narrator_voice == "Cx1u6YPIa1SPiAbYj3gJ"
    assert cast[0]["voice"] == narrator_voice
    assert cast[0]["voiceRate"] == "+6%"
    assert cast[0]["isNarrator"] is True
    assert all(c["isNarrator"] is False for c in cast[1:])
    assert all(c["voice"] in CHARACTER_VOICES for c in cast[1:])
    assert EDGE_NARRATOR_VOICE not in voices
    # Requested-aware gender pool: women get female voices, men get male voices.
    assert cast[2]["voice"] in settings["tts"]["female_voices"]
    assert cast[1]["voice"] in settings["tts"]["male_voices"]
    assert voice_summary(cast)["you"] == narrator_voice


def test_edge_narrator_fallback_voice_is_reserved(settings):
    assert is_valid_narrator_voice("en-GB-RyanNeural")
    assert is_valid_narrator_voice("Cx1u6YPIa1SPiAbYj3gJ")
    assert not is_valid_narrator_voice("not-a-real-voice")
    raw = {"characters": [{"id": "you"}, {"id": "a", "voice": "en-GB-RyanNeural", "appearance": {"gender": "male"}}]}
    cast = assign_characters(raw, settings, "Cx1u6YPIa1SPiAbYj3gJ", "+6%")["characters"]
    by_id = {c["id"]: c["voice"] for c in cast}
    assert by_id["you"] == "Cx1u6YPIa1SPiAbYj3gJ"
    assert by_id["a"] != EDGE_NARRATOR_VOICE


def test_requested_voice_is_honoured_but_never_duplicated(settings):
    raw = {
        "characters": [
            {"id": "you"},
            {"id": "a", "voice": "en-GB-ThomasNeural", "appearance": {"gender": "male"}},
            {"id": "b", "voice": "en-GB-ThomasNeural", "appearance": {"gender": "male"}},
            {"id": "c", "voice": "en-GB-RyanNeural", "appearance": {"gender": "male"}},  # narrator's voice is reserved
        ]
    }
    cast = assign_characters(raw, settings, "en-GB-RyanNeural", "+6%")["characters"]
    voices = [c["voice"] for c in cast]
    assert len(voices) == len(set(voices))
    assert voices == [c["voice"] for c in cast]
    by_id = {c["id"]: c["voice"] for c in cast}
    assert by_id["a"] == "en-GB-ThomasNeural"
    assert by_id["b"] != "en-GB-ThomasNeural"
    assert by_id["c"] != "en-GB-RyanNeural"


def test_missing_you_character_is_inserted_and_duplicate_ids_are_fixed(settings):
    raw = {"characters": [{"id": "Barry From Accounts"}, {"id": "barry_from_accounts"}, {"id": "barry from accounts"}]}
    cast = assign_characters(raw, settings, "en-GB-RyanNeural", "+6%")["characters"]
    ids = [c["id"] for c in cast]
    assert ids[0] == "you"
    assert len(ids) == len(set(ids))
    voices = [c["voice"] for c in cast]
    assert len(voices) == len(set(voices))


def test_cast_is_capped_and_narrator_falls_back_to_configured_voice(settings):
    raw = {"characters": [{"id": f"c{i}"} for i in range(12)]}
    cast = assign_characters(raw, settings, "not-a-real-voice", "+6%")["characters"]
    assert len(cast) <= settings["story"]["max_characters"]
    assert cast[0]["id"] == "you"
    assert cast[0]["voice"] == settings["tts"]["narrator_voice"]


def test_normalize_appearance_repairs_junk_and_clamps_scale(settings):
    app = normalize_appearance(
        {"skin": "not-a-colour", "shirt": "#abc", "outfit": "spacesuit", "hairStyle": "mohawk", "gender": "robot", "scale": 9, "glasses": 1},
        settings["story"],
        index=2,
    )
    assert app["skin"].startswith("#") and len(app["skin"]) == 7
    assert app["shirt"].startswith("#") and len(app["shirt"]) == 7
    assert app["outfit"] in settings["story"]["allowed_outfits"]
    assert app["hairStyle"] in settings["story"]["allowed_hair_styles"]
    assert app["gender"] in ("male", "female")
    assert app["scale"] == 1.08
    assert app["glasses"] is True
    low = normalize_appearance({"scale": 0.1}, settings["story"], index=1)
    assert low["scale"] == 0.92


def test_normalize_appearance_keeps_valid_values(settings):
    raw = {"skin": "#8d5524", "shirt": "#FF6B1A", "pants": "#3B4A6B", "hair": "#231A2B", "accent": "#FFFFFF", "eyeShadow": "#6B4F6B", "outfit": "hoodie", "hairStyle": "dreads", "glasses": False, "gender": "male", "scale": 0.97}
    app = normalize_appearance(raw, settings["story"], index=0)
    assert app["skin"] == "#8D5524"
    assert app["outfit"] == "hoodie" and app["hairStyle"] == "dreads"
    assert app["scale"] == 0.97
