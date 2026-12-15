"""One-way copy engine: employee folder -> Gloria Shared Drive destination.

Rules: never delete or change a source file, never delete or overwrite a destination file,
never sort or rename by content. Every copied revision gets a durable receipt, so a file
that Gloria's n8n filing has since moved is not copied again.
"""

from __future__ import annotations

import hashlib
import logging
import os
import stat
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import drive
from .db import Connection, Database, Receipt, now_iso
from .locks import FileLock, LockBusy

log = logging.getLogger("syncx.engine")

CHUNK = 1024 * 1024
STABLE_SECONDS = 5.0  # a file must be unchanged this long before it is copied
TEMP_PREFIX = ".syncx-"

IGNORED_NAMES = {"desktop.ini", "thumbs.db", ".ds_store", "icon\r", ".localized"}
IGNORED_PREFIXES = ("~$", ".~lock.", TEMP_PREFIX, "._")
IGNORED_SUFFIXES = (".tmp", ".temp", ".part", ".partial", ".crdownload", ".download", ".swp", ".lock")
IGNORED_DIRS = {".git", "__pycache__", "$recycle.bin", ".trash", ".trashes", "system volume information",
                ".tmp.drivedownload", ".tmp.driveupload", "node_modules"}


def is_ignored_name(name: str) -> bool:
    low = name.lower()
    return low in IGNORED_NAMES or low.startswith(IGNORED_PREFIXES) or low.endswith(IGNORED_SUFFIXES)


@dataclass
class Progress:
    connection_id: str
    total: int = 0
    done: int = 0
    current: str = ""
    state: str = "syncing"  # scanning, syncing, completed, paused, error, drive_disconnected, cancelled
    fraction: float = 0.0  # how far the current file's copy has got (0-1)

    @property
    def percent(self) -> int:
        if self.total == 0:
            return 100 if self.state == "completed" else 0
        return min(100, int((self.done + self.fraction) * 100 / self.total))


@dataclass
class RunResult:
    connection_id: str
    status: str  # ok, partial, error, busy, skipped, drive_disconnected, cancelled, removed
    counts: dict[str, int] = field(default_factory=lambda: dict(seen=0, copied=0, already=0, conflicts=0, errors=0))
    message: str = ""


def sha256_file(path: Path, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise _Cancelled()
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class _Cancelled(Exception):
    pass


class _ConnectionGone(Exception):
    pass


def conflict_name(rel: Path, when: datetime | None = None) -> Path:
    when = when or datetime.now()
    stamp = when.strftime("%Y-%m-%d %H-%M-%S")
    return rel.with_name(f"{rel.stem} (SyncX {stamp}){rel.suffix}")


def _walk(root: Path):
    """Yield (abs_path, rel_path, stat) for regular files, without following links or junctions."""
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError as e:
            log.warning("cannot list %s: %s", d, e)
            continue
        with it:
            for entry in it:
                name = entry.name
                try:
                    if entry.is_symlink() or _is_junction(entry):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if name.lower() not in IGNORED_DIRS and not name.startswith(TEMP_PREFIX):
                            stack.append(Path(entry.path))
                        continue
                    if not entry.is_file(follow_symlinks=False) or is_ignored_name(name):
                        continue
                    st = entry.stat(follow_symlinks=False)
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    p = Path(entry.path)
                    yield p, p.relative_to(root), st
                except OSError as e:
                    log.warning("cannot read %s: %s", entry.path, e)


def _is_junction(entry: os.DirEntry) -> bool:
    try:
        return bool(getattr(entry, "is_junction", lambda: False)())
    except OSError:
        return False


class SyncEngine:
    def __init__(self, db: Database, on_progress: Callable[[Progress], None] | None = None,
                 cancel: threading.Event | None = None, stable_seconds: float = STABLE_SECONDS,
                 lock_dir: Path | None = None):
        self.db = db
        self.on_progress = on_progress or (lambda p: None)
        self.cancel = cancel or threading.Event()
        self.stable_seconds = stable_seconds
        self.lock_dir = lock_dir

    # ---------- public ----------
    def run_connection(self, cid: str, trigger: str = "manual") -> RunResult:
        conn = self.db.connection(cid)
        if conn is None or not conn.active:
            return RunResult(cid, "removed", message="Connection was removed")
        if conn.paused:
            return RunResult(cid, "skipped", message="Connection is paused")
        lock = FileLock(f"conn-{cid}", self.lock_dir)
        try:
            lock.acquire()
        except LockBusy:
            return RunResult(cid, "busy", message="Another sync is already running for this folder")
        try:
            return self._run_locked(conn, trigger)
        finally:
            lock.release()

    def run_all(self, employee_key: str, trigger: str = "scheduled") -> list[RunResult]:
        out = []
        for c in self.db.connections(employee_key):
            if self.cancel.is_set():
                break
            # Re-read each time: the window may have removed or paused it a moment ago.
            if self.db.is_connection_runnable(c.id):
                out.append(self.run_connection(c.id, trigger))
        return out

    # ---------- internals ----------
    def _check_alive(self, cid: str) -> None:
        if self.cancel.is_set():
            raise _Cancelled()
        if not self.db.is_connection_runnable(cid):
            raise _ConnectionGone()

    def _run_locked(self, conn: Connection, trigger: str) -> RunResult:
        res = RunResult(conn.id, "ok")
        src, dst = Path(conn.source_path), Path(conn.dest_path)
        if not drive.available(dst):
            self.db.set_connection_status(conn.id, "drive_disconnected", "Google Drive destination is not reachable")
            self.on_progress(Progress(conn.id, state="drive_disconnected"))
            return RunResult(conn.id, "drive_disconnected", message="Google Drive destination is not reachable")
        if not src.is_dir():
            self.db.set_connection_status(conn.id, "error", "Local folder is missing")
            return RunResult(conn.id, "error", message="Local folder is missing")

        run_id = self.db.start_run(conn.id, trigger)
        self.db.set_connection_status(conn.id, "syncing")
        prog = Progress(conn.id, state="scanning")
        self.on_progress(prog)
        try:
            files = list(_walk(src))
            prog.state = "syncing"
            prog.total = len(files)
            res.counts["seen"] = len(files)
            self.on_progress(prog)
            for abs_path, rel, st in files:
                self._check_alive(conn.id)
                prog.current = str(rel)
                prog.fraction = 0.0
                self._prog = prog
                self.on_progress(prog)
                try:
                    outcome = self._sync_file(conn, abs_path, rel, st, dst)
                except (_Cancelled, _ConnectionGone):
                    raise
                except OSError as e:
                    outcome = "error"
                    log.warning("copy failed %s: %s", abs_path, e)
                    self.db.record_failure(conn.id, rel.as_posix(), f"{type(e).__name__}: {e}")
                    if not drive.available(dst):
                        raise _DriveLost() from e
                if outcome in ("copied",):
                    res.counts["copied"] += 1
                elif outcome == "conflict_copy":
                    res.counts["copied"] += 1
                    res.counts["conflicts"] += 1
                elif outcome in ("already", "matched"):
                    res.counts["already"] += 1
                elif outcome == "error":
                    res.counts["errors"] += 1
                prog.done += 1
                prog.fraction = 0.0
                self.on_progress(prog)
            res.status = "partial" if res.counts["errors"] else "ok"
            status = "error" if res.counts["errors"] else "synced"
            self.db.set_connection_status(conn.id, status, None if status == "synced" else
                                          f"{res.counts['errors']} file(s) failed", synced=True,
                                          copied_delta=res.counts["copied"])
            prog.state = "completed"
        except _Cancelled:
            res.status, res.message, prog.state = "cancelled", "Stopped", "cancelled"
            self.db.set_connection_status(conn.id, "paused" if self.db.connection(conn.id).paused else "pending",
                                          copied_delta=res.counts["copied"])
        except _ConnectionGone:
            res.status, res.message = "removed", "Connection was removed or paused during sync"
            prog.state = "paused"
            c = self.db.connection(conn.id)
            if c is not None and c.active:
                self.db.set_connection_status(conn.id, "paused", copied_delta=res.counts["copied"])
        except _DriveLost:
            res.status, res.message, prog.state = "drive_disconnected", "Google Drive disconnected", "drive_disconnected"
            self.db.set_connection_status(conn.id, "drive_disconnected", res.message, copied_delta=res.counts["copied"])
        except Exception as e:  # last line of defence: record, never crash the scheduler
            log.exception("sync failed")
            res.status, res.message, prog.state = "error", f"{type(e).__name__}: {e}", "error"
            self.db.set_connection_status(conn.id, "error", res.message)
        finally:
            self.db.finish_run(run_id, res.status, res.counts, res.message or None)
            self.on_progress(prog)
        return res

    def _is_stable(self, path: Path, st: os.stat_result) -> bool:
        if time.time() - st.st_mtime < self.stable_seconds:
            return False
        try:
            with open(path, "rb"):
                pass
        except OSError:
            return False  # locked by another program (Office, Photoshop, a download)
        return True

    def _sync_file(self, conn: Connection, src: Path, rel: Path, st: os.stat_result, dst_root: Path) -> str:
        rel_key = rel.as_posix()
        if not self._is_stable(src, st):
            return "pending"
        receipt = self.db.receipt(conn.id, rel_key)
        if receipt and receipt.size == st.st_size and receipt.mtime_ns == st.st_mtime_ns:
            # Copied and verified before. The destination copy may have been moved by
            # Gloria's filing, so we do not look for it again.
            return "already"
        sha = sha256_file(src, self.cancel)
        if receipt and receipt.sha256 == sha:
            self.db.save_receipt(Receipt(conn.id, rel_key, st.st_size, st.st_mtime_ns, sha,
                                         receipt.dest_rel_path, now_iso()), "stat_refresh")
            return "already"
        if receipt is None and self.db.known_sha(conn.id, sha):
            # Same content already copied by this connection under another name (a renamed or
            # duplicated local file). Do not send a second copy.
            self.db.save_receipt(Receipt(conn.id, rel_key, st.st_size, st.st_mtime_ns, sha,
                                         rel_key, now_iso()), "same_content")
            return "already"
        target_rel = rel
        target = dst_root / target_rel
        outcome = "copied"
        if target.exists():
            if target.is_file() and target.stat().st_size == st.st_size and sha256_file(target, self.cancel) == sha:
                self.db.save_receipt(Receipt(conn.id, rel_key, st.st_size, st.st_mtime_ns, sha,
                                             target_rel.as_posix(), now_iso()), "matched")
                return "matched"
            target_rel = conflict_name(rel)
            target = dst_root / target_rel
            n = 2
            while target.exists():
                target_rel = conflict_name(rel).with_name(f"{conflict_name(rel).stem} {n}{rel.suffix}")
                target = dst_root / target_rel
                n += 1
            outcome = "conflict_copy"
        self._check_alive(conn.id)
        self._copy_verified(src, target, sha, st)
        # Source changed while we copied? Keep the copy, but do not record a receipt for it.
        st2 = src.stat()
        if st2.st_size != st.st_size or st2.st_mtime_ns != st.st_mtime_ns:
            return "pending"
        self.db.save_receipt(Receipt(conn.id, rel_key, st.st_size, st.st_mtime_ns, sha,
                                     target_rel.as_posix(), now_iso()), outcome)
        return outcome

    def _copy_verified(self, src: Path, target: Path, sha: str, st: os.stat_result) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f"{TEMP_PREFIX}{uuid.uuid4().hex[:12]}.tmp"
        h = hashlib.sha256()
        total = max(1, st.st_size)
        written = 0
        last = time.monotonic()
        prog = getattr(self, "_prog", None)
        try:
            with open(src, "rb") as fi, open(tmp, "xb") as fo:
                while True:
                    if self.cancel.is_set():
                        raise _Cancelled()
                    b = fi.read(CHUNK)
                    if not b:
                        break
                    h.update(b)
                    fo.write(b)
                    written += len(b)
                    if prog is not None and time.monotonic() - last > 0.2:
                        prog.fraction = min(0.99, written / total)
                        self.on_progress(prog)
                        last = time.monotonic()
                fo.flush()
                os.fsync(fo.fileno())
            if h.hexdigest() != sha:
                raise OSError("Source changed while copying")
            if sha256_file(tmp, self.cancel) != sha:
                raise OSError("Copy verification failed")
            try:
                os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
            except OSError:
                pass
            if target.exists():  # someone created it in the meantime: never overwrite
                raise FileExistsError(str(target))
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


class _DriveLost(Exception):
    pass
