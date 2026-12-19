"""Background sync: runs every 5 minutes, and sooner when watched folders change.

Started at login by Task Scheduler (Windows) or a LaunchAgent (macOS). Only one background
process runs per user; a second one exits at once. Each cycle re-reads the database, so a
connection removed or paused in the window is never synced again.
"""

from __future__ import annotations

import logging
import threading

from .db import Database
from .engine import SyncEngine
from .locks import FileLock, LockBusy

log = logging.getLogger("syncx.background")

DEFAULT_INTERVAL = 300
DEBOUNCE = 20


class Background:
    def __init__(self, db: Database, interval: int | None = None, use_watcher: bool = True):
        self.db = db
        self.interval = interval or int(db.get_setting("interval_seconds", str(DEFAULT_INTERVAL)) or DEFAULT_INTERVAL)
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.use_watcher = use_watcher
        self._observer = None
        self._watched: dict[str, object] = {}

    def run_forever(self) -> int:
        lock = FileLock("background")
        try:
            lock.acquire()
        except LockBusy:
            log.info("background sync already running; exiting")
            return 0
        try:
            self._start_watcher()
            while not self.stop.is_set():
                self.cycle()
                self.wake.wait(self.interval)
                if self.wake.is_set():
                    self.wake.clear()
                    self.stop.wait(DEBOUNCE)  # let a burst of saves settle
            return 0
        finally:
            self._stop_watcher()
            lock.release()

    def cycle(self) -> None:
        if self.db.get_setting("global_paused") == "1":
            return
        key = self.db.selected_employee_key()
        if not key:
            return
        self._refresh_watches(key)
        engine = SyncEngine(self.db, cancel=self.stop)
        for r in engine.run_all(key, trigger="scheduled"):
            log.info("connection %s: %s %s", r.connection_id, r.status, r.counts)

    # ---------- file watching (speed only; the 5-minute scan is the source of truth) ----------
    def _start_watcher(self) -> None:
        if not self.use_watcher:
            return
        try:
            from watchdog.observers import Observer
        except ImportError:
            return
        self._observer = Observer()
        self._observer.daemon = True
        self._observer.start()

    def _stop_watcher(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)

    def _refresh_watches(self, key: str) -> None:
        if self._observer is None:
            return
        from watchdog.events import FileSystemEventHandler

        wake = self.wake

        class Handler(FileSystemEventHandler):
            def on_any_event(self, event):  # noqa: D401
                if not event.is_directory:
                    wake.set()

        # A whole drive is not watched: Windows and apps write to it all the time, so a watch would
        # rescan the drive every few seconds. Its own schedule (every 30 minutes) finds new files.
        wanted = {c.source_path for c in self.db.connections(key) if not c.paused and c.mode != "whole_drive"}
        for path in list(self._watched):
            if path not in wanted:
                try:
                    self._observer.unschedule(self._watched.pop(path))
                except Exception:  # already gone
                    pass
        for path in wanted - set(self._watched):
            try:
                self._watched[path] = self._observer.schedule(Handler(), path, recursive=True)
            except Exception as e:
                log.warning("cannot watch %s: %s", path, e)


def run(db: Database | None = None) -> int:
    db = db or Database()
    bg = Background(db)
    try:
        return bg.run_forever()
    except KeyboardInterrupt:
        return 0
