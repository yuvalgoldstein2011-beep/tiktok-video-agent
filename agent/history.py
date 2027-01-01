"""Permanent, committed production history (the agent's long-term memory).

`state/history.json` is the single source of truth for:
  * every produced video (script, fingerprints, embedding, files, QA, Buffer post id, status)
  * rejected story candidates
  * schedule slots (so a slot can never be published twice)
  * recent run summaries

History is append-only: videos and rejected candidates are never removed, and every save
is atomic (temp file + fsync + os.replace) so a crashed run can never corrupt it.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
TERMINAL_VIDEO_STATUSES = {"prepared", "scheduled", "published", "failed", "rejected"}
ACTIVE_VIDEO_STATUSES = {"prepared", "scheduled", "published"}
MAX_RUN_LOG = 200

REQUIRED_VIDEO_FIELDS = (
    "video_id",
    "created_at",
    "updated_at",
    "slot_id",
    "scheduled_for_local",
    "scheduled_for_utc",
    "title",
    "script",
    "script_text",
    "summary",
    "concept",
    "characters",
    "scenes",
    "caption",
    "hashtags",
    "file_hash",
    "file_size_bytes",
    "video_path",
    "status",
    "script_fingerprint",
    "semantic_fingerprint",
    "buffer_post_id",
)


class HistoryError(RuntimeError):
    pass


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _empty() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "videos": [],
        "rejected": [],
        "slots": {},
        "runs": [],
    }


class HistoryStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.data: dict[str, Any] = _empty()
        self.load()

    # ------------------------------------------------------------------ io
    def load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            except Exception as exc:  # corrupt file: refuse to silently wipe history
                raise HistoryError(f"History file {self.path} is unreadable: {exc}") from exc
            if not isinstance(raw, dict) or not isinstance(raw.get("videos"), list):
                raise HistoryError(f"History file {self.path} has an unexpected shape")
            base = _empty()
            base.update(raw)
            base.setdefault("rejected", [])
            base.setdefault("slots", {})
            base.setdefault("runs", [])
            self.data = base
        else:
            self.data = _empty()
        return self.data

    def save(self) -> None:
        self.data["updated_at"] = utc_now_iso()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, ensure_ascii=False, indent=1)
        fd, tmp_name = tempfile.mkstemp(prefix=".history-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    # --------------------------------------------------------------- videos
    @property
    def videos(self) -> list[dict[str, Any]]:
        return self.data["videos"]

    @property
    def rejected(self) -> list[dict[str, Any]]:
        return self.data["rejected"]

    @property
    def slots(self) -> dict[str, Any]:
        return self.data["slots"]

    def get_video(self, video_id: str) -> dict[str, Any] | None:
        for rec in self.videos:
            if rec.get("video_id") == video_id:
                return rec
        return None

    def videos_for_slot(self, slot_id: str) -> list[dict[str, Any]]:
        return [v for v in self.videos if v.get("slot_id") == slot_id]

    def active_video_for_slot(self, slot_id: str) -> dict[str, Any] | None:
        """A video already prepared/scheduled/published for this slot (blocks duplicates)."""
        for rec in self.videos_for_slot(slot_id):
            if rec.get("status") in ACTIVE_VIDEO_STATUSES:
                return rec
        return None

    def add_video(self, record: dict[str, Any]) -> dict[str, Any]:
        missing = [f for f in REQUIRED_VIDEO_FIELDS if f not in record]
        if missing:
            raise HistoryError("Video record is missing required fields: " + ", ".join(missing))
        if self.get_video(record["video_id"]):
            raise HistoryError(f"Video {record['video_id']} is already in history")
        if record.get("status") not in TERMINAL_VIDEO_STATUSES:
            raise HistoryError(f"Unknown video status: {record.get('status')}")
        now = utc_now_iso()
        rec = copy.deepcopy(record)
        if not rec.get("created_at"):
            rec["created_at"] = now
        rec["updated_at"] = now
        rec.setdefault("published_at", None)
        rec.setdefault("buffer_asset_id", None)
        rec.setdefault("buffer_channel_id", None)
        rec.setdefault("buffer_due_at_utc", None)
        rec.setdefault("embedding", None)
        rec.setdefault("error", None)
        self.videos.append(rec)
        self.save()
        return rec

    def update_video(self, video_id: str, **fields: Any) -> dict[str, Any]:
        rec = self.get_video(video_id)
        if rec is None:
            raise HistoryError(f"Unknown video {video_id}")
        if "status" in fields and fields["status"] not in TERMINAL_VIDEO_STATUSES:
            raise HistoryError(f"Unknown video status: {fields['status']}")
        for key, value in fields.items():
            if key in ("video_id", "created_at"):
                continue
            rec[key] = copy.deepcopy(value)
        rec["updated_at"] = utc_now_iso()
        self.save()
        return rec

    def add_rejected(self, entry: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        rec = {"rejected_at": now, **copy.deepcopy(entry)}
        # Never keep a full rejected script twice if an identical fingerprint is already stored.
        fp = rec.get("script_fingerprint")
        if fp and any(r.get("script_fingerprint") == fp and r.get("slot_id") == rec.get("slot_id") for r in self.rejected):
            return self.rejected[-1]
        self.rejected.append(rec)
        self.save()
        return rec

    # ---------------------------------------------------------------- slots
    def get_slot(self, slot_id: str) -> dict[str, Any] | None:
        return self.slots.get(slot_id)

    def set_slot(self, slot_id: str, **fields: Any) -> dict[str, Any]:
        current = self.slots.get(slot_id) or {"slot_id": slot_id, "attempts": 0}
        current.update(fields)
        current["slot_id"] = slot_id
        current["updated_at"] = utc_now_iso()
        self.slots[slot_id] = current
        self.save()
        return current

    # ----------------------------------------------------------------- runs
    def add_run(self, entry: dict[str, Any]) -> None:
        self.data["runs"].append(copy.deepcopy(entry))
        if len(self.data["runs"]) > MAX_RUN_LOG:
            self.data["runs"] = self.data["runs"][-MAX_RUN_LOG:]
        self.save()

    # -------------------------------------------------------------- helpers
    def summary(self) -> dict[str, Any]:
        by_status: dict[str, int] = {}
        for rec in self.videos:
            by_status[rec.get("status", "unknown")] = by_status.get(rec.get("status", "unknown"), 0) + 1
        return {
            "videos": len(self.videos),
            "by_status": by_status,
            "rejected": len(self.rejected),
            "slots": len(self.slots),
            "latest_video": self.videos[-1]["video_id"] if self.videos else None,
            "latest_title": self.videos[-1].get("title") if self.videos else None,
            "updated_at": self.data.get("updated_at"),
        }

    def verify(self) -> list[str]:
        """Integrity check used by tests, the CLI and the CI workflow."""
        problems: list[str] = []
        ids = set()
        for rec in self.videos:
            vid = rec.get("video_id")
            if not vid:
                problems.append("video record without video_id")
                continue
            if vid in ids:
                problems.append(f"duplicate video_id {vid}")
            ids.add(vid)
            for field in REQUIRED_VIDEO_FIELDS:
                if field not in rec:
                    problems.append(f"{vid}: missing field {field}")
            if rec.get("status") not in TERMINAL_VIDEO_STATUSES:
                problems.append(f"{vid}: invalid status {rec.get('status')}")
        slot_owner: dict[str, str] = {}
        for rec in self.videos:
            if rec.get("status") in ACTIVE_VIDEO_STATUSES:
                sid = rec.get("slot_id")
                if sid in slot_owner:
                    problems.append(f"slot {sid} has multiple active videos ({slot_owner[sid]}, {rec.get('video_id')})")
                slot_owner[sid] = rec.get("video_id", "?")
        for sid, slot in self.slots.items():
            if slot.get("slot_id") != sid:
                problems.append(f"slot key mismatch for {sid}")
        return problems
