"""Entry point.

  SyncX                 open the window
  SyncX --background    background sync (started at login)
  SyncX --sync-once     one sync of every connection, then exit
  SyncX --install-schedule / --uninstall-schedule
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="SyncX")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--background", action="store_true")
    g.add_argument("--sync-once", action="store_true")
    g.add_argument("--install-schedule", action="store_true")
    g.add_argument("--uninstall-schedule", action="store_true")
    g.add_argument("--version", action="store_true")
    args, _ = ap.parse_known_args(argv)
    _no_windows_disk_popups()

    from . import __version__, logging_setup

    if args.version:
        print(__version__)
        return 0
    logging_setup.setup("background" if args.background else "syncx")

    if args.background:
        from .background import run
        return run()
    if args.sync_once:
        from .db import Database
        from .engine import SyncEngine
        db = Database()
        key = db.selected_employee_key()
        if not key:
            print("No employee selected yet. Open SyncX first.")
            return 2
        results = SyncEngine(db).run_all(key, trigger="manual")
        for r in results:
            print(r.connection_id, r.status, r.counts)
        return 0 if all(r.status in ("ok", "skipped", "busy") for r in results) else 1
    if args.install_schedule or args.uninstall_schedule:
        from . import scheduler
        ok, msg = scheduler.install() if args.install_schedule else scheduler.uninstall()
        print(msg)
        return 0 if ok else 1

    from .ui.app import run_gui
    return run_gui()


def _no_windows_disk_popups() -> None:
    """Windows: an empty card reader or a removed USB drive must fail at once, not open a hidden
    "Insert a disk" box that blocks the app until someone clicks it."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x8000)  # SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
