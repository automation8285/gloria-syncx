"""Whole-drive connections: copy everything a person keeps on a laptop drive (C:, D:, a USB
drive, or a Mac home folder) into their own Inbox in the Gloria Shared Drive.

The person's own files are all copied: Desktop, Documents, Downloads, Pictures, Videos, Music
and every folder they made. Only these are left out:

- the operating system and installed programs (Windows, Program Files, ProgramData, the Mac
  Library and Applications folders);
- app data and settings (AppData, folders whose names start with a dot such as .vscode);
- program and system files by type (.exe, .msi, .dll, .sys, shortcuts, logs, disk images,
  virtual machines);
- files that live only in OneDrive, Dropbox or iCloud and are not on the computer: opening them
  would download all of them onto the laptop's disk;
- Google Drive itself and the destination, so nothing in Drive is copied back into Drive;
- salary, bank, KYC and password files (Gloria team rule 6: these are never saved in the
  shared Gloria folders).

Large drives are copied in parts (a few GB per run), so Google Drive can upload as it goes and
the laptop's disk never fills up. Every run continues where the last one stopped.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import string
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

WHOLE_DRIVE = "whole_drive"
FOLDER = "copy_new_and_changed"

# How much one run may copy before it stops and lets the next run continue (settings override).
DEFAULT_GB_PER_RUN = 2.0
DEFAULT_MINUTES_PER_RUN = 20.0
DEFAULT_FREE_GB = 10.0  # never let the computer's disk go below this while copying
DEFAULT_RECHECK_MINUTES = 30.0  # a fully copied drive is checked again after this long

# Reasons shown in the history and the run message.
R_SYSTEM = "system or program files"
R_APPDATA = "app data and settings"
R_CLOUD = "only in the cloud (not on this computer)"
R_DRIVE = "Google Drive itself"
R_RULE6 = "salary, bank, KYC or password files"

# Folders directly inside a Windows drive (C:\, D:\): the operating system and programs.
WINDOWS_ROOT_SKIP = frozenset(n.casefold() for n in (
    "Windows", "Windows.old", "Program Files", "Program Files (x86)", "Program Files (Arm)", "ProgramData",
    "PerfLogs", "Recovery", "Boot", "EFI", "Config.Msi", "MSOCache", "$Windows.~BT", "$Windows.~WS",
    "$WinREAgent", "$GetCurrent", "$SysReset", "ESD", "Intel", "AMD", "NVIDIA", "Drivers", "SWSetup",
    "OneDriveTemp", "XboxGames", "inetpub", "msys64", "cygwin", "cygwin64", "xampp", "WindowsImageBackup",
    "FileHistory",
    "Steam", "SteamLibrary", "Riot Games", "Epic Games", "GOG Games", "EA Games", "Ubisoft",
))
# Folders directly inside a Mac volume: the operating system.
MAC_VOLUME_SKIP = frozenset(n.casefold() for n in (
    "System", "Library", "Applications", "private", "usr", "bin", "sbin", "etc", "var", "tmp", "cores",
    "opt", "dev", "Volumes", "Network", "home", "Backups.backupdb",
))
# Folders directly inside a home folder: programs and their settings.
HOME_SKIP = frozenset(n.casefold() for n in ("Library", "Applications", "AppData"))
# Template profiles inside C:\Users.
USERS_SKIP = frozenset(n.casefold() for n in ("Default", "Default User", "All Users", "defaultuser0",
                                              "defaultuser100000", "WsiAccount"))
# Folders skipped wherever they are.
ANYWHERE_SKIP = frozenset(n.casefold() for n in (
    "AppData", "Application Data", "Local Settings", "$Recycle.Bin", "RECYCLER", "System Volume Information",
    "node_modules", "__pycache__", "site-packages", "Google Drive", "My Drive", "GoogleDrive",
))
# Mac app and plug-in packages (folders that are really programs).
PACKAGE_SUFFIXES = (".app", ".framework", ".bundle", ".plugin", ".kext", ".appex", ".xpc", ".prefpane",
                    ".qlgenerator", ".mdimporter", ".saver")
# Inside a Mac Photos library only the photos themselves are copied, not its database and caches.
PHOTOS_KEEP = frozenset(("originals", "masters"))

PROGRAM_SUFFIXES = (
    ".exe", ".msi", ".msp", ".msu", ".msix", ".msixbundle", ".appx", ".appxbundle", ".dll", ".sys", ".drv",
    ".ocx", ".cpl", ".scr", ".efi", ".mui", ".cat", ".inf", ".lnk", ".url", ".pif", ".search-ms",
    ".library-ms", ".ini", ".log", ".etl", ".evtx", ".dmp", ".mdmp", ".hdmp", ".cab", ".iso", ".img",
    ".vhd", ".vhdx", ".avhd", ".avhdx", ".vmdk", ".vdi", ".vbox", ".ova", ".ovf", ".qcow2", ".dmg", ".pkg",
    ".mpkg", ".pyc", ".pyo", ".class", ".pdb", ".lib", ".so", ".dylib", ".jar", ".apk", ".xapk", ".aab",
    ".ipa", ".ost", ".nst", ".db-wal", ".db-shm", ".sqlite-wal", ".sqlite-shm", ".ldb", ".crash", ".ips",
)
SECRET_SUFFIXES = (".kdbx", ".kdb", ".1pif", ".opvault", ".agilekeychain", ".pfx", ".p12", ".ppk")
SECRET_NAMES = frozenset(("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"))

# Gloria team rule 6: salary, bank, KYC and password files never go into the shared folders.
# Whole words only, so "HDFC Bank event deck" or "Passport stamp design" is still copied.
_RULE6 = re.compile(r"\b(?:" + "|".join((
    r"salary", r"salaries", r"pay ?slips?", r"payroll", r"bank statements?", r"account statements?",
    r"bank details?", r"bank accounts?", r"kyc", r"aa?dh?aa?r", r"pan ?card", r"pan number",
    r"passport (?:copy|scan|front|back|photo|size|pic)", r"passwords?", r"passwd", r"itr",
    r"income tax returns?", r"form ?16", r"(?:credit|debit) cards?", r"tally ?prime", r"tally erp ?9?",
    r"tally data",
)) + r")\b")

_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
_FILE_ATTRIBUTE_OFFLINE = 0x1000
_FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_SF_DATALESS = 0x40000000  # macOS: file contents are in the cloud only


def is_rule6_name(name: str) -> bool:
    words = re.sub(r"[^a-z0-9]+", " ", name.casefold())
    return bool(_RULE6.search(words))


def is_cloud_only(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0) or 0
    if attrs & (_FILE_ATTRIBUTE_OFFLINE | _FILE_ATTRIBUTE_RECALL_ON_OPEN | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS):
        return True
    return bool((getattr(st, "st_flags", 0) or 0) & _SF_DATALESS)


def is_protected_system(st: os.stat_result) -> bool:
    """Windows marks its own files hidden and system at once; a person's files never are."""
    attrs = getattr(st, "st_file_attributes", 0) or 0
    return attrs & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM) == (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM)


def _norm(p: str | Path) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except (OSError, ValueError):
        return os.path.normcase(str(p))


def root_kind(path: str | Path) -> str:
    p = Path(path)
    if sys.platform == "win32" and _norm(p) == _norm(p.anchor):
        return "windows_drive"
    if _norm(p) == _norm(Path.home()):
        return "home"
    if str(p) == "/" or _norm(p.parent) == _norm("/Volumes"):
        return "mac_volume"
    return "generic"


def _root_skip(kind: str) -> frozenset[str]:
    if kind == "windows_drive":
        return WINDOWS_ROOT_SKIP
    if kind == "mac_volume":
        return MAC_VOLUME_SKIP
    if kind == "home":
        return HOME_SKIP
    return WINDOWS_ROOT_SKIP | HOME_SKIP  # a drive mounted somewhere else: treat it like a Windows drive


@dataclass
class WholeDriveFilter:
    """Decides what a whole-drive walk leaves out, and counts it."""

    root: Path
    skip_paths: list[str | Path] = field(default_factory=list)  # Google Drive mounts, destinations
    kind: str | None = None
    skipped: Counter = field(default_factory=Counter)

    def __post_init__(self) -> None:
        self.kind = self.kind or root_kind(self.root)
        self._root_skip = _root_skip(self.kind)
        self._skip_paths = {_norm(p) for p in self.skip_paths if p}

    def skip_dir(self, entry: os.DirEntry, depth: int, parent_name: str) -> str | None:
        """depth: 0 for folders directly inside the drive. Returns why the folder is left out."""
        name = entry.name
        low = name.casefold()
        reason = None
        if low.startswith("."):
            reason = R_APPDATA
        elif low in ANYWHERE_SKIP:
            reason = R_DRIVE if low in ("google drive", "my drive", "googledrive") else R_APPDATA
        elif depth == 0 and low in self._root_skip:
            reason = R_SYSTEM
        elif depth == 1 and parent_name.casefold() == "users" and low in USERS_SKIP:
            reason = R_SYSTEM
        elif low.endswith(PACKAGE_SUFFIXES):
            reason = R_SYSTEM
        elif parent_name.casefold().endswith(".photoslibrary") and low not in PHOTOS_KEEP:
            reason = R_APPDATA
        elif is_rule6_name(name):
            reason = R_RULE6
        elif _norm(entry.path) in self._skip_paths:
            reason = R_DRIVE
        else:
            try:
                if is_protected_system(entry.stat(follow_symlinks=False)):
                    reason = R_SYSTEM
            except OSError:
                pass
        if reason:
            self.skipped["folders: " + reason] += 1
        return reason

    def skip_file(self, name: str, st: os.stat_result) -> str | None:
        low = name.casefold()
        reason = None
        if low.startswith("."):
            reason = R_APPDATA
        elif low.endswith(PROGRAM_SUFFIXES):
            reason = R_SYSTEM
        elif low.endswith(SECRET_SUFFIXES) or low in SECRET_NAMES or is_rule6_name(name):
            reason = R_RULE6
        elif is_cloud_only(st):
            reason = R_CLOUD
        elif is_protected_system(st):
            reason = R_SYSTEM
        if reason:
            self.skipped[reason] += 1
        return reason

    def summary(self) -> str:
        files = [(k, n) for k, n in self.skipped.items() if not k.startswith("folders: ")]
        if not files:
            return ""
        return "Left out: " + ", ".join(f"{n} {k}" for k, n in sorted(files, key=lambda x: -x[1]))


# ---------- the drives a person can choose ----------
@dataclass
class LocalDrive:
    path: Path
    label: str  # shown in the window, e.g. "C: drive (Windows)"
    kind: str


def computer_name() -> str:
    raw = os.environ.get("COMPUTERNAME") or platform.node() or "this computer"
    raw = raw.split(".")[0]  # "Rakeshs-MacBook-Pro.local" -> "Rakeshs-MacBook-Pro"
    clean = re.sub(r"[^\w .()-]+", "", raw).strip() or "this computer"
    return clean[:40]


def folder_name_for(path: str | Path, kind: str | None = None) -> str:
    """The folder inside the Inbox that holds this drive's copy, e.g. "C drive (AMIT-LAPTOP)"."""
    p = Path(path)
    kind = kind or root_kind(p)
    who = computer_name()
    if kind == "windows_drive":
        name = f"{(p.drive or str(p))[:1].upper()} drive"
    elif kind == "home":
        name = "Home folder"
    else:
        name = p.name or "Drive"
    name = re.sub(r'[<>:"/\\|?*]+', "-", name).strip() or "Drive"
    return f"{name} ({who})"


def _volume_name(root: str) -> str:
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), buf, 261, None, None, None, fs, 261)
        return buf.value if ok else ""
    except Exception:
        return ""


def _has_media(root: str) -> bool:
    try:
        import ctypes

        return bool(ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), None, 0, None, None,
                                                                 None, None, 0))
    except Exception:
        return False


def local_drives(mount_roots: list[str | Path] | None = None) -> list[LocalDrive]:
    """Drives on this computer a person can copy whole. Google Drive's own drive is never offered."""
    extra = os.environ.get("SYNCX_LOCAL_DRIVES")  # tests and unusual setups; os.pathsep separated
    if extra:
        return [LocalDrive(Path(p), f"{Path(p).name or p}", "generic") for p in extra.split(os.pathsep)
                if p and os.path.isdir(p)]
    if mount_roots is None:
        from . import drive

        mount_roots = [m.root for m in drive.detect()]
    mounts = {_norm(m) for m in mount_roots}
    out: list[LocalDrive] = []
    if sys.platform == "win32":
        try:
            import ctypes

            k32 = ctypes.windll.kernel32
            mask = k32.GetLogicalDrives()
        except Exception:
            k32, mask = None, 0
        for i, letter in enumerate(string.ascii_uppercase):
            root = f"{letter}:\\"
            if _norm(root) in mounts:  # Google Drive's own drive: never offered, never touched
                continue
            if k32 is not None:
                if not mask & (1 << i):
                    continue
                kind = k32.GetDriveTypeW(ctypes.c_wchar_p(root))
                if kind not in (2, 3):  # removable, fixed
                    continue
                if kind == 2 and not _has_media(root):  # an empty card reader
                    continue
            try:
                if not os.path.isdir(root):
                    continue
            except OSError:
                continue
            vol = _volume_name(root)
            if vol.casefold() == "google drive":
                continue
            label = f"{letter}: drive" + (f" ({vol})" if vol else "")
            out.append(LocalDrive(Path(root), label, "windows_drive"))
    elif sys.platform == "darwin":
        home = Path.home()
        out.append(LocalDrive(home, f"This Mac: your home folder ({home.name})", "home"))
        try:
            vols = sorted(Path("/Volumes").iterdir(), key=lambda v: v.name.casefold())
        except OSError:
            vols = []
        for v in vols:
            try:
                if v.is_symlink() or not v.is_dir():  # "Macintosh HD" is a link to /
                    continue
            except OSError:
                continue
            low = v.name.casefold()
            if _norm(v) in mounts or low.startswith("googledrive") or low == "google drive":
                continue
            out.append(LocalDrive(v, f"{v.name} (external drive)", "mac_volume"))
    else:
        home = Path.home()
        out.append(LocalDrive(home, f"Home folder ({home.name})", "home"))
    return out


# ---------- pacing ----------
def free_bytes(path: str | Path | None = None) -> int:
    """Free space on the disk where Google Drive keeps its upload cache (the home folder's disk)."""
    try:
        return shutil.disk_usage(str(path or Path.home())).free
    except OSError:
        return 1 << 62  # unknown: do not block


def enough_space(size: int, floor_bytes: int) -> bool:
    return free_bytes() >= floor_bytes + max(0, size)


def recheck_due(last_status: str | None, last_sync_at: str | None, recheck_minutes: float) -> bool:
    """A scheduled run of a whole drive: always while it is still catching up, otherwise every
    recheck_minutes (scanning a whole drive every 5 minutes would keep the laptop busy)."""
    if last_status in ("continuing", "low_space", "pending", "error", "drive_disconnected") or not last_sync_at:
        return True
    try:
        last = datetime.fromisoformat(last_sync_at.replace("Z", "+00:00"))
    except ValueError:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - last).total_seconds() >= recheck_minutes * 60


__all__ = [
    "WHOLE_DRIVE", "FOLDER", "WholeDriveFilter", "LocalDrive", "local_drives", "folder_name_for", "root_kind",
    "is_rule6_name", "is_cloud_only", "is_protected_system", "free_bytes", "enough_space", "recheck_due",
    "computer_name",
]
