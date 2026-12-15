"""Per-user locations for the database, logs and lock files."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("SYNCX_HOME")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "GloriaWorld" / "SyncX"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "GloriaWorld" / "SyncX"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "gloria-syncx"
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return data_dir() / "syncx.sqlite3"


def log_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def lock_dir() -> Path:
    p = data_dir() / "locks"
    p.mkdir(parents=True, exist_ok=True)
    return p
