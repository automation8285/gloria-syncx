"""Find Google Drive for Desktop on this computer and the Gloria Shared Drives inside it.

Nothing here talks to Google. We only look at folders the Google Drive app has mounted, so
access is whatever Google Drive already allows this user. We never create a folder to stand
in for a drive that is missing.
"""

from __future__ import annotations

import os
import string
import sys
from dataclasses import dataclass, field
from pathlib import Path

GLORIA_DRIVE_NAMES = ("Gloria_Brain", "gloria drive ai")
SHARED_DRIVES_NAMES = ("Shared drives", "Shared Drives", "Geteilte Ablagen", "Drive partagés",
                       "Unidades compartidas", "Drive condivisi", "Gedeelde drives")
MY_DRIVE_NAMES = ("My Drive", "Mi unidad", "Meine Ablage", "Mon Drive", "Il mio Drive")


@dataclass
class SharedDrive:
    name: str
    path: Path
    is_gloria: bool


@dataclass
class DriveMount:
    root: Path  # e.g. G:\ or ~/Library/CloudStorage/GoogleDrive-x@y
    label: str
    shared_drives: list[SharedDrive] = field(default_factory=list)

    @property
    def gloria_drives(self) -> list[SharedDrive]:
        return [d for d in self.shared_drives if d.is_gloria]


def is_gloria_name(name: str) -> bool:
    return name.strip().casefold() in {n.casefold() for n in GLORIA_DRIVE_NAMES}


def _safe_is_dir(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False


def _list_dirs(p: Path) -> list[Path]:
    try:
        return sorted((c for c in p.iterdir() if _safe_is_dir(c)), key=lambda c: c.name.casefold())
    except OSError:
        return []


def _mount_from_root(root: Path, label: str) -> DriveMount | None:
    shared_root = next((root / n for n in SHARED_DRIVES_NAMES if _safe_is_dir(root / n)), None)
    has_my_drive = any(_safe_is_dir(root / n) for n in MY_DRIVE_NAMES)
    if shared_root is None and not has_my_drive:
        return None
    m = DriveMount(root=root, label=label)
    if shared_root is not None:
        for d in _list_dirs(shared_root):
            m.shared_drives.append(SharedDrive(d.name, d, is_gloria_name(d.name)))
    return m


def candidate_roots() -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    extra = os.environ.get("SYNCX_DRIVE_ROOTS")  # tests and unusual setups; os.pathsep separated
    if extra:
        out += [(Path(p), p) for p in extra.split(os.pathsep) if p]
    if sys.platform == "win32":
        for letter in string.ascii_uppercase[3:]:  # D: to Z:
            out.append((Path(f"{letter}:\\"), f"{letter}:"))
        home = Path.home()
        for n in ("Google Drive", "My Drive"):
            out.append((home / n, str(home / n)))
    elif sys.platform == "darwin":
        cloud = Path.home() / "Library" / "CloudStorage"
        for d in _list_dirs(cloud):
            if d.name.startswith("GoogleDrive"):
                out.append((d, d.name.replace("GoogleDrive-", "Google Drive ")))
        for d in _list_dirs(Path("/Volumes")):
            if d.name.lower().startswith("googledrive") or d.name.lower() == "google drive":
                out.append((d, d.name))
    return out


def detect() -> list[DriveMount]:
    seen: set[str] = set()
    mounts: list[DriveMount] = []
    for root, label in candidate_roots():
        key = str(root).casefold()
        if key in seen or not _safe_is_dir(root):
            continue
        seen.add(key)
        m = _mount_from_root(root, label)
        if m:
            mounts.append(m)
    return mounts


def gloria_drives(mounts: list[DriveMount] | None = None) -> list[SharedDrive]:
    mounts = detect() if mounts is None else mounts
    return [d for m in mounts for d in m.gloria_drives]


def shared_drive_for(path: str | Path, mounts: list[DriveMount] | None = None) -> SharedDrive | None:
    """The Shared Drive that contains this path, if any."""
    p = _norm(Path(path))
    mounts = detect() if mounts is None else mounts
    for m in mounts:
        for d in m.shared_drives:
            root = _norm(d.path)
            if p == root or root in p.parents:
                return d
    return None


def available(path: str | Path) -> bool:
    """Is the destination reachable right now (Drive running and signed in)?"""
    return _safe_is_dir(Path(path))


def _norm(p: Path) -> Path:
    try:
        return Path(os.path.normcase(os.path.abspath(p)))
    except (OSError, ValueError):
        return p
