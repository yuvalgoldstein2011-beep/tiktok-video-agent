from datetime import date, datetime, timedelta, timezone

import pytest

from agent.scheduler import (
    candidate_slots,
    evaluate_slots,
    local_label,
    make_slot_id,
    parse_now,
    parse_slot_id,
    publish_due_time,
    slots_for_day,
)

UTC = timezone.utc


def test_parse_slot_id_uses_zoneinfo_with_dst(settings):
    # Israel: DST 2026 starts Fri 27 Mar 02:00 -> 03:00 (IDT, UTC+3), ends Sun 25 Oct 02:00 -> 01:00 (IST, UTC+2).
    winter = parse_slot_id("2026-01-15-0400", "Asia/Jerusalem")
    assert winter.utcoffset() == timedelta(hours=2)
    assert winter.astimezone(UTC) == datetime(2026, 1, 15, 2, 0, tzinfo=UTC)
    summer = parse_slot_id("2026-07-01-1400", "Asia/Jerusalem")
    assert summer.utcoffset() == timedelta(hours=3)
    assert summer.astimezone(UTC) == datetime(2026, 7, 1, 11, 0, tzinfo=UTC)
    # The morning of the spring-forward day is already IDT (03:00 local is the first IDT hour).
    assert parse_slot_id("2026-03-27-0400", "Asia/Jerusalem").astimezone(UTC) == datetime(2026, 3, 27, 1, 0, tzinfo=UTC)
    assert parse_slot_id("2026-03-26-0400", "Asia/Jerusalem").astimezone(UTC) == datetime(2026, 3, 26, 2, 0, tzinfo=UTC)
    # The day DST ends: the afternoon slot is back on IST.
    assert parse_slot_id("2026-10-25-1400", "Asia/Jerusalem").astimezone(UTC) == datetime(2026, 10, 25, 12, 0, tzinfo=UTC)
    assert parse_slot_id("2026-10-24-1400", "Asia/Jerusalem").astimezone(UTC) == datetime(2026, 10, 24, 11, 0, tzinfo=UTC)


def test_slots_for_day_and_make_slot_id(settings):
    tz_name = settings["project"]["timezone"]
    slots = slots_for_day(date(2026, 6, 1), settings["schedule"]["slots"], tz_name)
    assert [s.strftime("%H:%M") for s in slots] == ["04:00", "14:00"]
    assert all(s.tzinfo is not None for s in slots)
    assert [make_slot_id(s) for s in slots] == ["2026-06-01-0400", "2026-06-01-1400"]


def test_parse_slot_id_rejects_garbage():
    for bad in ("", "2026-01-01", "nonsense-0400", "2026-13-40-2500"):
        with pytest.raises(ValueError):
            parse_slot_id(bad)


def test_candidate_slots_window_is_chronological(settings):
    now = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)  # 13:00 local
    slots = candidate_slots(now, settings)
    ids = [make_slot_id(s) for s in slots]
    assert ids == sorted(ids)
    assert "2026-05-31-0400" in ids and "2026-06-03-1400" in ids
    assert "2026-06-01-1400" in ids and "2026-06-01-0400" in ids


def test_publish_due_time_exact_or_late(settings):
    slot = parse_slot_id("2026-06-01-1400")  # 11:00 UTC
    early = datetime(2026, 6, 1, 6, 0, tzinfo=UTC)  # 5h before
    assert publish_due_time(slot, early, settings) == datetime(2026, 6, 1, 11, 0, tzinfo=UTC)
    # Inside the 10 minute guard: publish at now + 4 min, rounded up to the next whole minute.
    late = datetime(2026, 6, 1, 10, 55, 20, tzinfo=UTC)
    due = publish_due_time(slot, late, settings)
    assert due == datetime(2026, 6, 1, 11, 0, tzinfo=UTC) and due.second == 0 and due.microsecond == 0
    after = datetime(2026, 6, 1, 11, 20, 45, tzinfo=UTC)
    assert publish_due_time(slot, after, settings) == datetime(2026, 6, 1, 11, 25, tzinfo=UTC)


def test_upcoming_then_due_new(settings):
    # 2026-06-01-1400 is 11:00 UTC; lead is 360 min (quality renders need time) -> opens 05:00 UTC.
    before = evaluate_slots(datetime(2026, 6, 1, 4, 59, tzinfo=UTC), settings, {})
    assert [s["slot_id"] for s in before["due"]] == []
    up = {s["slot_id"]: s for s in before["upcoming"]}
    assert "2026-06-01-1400" in up
    assert up["2026-06-01-1400"]["opens_at_utc"] == "2026-06-01T05:00:00+00:00"
    assert up["2026-06-01-1400"]["decision"] == "upcoming"

    at_open = evaluate_slots(datetime(2026, 6, 1, 5, 7, tzinfo=UTC), settings, {})
    due = {s["slot_id"]: s for s in at_open["due"]}
    assert "2026-06-01-1400" in due
    entry = due["2026-06-01-1400"]
    assert entry["action"] == "new" and entry["late"] is False
    assert entry["due_at_utc"] == "2026-06-01T11:00:00+00:00"
    assert entry["slot_local"] == "2026-06-01T14:00:00+03:00"
    # 08:07 local is more than 2h after the 04:00 slot, so the morning slot is missed, not due.
    assert "2026-06-01-0400" not in due
    assert "2026-06-01-0400" in {s["slot_id"] for s in at_open["missed"]}

    # Inside the 120-minute catch-up window after 04:00 (01:00 UTC) the morning slot is still due,
    # and it is late so Buffer publishes at now + offset (04:35 local = 01:35 UTC, rounded up).
    catchup = evaluate_slots(datetime(2026, 6, 1, 1, 30, 10, tzinfo=UTC), settings, {})
    morning = {s["slot_id"]: s for s in catchup["due"]}["2026-06-01-0400"]
    assert morning["late"] is True and morning["action"] == "new"
    assert morning["due_at_utc"] == "2026-06-01T01:35:00+00:00"


def test_prepared_slot_is_publish_only_and_dry_run_skips_it(settings):
    now = datetime(2026, 6, 1, 7, 30, tzinfo=UTC)
    slots = {"2026-06-01-1400": {"slot_id": "2026-06-01-1400", "status": "prepared", "video_id": "v1"}, "2026-06-01-0400": {"slot_id": "2026-06-01-0400", "status": "missed"}}
    dry = evaluate_slots(now, settings, slots, publish=False)
    assert "2026-06-01-1400" not in [s["slot_id"] for s in dry["due"]]
    done = {s["slot_id"]: s for s in dry["done"]}
    assert "already prepared (dry run)" in done["2026-06-01-1400"]["reason"]

    live = evaluate_slots(now, settings, slots, publish=True)
    entry = {s["slot_id"]: s for s in live["due"]}["2026-06-01-1400"]
    assert entry["action"] == "publish_prepared" and entry["late"] is False
    assert entry["due_at_utc"] == "2026-06-01T11:00:00+00:00"


def test_scheduled_published_and_failed_slots(settings):
    now = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
    slots = {
        "2026-06-01-1400": {"status": "scheduled"},
        "2026-06-01-0400": {"status": "published"},
    }
    res = evaluate_slots(now, settings, slots)
    done = {s["slot_id"]: s for s in res["done"]}
    assert done["2026-06-01-1400"]["reason"] == "already scheduled"
    assert done["2026-06-01-0400"]["reason"] == "already published"
    assert res["due"] == []

    failed_once = {"2026-06-01-1400": {"status": "failed", "attempts": 1, "error": "boom"}}
    res = evaluate_slots(datetime(2026, 6, 1, 7, 30, tzinfo=UTC), settings, failed_once, publish=True)
    entry = {s["slot_id"]: s for s in res["due"]}["2026-06-01-1400"]
    assert entry["action"] == "retry" and entry["record"]["error"] == "boom"

    failed_twice = {"2026-06-01-1400": {"status": "failed", "attempts": 2}}
    res = evaluate_slots(datetime(2026, 6, 1, 7, 30, tzinfo=UTC), settings, failed_twice, publish=True)
    assert "2026-06-01-1400" not in [s["slot_id"] for s in res["due"]]
    assert any(s["slot_id"] == "2026-06-01-1400" and "max attempts" in s["reason"] for s in res["done"])


def test_missed_slots_and_late_catchup_window(settings):
    slots = {s: {"status": "scheduled"} for s in ("2026-06-01-1400",)}
    # 15:30 local (12:30 UTC): the 14:00 slot is 90 min past -> still catch-up-able if unhandled.
    catchup = evaluate_slots(datetime(2026, 6, 1, 12, 30, tzinfo=UTC), settings, {})
    entry = {s["slot_id"]: s for s in catchup["due"]}["2026-06-01-1400"]
    assert entry["late"] is True and entry["due_at_utc"] == "2026-06-01T12:35:00+00:00"
    # 16:10 local (13:10 UTC): 130 min past -> missed.
    late = evaluate_slots(datetime(2026, 6, 1, 13, 10, tzinfo=UTC), settings, {})
    missed = {s["slot_id"]: s for s in late["missed"]}
    assert "2026-06-01-1400" in missed
    assert "2026-06-01-1400" not in [s["slot_id"] for s in late["due"]]
    # A slot that was prepared but never published in the window is closed, not retried forever.
    closed = evaluate_slots(datetime(2026, 6, 1, 13, 30, tzinfo=UTC), settings, {"2026-06-01-1400": {"status": "prepared"}}, publish=True)
    done = {s["slot_id"]: s for s in closed["done"]}
    assert "prepared but never published" in done["2026-06-01-1400"]["reason"]


def test_tracking_since_ignores_slots_from_before_the_agent_existed(settings):
    now = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    fresh = evaluate_slots(now, settings, {}, tracking_since=now)
    assert not any(s["slot_id"] in ("2026-05-31-0400", "2026-05-31-1400", "2026-06-01-0400") for s in fresh["missed"])
    # Slots that are still in their future/catch-up window are unaffected by tracking_since.
    assert "2026-06-01-1400" in [s["slot_id"] for s in fresh["due"]]
    # Without tracking_since the past slots are reported as missed.
    legacy = evaluate_slots(now, settings, {})
    assert "2026-06-01-0400" in [s["slot_id"] for s in legacy["missed"]]


def test_utc_now_and_parse_now_helpers():
    assert parse_now("2026-06-01T11:00:00Z") == datetime(2026, 6, 1, 11, 0, tzinfo=UTC)
    assert parse_now("2026-06-01T14:00:00+03:00") == datetime(2026, 6, 1, 11, 0, tzinfo=UTC)
    assert parse_now("2026-06-01T11:00:00") == datetime(2026, 6, 1, 11, 0, tzinfo=UTC)
    now = parse_now(None)
    assert now.tzinfo == UTC
    assert local_label("2026-06-01T11:00:00+00:00") == "2026-06-01 14:00"
    assert local_label("not-a-date") == "not-a-date"
    assert local_label(None) == "-"
