import json

import pytest

from agent.history import HistoryError, HistoryStore, REQUIRED_VIDEO_FIELDS


def _record(video_id: str = "2026-01-01-0400-aaaaaaaa", slot_id: str = "2026-01-01-0400", status: str = "prepared") -> dict:
    rec = {field: None for field in REQUIRED_VIDEO_FIELDS}
    rec.update(
        {
            "video_id": video_id,
            "slot_id": slot_id,
            "scheduled_for_local": "2026-01-01T04:00:00+02:00",
            "scheduled_for_utc": "2026-01-01T02:00:00+00:00",
            "title": "The Last Jammy Dodger",
            "script": {"title": "The Last Jammy Dodger", "scenes": []},
            "script_text": "You just wanted a biscuit.",
            "summary": "A biscuit mystery.",
            "concept": "biscuit mystery",
            "characters": [{"id": "you"}],
            "scenes": [],
            "caption": "Who ate the last biscuit?",
            "hashtags": ["#Chibi"],
            "file_hash": "a" * 64,
            "file_size_bytes": 1234,
            "video_path": "out/x/final.mp4",
            "status": status,
            "script_fingerprint": "b" * 64,
            "semantic_fingerprint": "c" * 64,
            "buffer_post_id": None,
        }
    )
    return rec


def test_new_store_creates_schema_on_save(tmp_path):
    store = HistoryStore(tmp_path / "state" / "history.json")
    assert store.videos == [] and store.slots == {} and store.rejected == []
    store.set_slot("2026-01-01-0400", status="preparing", attempts=1)
    on_disk = json.loads((tmp_path / "state" / "history.json").read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == 1
    assert on_disk["slots"]["2026-01-01-0400"]["status"] == "preparing"
    assert on_disk["created_at"] and on_disk["updated_at"]
    # atomic write leaves no temp files behind
    assert [p.name for p in (tmp_path / "state").iterdir()] == ["history.json"]


def test_add_video_requires_all_fields_and_valid_status(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    rec = _record()
    del rec["caption"]
    with pytest.raises(HistoryError) as exc:
        store.add_video(rec)
    assert "caption" in str(exc.value)
    bad = _record(status="weird")
    with pytest.raises(HistoryError):
        store.add_video(bad)
    store.add_video(_record())
    with pytest.raises(HistoryError):
        store.add_video(_record())  # duplicate id
    assert store.videos[0]["created_at"] and store.videos[0]["updated_at"]
    assert store.videos[0]["published_at"] is None


def test_history_persists_across_instances_and_never_erases(tmp_path):
    path = tmp_path / "history.json"
    store = HistoryStore(path)
    store.add_video(_record("v1", "2026-01-01-0400"))
    store.add_video(_record("v2", "2026-01-01-1400"))
    store.add_rejected({"slot_id": "2026-01-02-0400", "stage": "story", "reason": "too similar"})
    store.update_video("v1", status="scheduled", buffer_post_id="post_123")
    store.add_run({"run_id": "r1"})

    again = HistoryStore(path)
    assert [v["video_id"] for v in again.videos] == ["v1", "v2"]
    assert again.get_video("v1")["status"] == "scheduled"
    assert again.get_video("v1")["buffer_post_id"] == "post_123"
    assert len(again.rejected) == 1 and again.rejected[0]["reason"] == "too similar"
    assert again.data["runs"][-1]["run_id"] == "r1"
    # Saving again after reload keeps everything.
    again.add_video(_record("v3", "2026-01-02-0400"))
    assert len(HistoryStore(path).videos) == 3


def test_update_video_validates_and_preserves_identity(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    store.add_video(_record("v1"))
    original_created = store.get_video("v1")["created_at"]
    # Identity/timestamp fields cannot be rewritten through update_video.
    updated = store.update_video("v1", status="published", created_at="1999", published_at="2026-01-01T04:00:00Z")
    assert updated["video_id"] == "v1" and updated["created_at"] == original_created
    assert updated["status"] == "published"
    with pytest.raises(HistoryError):
        store.update_video("v1", status="nonsense")
    with pytest.raises(HistoryError):
        store.update_video("missing", status="failed")


def test_active_video_and_slot_idempotency(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    failed = _record("v-failed", "2026-01-01-0400", status="failed")
    rejected = _record("v-rejected", "2026-01-01-0400", status="rejected")
    store.add_video(failed)
    store.add_video(rejected)
    assert store.active_video_for_slot("2026-01-01-0400") is None
    assert len(store.videos_for_slot("2026-01-01-0400")) == 2
    prepared = _record("v-prepared", "2026-01-01-0400", status="prepared")
    store.add_video(prepared)
    assert store.active_video_for_slot("2026-01-01-0400")["video_id"] == "v-prepared"
    # A second active video for the same slot is an integrity violation (duplicate publish risk).
    store.add_video(_record("v-second", "2026-01-01-0400", status="scheduled"))
    problems = store.verify()
    assert any("multiple active videos" in p for p in problems)


def test_slots_merge_fields_and_track_attempts(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    store.set_slot("2026-01-01-0400", status="preparing", attempts=1, stage="story")
    store.set_slot("2026-01-01-0400", status="failed", error="boom", error_stage="render:1")
    slot = store.get_slot("2026-01-01-0400")
    assert slot["attempts"] == 1 and slot["status"] == "failed" and slot["stage"] == "story"
    assert slot["error"] == "boom" and slot["slot_id"] == "2026-01-01-0400" and slot["updated_at"]
    assert store.get_slot("missing") is None


def test_rejected_candidates_are_deduped_by_fingerprint_per_slot(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    store.add_rejected({"slot_id": "s1", "stage": "story", "reason": "similar", "script_fingerprint": "f" * 64})
    store.add_rejected({"slot_id": "s1", "stage": "story", "reason": "similar", "script_fingerprint": "f" * 64})
    assert len(store.rejected) == 1
    store.add_rejected({"slot_id": "s2", "stage": "story", "reason": "similar", "script_fingerprint": "f" * 64})
    store.add_rejected({"slot_id": "s1", "stage": "story", "reason": "different story", "script_fingerprint": "e" * 64})
    assert len(store.rejected) == 3
    assert store.rejected[0]["rejected_at"]


def test_runs_are_capped_at_200(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    for i in range(205):
        store.add_run({"run_id": f"r{i}"})
    assert len(store.data["runs"]) == 200
    assert store.data["runs"][0]["run_id"] == "r5" and store.data["runs"][-1]["run_id"] == "r204"


def test_corrupt_history_is_never_silently_reset(tmp_path):
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(HistoryError):
        HistoryStore(path)
    path.write_text('{"videos": "nope"}', encoding="utf-8")
    with pytest.raises(HistoryError):
        HistoryStore(path)
    assert path.read_text(encoding="utf-8") == '{"videos": "nope"}'


def test_summary_and_verify(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    store.add_video(_record("v1", "s1", "prepared"))
    store.add_video(_record("v2", "s2", "scheduled"))
    store.add_video(_record("v3", "s2", "failed"))
    store.add_rejected({"slot_id": "s3", "stage": "story", "reason": "x"})
    store.set_slot("s1", status="prepared", video_id="v1")
    summary = store.summary()
    assert summary["videos"] == 3
    assert summary["by_status"] == {"prepared": 1, "scheduled": 1, "failed": 1}
    assert summary["rejected"] == 1 and summary["slots"] == 1
    assert summary["latest_video"] == "v3"
    assert store.verify() == []
    store.slots["s1"]["slot_id"] = "wrong"
    assert any("slot key mismatch" in p for p in store.verify())
