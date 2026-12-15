"""Cross-process locks, so the window and the background sync never work on the same
connection at the same time. The operating system releases them if a process dies."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths


class LockBusy(Exception):
    pass


class FileLock:
    def __init__(self, name: str, directory: Path | None = None):
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)
        self.path = (directory or paths.lock_dir()) / f"{safe}.lock"
        self._fh = None

    def acquire(self) -> "FileLock":
        fh = open(self.path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            fh.close()
            raise LockBusy(str(self.path)) from e
        self._fh = fh
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()).encode())
            fh.flush()
        except OSError:
            pass
        return self

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()

    @property
    def held(self) -> bool:
        return self._fh is not None

    def __enter__(self) -> "FileLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()


def is_locked(name: str, directory: Path | None = None) -> bool:
    lock = FileLock(name, directory)
    try:
        lock.acquire()
    except LockBusy:
        return True
    lock.release()
    return False
