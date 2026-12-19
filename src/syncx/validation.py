"""Checks for a folder connection before it is saved. Every problem becomes a plain message,
never an exception in the window."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import drive
from .db import Connection


@dataclass
class ValidationResult:
    ok: bool
    message: str = ""
    source: Path | None = None
    dest: Path | None = None
    shared_drive: str | None = None


def _clean(raw: str | os.PathLike | None) -> Path | None:
    if raw is None:
        return None
    text = str(raw).strip().strip('"').strip("'")
    if not text:
        return None
    try:
        return Path(os.path.abspath(os.path.expanduser(text)))
    except (OSError, ValueError):
        return None


def _key(p: Path) -> Path:
    try:
        return Path(os.path.normcase(os.path.realpath(p)))
    except (OSError, ValueError):
        return Path(os.path.normcase(str(p)))


def _inside(child: Path, parent: Path) -> bool:
    c, p = _key(child), _key(parent)
    return c == p or p in c.parents


def can_read(p: Path) -> bool:
    try:
        next(iter(os.scandir(p)), None)
        return os.access(p, os.R_OK)
    except OSError:
        return False


def can_write(p: Path) -> bool:
    try:
        fd, name = tempfile.mkstemp(prefix=".syncx-check-", dir=p)
        os.close(fd)
        os.remove(name)
        return True
    except OSError:
        return False


def own_inbox_problem(dest: Path, shared_root: Path, employee_key: str | None) -> str | None:
    """Members may copy only into Team Members/<own name>/Inbox, owners only into 007_OWNER/Inbox.
    Gloria's filing reads files from these Inboxes only, so anything else would never be filed."""
    from .employees import by_key, suggested_destination_parts

    emp = by_key(employee_key)
    if emp is None:
        return None
    inbox = shared_root.joinpath(*suggested_destination_parts(emp))
    if _inside(dest, inbox):
        return None
    where = " > ".join(suggested_destination_parts(emp))
    return f"Choose your own Inbox: {where} in the Gloria Shared Drive. Files anywhere else are not filed."


def _in_google_drive(p: Path, mounts: list[drive.DriveMount]) -> bool:
    return any(_inside(p, m.root) for m in mounts)


def validate(source_raw, dest_raw, existing: list[Connection], editing_id: str | None = None,
             require_shared_drive: bool = True, mounts: list[drive.DriveMount] | None = None,
             employee_key: str | None = None, whole_drive: bool = False) -> ValidationResult:
    """whole_drive: the source is a whole laptop drive. Google Drive and the destination may then
    sit inside it (C: with Google Drive as a folder), because a whole-drive copy never walks into them."""
    source = _clean(source_raw)
    dest = _clean(dest_raw)
    if source is None:
        return ValidationResult(False, "Choose the drive to copy." if whole_drive else "Choose your local work folder.")
    if dest is None:
        return ValidationResult(False, "Choose a Gloria Shared Drive destination folder.")
    if not source.is_dir():
        what = "drive" if whole_drive else "local folder"
        return ValidationResult(False, f"The {what} does not exist or is not connected: {source}")
    if not dest.is_dir():
        return ValidationResult(False, f"The destination folder is not reachable. Is Google Drive running? {dest}")
    mounts = drive.detect() if mounts is None else mounts
    if _key(source) == _key(dest):
        return ValidationResult(False, "The local folder and the destination cannot be the same folder.")
    if whole_drive and _in_google_drive(source, mounts):
        return ValidationResult(False, "That is Google Drive itself. Choose a drive of this computer, such as C: or D:.")
    if _inside(dest, source) and not (whole_drive and _in_google_drive(dest, mounts)):
        return ValidationResult(False, "The destination is inside the local folder. That would copy files into themselves.")
    if _inside(source, dest):
        return ValidationResult(False, "The local folder is inside the destination. Pick a folder outside Google Drive.")
    sd = drive.shared_drive_for(dest, mounts)
    if require_shared_drive and sd is None:
        return ValidationResult(False, "The destination must be a folder inside a Gloria Shared Drive (Google Drive > Shared drives).")
    if sd is not None and not sd.is_gloria and require_shared_drive:
        return ValidationResult(False, f"'{sd.name}' is not a Gloria Shared Drive. Use Gloria_Brain or gloria drive ai.")
    if sd is not None and employee_key:
        problem = own_inbox_problem(dest, sd.path, employee_key)
        if problem:
            return ValidationResult(False, problem)
    if not can_read(source):
        return ValidationResult(False, "Gloria Sync Manager cannot read the local folder. Check its permissions.")
    if not can_write(dest):
        return ValidationResult(False, "You do not have permission to add files to this destination.")
    for c in existing:
        if c.id == editing_id or not c.active:
            continue
        cs, cd = Path(c.source_path), Path(c.dest_path)
        other_whole = c.mode == "whole_drive"
        if _key(cs) == _key(source) and _key(cd) == _key(dest):
            return ValidationResult(False, "This drive is already being copied." if whole_drive
                                    else "This folder connection already exists.")
        if _key(cd) == _key(dest) and (_inside(source, cs) or _inside(cs, source)):
            if whole_drive:
                return ValidationResult(False, f"A folder on this drive is already copied: {cs}. Remove that folder "
                                               "connection first; the whole drive includes it.")
            if other_whole:
                return ValidationResult(False, f"This folder is already copied as part of the whole drive {cs}.")
            return ValidationResult(False, "Another connection already copies these files to the same destination. That would make duplicate copies.")
        # Google Drive inside a whole drive (C: with Drive as a folder) is fine: whole-drive copies never enter it.
        if (_inside(dest, cs) or _inside(cs, dest)) and not (other_whole and _in_google_drive(dest, mounts)):
            return ValidationResult(False, "This destination overlaps another connection's local folder.")
        if (_inside(source, cd) or _inside(cd, source)) and not (whole_drive and _in_google_drive(cd, mounts)):
            return ValidationResult(False, "This local folder overlaps another connection's destination. That would copy files in a loop.")
    return ValidationResult(True, "", source, dest, sd.name if sd else None)
