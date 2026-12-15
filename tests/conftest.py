import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "syncx-home"
    monkeypatch.setenv("SYNCX_HOME", str(h))
    return h


@pytest.fixture
def gdrive(tmp_path, monkeypatch):
    """A fake Google Drive for Desktop mount with the two Gloria Shared Drives."""
    root = tmp_path / "GoogleDrive"
    (root / "My Drive").mkdir(parents=True)
    for name in ("Gloria_Brain", "gloria drive ai", "Other Team Drive"):
        (root / "Shared drives" / name).mkdir(parents=True)
    team = root / "Shared drives" / "gloria drive ai" / "Team Members"
    for n in ("Amit", "Isha", "Smriti"):
        (team / n).mkdir(parents=True)
    (root / "Shared drives" / "gloria drive ai" / "007_OWNER" / "Inbox").mkdir(parents=True)
    monkeypatch.setenv("SYNCX_DRIVE_ROOTS", str(root))
    return root


@pytest.fixture
def db(home):
    from syncx.db import Database
    d = Database()
    yield d
    d.close()


def make_file(path: Path, content: bytes | str = b"hello", age: float = 60.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    t = time.time() - age
    os.utime(path, (t, t))
    return path
