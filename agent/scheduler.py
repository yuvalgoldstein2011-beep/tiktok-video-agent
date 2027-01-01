"""Israel-timezone schedule slots (04:00 and 14:00 Asia/Jerusalem) with DST safety.

A slot is identified by its local wall-clock time: `YYYY-MM-DD-HHMM`.
* Preparation opens `lead_minutes` (240) before the slot; the hourly workflow usually
  prepares the video hours in advance and asks Buffer to publish exactly at slot time.
* If a run happens inside the last 10 minutes before the slot (too late to render in time)
  or after it, publishing is scheduled for `now + late_publish_offset_minutes` (4 min).
* A slot that is still unhandled `late_catchup_minutes` (120) after its time is marked missed.
* A slot that already has a prepared/scheduled/published video is never produced again.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

UTC = timezone.utc


def get_tz(name: str = "Asia/Jerusalem") -> ZoneInfo:
    return ZoneInfo(name)


def _parse_hhmm(value: str) -> dtime:
    hh, mm = value.strip().split(":")
    return dtime(int(hh), int(mm))


def make_slot_id(local_dt: datetime) -> str:
    return f"{local_dt.strftime('%Y-%m-%d')}-{local_dt.strftime('%H%M')}"


def parse_slot_id(slot_id: str, tz_name: str = "Asia/Jerusalem") -> datetime:
    """`2026-03-27-0400` -> aware datetime in the configured timezone (handles DST)."""
    tz = get_tz(tz_name)
    try:
        day_s, hm = slot_id.rsplit("-", 1)
        y, m, d = (int(x) for x in day_s.split("-"))
        hh, mm = int(hm[0:2]), int(hm[2:4])
        return datetime(y, m, d, hh, mm, tzinfo=tz)
    except Exception as exc:
        raise ValueError(f"Invalid slot id '{slot_id}' (expected YYYY-MM-DD-HHMM)") from exc


def slots_for_day(day: date, slot_times: list[str], tz_name: str) -> list[datetime]:
    tz = get_tz(tz_name)
    return [datetime.combine(day, _parse_hhmm(t), tzinfo=tz) for t in slot_times]


def candidate_slots(now_utc: datetime, settings: dict[str, Any], days_back: int = 1, days_ahead: int = 2) -> list[datetime]:
    """All local slot datetimes around `now`, in chronological order."""
    sched = settings["schedule"]
    tz_name = settings["project"]["timezone"]
    tz = get_tz(tz_name)
    now_local = now_utc.astimezone(tz)
    out: list[datetime] = []
    for offset in range(-days_back, days_ahead + 1):
        day = (now_local + timedelta(days=offset)).date()
        out.extend(slots_for_day(day, sched["slots"], tz_name))
    out.sort()
    return out


def publish_due_time(slot_local: datetime, now_utc: datetime, settings: dict[str, Any]) -> datetime:
    """When Buffer should publish: exact slot time when prepared in advance, else now + 4 min."""
    slot_utc = slot_local.astimezone(UTC)
    lead = timedelta(minutes=float(settings["schedule"].get("late_publish_offset_minutes", 4)))
    guard = timedelta(minutes=float(settings["schedule"].get("late_guard_minutes", 10)))
    if slot_utc - now_utc >= guard:
        return slot_utc
    # Round up to the next whole minute so Buffer never receives a dueAt in the past.
    when = now_utc + lead
    when = when.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return when


def evaluate_slots(
    now_utc: datetime,
    settings: dict[str, Any],
    slots_store: dict[str, Any],
    publish: bool = False,
    tracking_since: datetime | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Classify every nearby slot into due / missed / upcoming / done.

    `tracking_since` is when the agent's history was first created: slots whose window had
    already closed before the agent existed are ignored instead of being reported as missed.
    """
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    if tracking_since is not None and tracking_since.tzinfo is None:
        tracking_since = tracking_since.replace(tzinfo=UTC)
    sched = settings["schedule"]
    lead = timedelta(minutes=float(sched.get("lead_minutes", 240)))
    catchup = timedelta(minutes=float(sched.get("late_catchup_minutes", 120)))
    max_attempts = int(sched.get("max_attempts_per_slot", 2))
    result: dict[str, list[dict[str, Any]]] = {"due": [], "missed": [], "upcoming": [], "done": []}

    for slot_local in candidate_slots(now_utc, settings):
        sid = make_slot_id(slot_local)
        slot_utc = slot_local.astimezone(UTC)
        rec = slots_store.get(sid)
        if tracking_since is not None and rec is None and slot_utc + catchup < tracking_since:
            continue  # pre-history slot: the agent did not exist yet, so it cannot have missed it
        status = (rec or {}).get("status")
        attempts = int((rec or {}).get("attempts", 0) or 0)
        entry: dict[str, Any] = {
            "slot_id": sid,
            "slot_local": slot_local.isoformat(),
            "slot_utc": slot_utc.isoformat(),
            "local_label": slot_local.strftime("%Y-%m-%d %H:%M %Z"),
            "record": rec,
        }

        if status in ("scheduled", "published"):
            result["done"].append({**entry, "decision": "done", "reason": f"already {status}"})
            continue
        if status == "prepared" and not publish:
            result["done"].append({**entry, "decision": "done", "reason": "already prepared (dry run)"})
            continue

        past_window = now_utc > slot_utc + catchup
        if past_window:
            if status == "prepared":
                result["done"].append({**entry, "decision": "done", "reason": "prepared but never published in time"})
            elif status == "failed" or (rec and attempts >= max_attempts):
                result["done"].append({**entry, "decision": "done", "reason": "failed attempt(s) exhausted"})
            elif status == "missed":
                result["missed"].append({**entry, "decision": "missed", "reason": "already marked missed"})
            else:
                result["missed"].append({**entry, "decision": "missed", "reason": "window closed without a prepared video"})
            continue

        if rec and attempts >= max_attempts and status == "failed":
            result["done"].append({**entry, "decision": "done", "reason": "max attempts reached"})
            continue

        if now_utc >= slot_utc - lead:
            due_at = publish_due_time(slot_local, now_utc, settings)
            late = (slot_utc - now_utc) < timedelta(minutes=float(sched.get("late_guard_minutes", 10)))
            action = "publish_prepared" if status == "prepared" else ("retry" if status == "failed" else "new")
            result["due"].append(
                {
                    **entry,
                    "decision": "due",
                    "action": action,
                    "due_at_utc": due_at.isoformat(),
                    "late": late,
                    "reason": ("late catch-up: publish at now + offset" if late else "prepare in advance and publish at slot time"),
                }
            )
            continue

        result["upcoming"].append(
            {
                **entry,
                "decision": "upcoming",
                "reason": f"preparation opens {lead.total_seconds() / 3600:.0f}h before the slot",
                "opens_at_utc": (slot_utc - lead).isoformat(),
            }
        )
    return result


def local_label(iso_utc: str | None, tz_name: str = "Asia/Jerusalem") -> str:
    if not iso_utc:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        return dt.astimezone(get_tz(tz_name)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso_utc)


def utc_now() -> datetime:
    return datetime.now(UTC)


def parse_now(value: str | None) -> datetime:
    """For tests / --now: accepts ISO with offset or trailing Z; naive values are UTC."""
    if not value:
        return utc_now()
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)
