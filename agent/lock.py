"""Crash-safe single-run lock so two pipelines never work on the same slot twice."""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class LockError(RuntimeError):
    pass


class FileLock:
    """Atomic create-exclusive lock file with stale-lock recovery.

    The pipeline is short-lived (one GitHub Actions job at a time, further serialised by the
    workflow concurrency group). This lock protects manual/local runs from overlapping.
    """

    def __init__(self, path: Path, stale_seconds: float = 5400.0, wait_seconds: float = 20.0):
        self.path = Path(path)
        self.stale_seconds = float(stale_seconds)
        self.wait_seconds = float(wait_seconds)
        self._owned = False
        self._token = f"{os.getpid()}-{int(time.time() * 1000)}"

    def _read_info(self) -> dict[str, Any]:
        try:
            text = self.path.read_text(encoding="utf-8")
            import json

            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _is_stale(self) -> bool:
        try:
            age = time.time() - self.path.stat().st_mtime
        except FileNotFoundError:
            return False
        if age > self.stale_seconds:
            return True
        info = self._read_info()
        pid = info.get("pid")
        if isinstance(pid, int) and pid > 0:
            try:
                os.kill(pid, 0)  # signal 0 only probes existence
            except ProcessLookupError:
                return True
            except PermissionError:
                return False
            except OSError:
                # Windows raises OSError (WinError 87) for a dead PID.
                return True
        return False

    def acquire(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.wait_seconds
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._is_stale():
                    try:
                        self.path.unlink()
                    except FileNotFoundError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    info = self._read_info()
                    raise LockError(
                        f"Another run holds {self.path} (pid={info.get('pid')}, token={info.get('token')}). "
                        "Wait for it to finish or delete the lock file if the process is gone."
                    )
                time.sleep(0.5)
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                import json

                json.dump(
                    {
                        "pid": os.getpid(),
                        "token": self._token,
                        "acquired_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    },
                    fh,
                )
            self._owned = True
            return self

    def release(self) -> None:
        if not self._owned:
            return
        info = self._read_info()
        if info.get("token") in (None, self._token):
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
        self._owned = False

    def __enter__(self) -> "FileLock":
        return self.acquire()

    def __exit__(self, *exc: Any) -> None:
        self.release()
