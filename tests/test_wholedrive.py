"""Whole-drive connections (C:, D:, a Mac home folder): everything a person keeps is copied,
the operating system, programs, app data, cloud-only files and rule-6 files are left out."""
import os
import sys
from pathlib import Path

import pytest

from conftest import make_file
from syncx import wholedrive
from syncx.background import Background
from syncx.engine import SyncEngine, _walk
from syncx.validation import validate

KEPT = {
    "Users/amit/Desktop/Skoda deck.pptx",
    "Users/amit/Documents/Client X/Brief v2.docx",
    "Users/amit/Documents/HDFC Bank event deck.pptx",
    "Users/amit/Documents/Passport stamp design.ai",
    "Users/amit/Downloads/site photo.jpg",
    "Users/amit/Pictures/Family/IMG_0001.jpg",
    "Users/amit/Videos/Event recap.mp4",
    "Users/amit/Work/Windows/plan.pdf",
    "Users/Public/Documents/shared list.xlsx",
    "Projects/Kylaq launch/cost sheet.xlsx",
}
LEFT_OUT = {
    "Windows/System32/kernel32.dll",
    "Windows/notes.txt",
    "Program Files/App/readme.txt",
    "Program Files (x86)/Old/data.bin",
    "ProgramData/Vendor/cache.json",
    "Users/Default/NTUSER.DAT",
    "Users/amit/AppData/Local/Temp/t.txt",
    "Users/amit/AppData/Roaming/WhatsApp/db.json",
    "Users/amit/.vscode/settings.json",
    "Users/amit/.gitconfig",
    "Users/amit/Downloads/ChromeSetup.exe",
    "Users/amit/Downloads/office.msi",
    "Users/amit/Desktop/Photoshop.lnk",
    "Users/amit/Documents/Salary slip March 2026.pdf",
    "Users/amit/Documents/Aadhaar card.pdf",
    "Users/amit/Documents/KYC/pan.pdf",
    "Users/amit/Documents/passwords.txt",
    "Users/amit/Documents/vault.kdbx",
    "Users/amit/Documents/Bank statement Nov.pdf",
    "Users/amit/Google Drive/My Drive/already in drive.pdf",
    "$Recycle.Bin/S-1-5/old.docx",
    "pagefile.sys",
    "Users/amit/Documents/~$Brief v2.docx",
}


@pytest.fixture
def cdrive(tmp_path):
    root = tmp_path / "C"
    for rel in KEPT | LEFT_OUT:
        make_file(root / rel, f"content of {rel}")
    return root


def rels(root, filt):
    return {r.as_posix() for _a, r, _s in _walk(root, filt)}


def test_whole_drive_copies_personal_files_and_leaves_out_system(cdrive):
    filt = wholedrive.WholeDriveFilter(cdrive)
    assert rels(cdrive, filt) == KEPT
    assert filt.skipped[wholedrive.R_RULE6] >= 5
    assert filt.skipped[wholedrive.R_SYSTEM] >= 3
    assert "Left out:" in filt.summary()


def test_folder_mode_is_unchanged(cdrive):
    every = rels(cdrive, None)
    assert KEPT <= every
    assert "Windows/notes.txt" in every and "Users/amit/Downloads/ChromeSetup.exe" in every


@pytest.mark.parametrize("name", [
    "Salary slip March.pdf", "salary_2026.xlsx", "Payslip-Oct.pdf", "pay slip.pdf", "Payroll Dec.xlsx",
    "Bank statement.pdf", "bank-details vendor.docx", "KYC docs.zip", "Aadhaar.jpg", "aadhar card back.png",
    "PAN card.pdf", "pancard.jpg", "Passport copy.pdf", "passport_scan.jpg", "Passwords.txt", "wifi password.docx",
    "ITR 2025.pdf", "Form 16 FY25.pdf", "credit card bill.pdf", "TallyPrime", "Tally Data",
])
def test_rule6_names(name):
    assert wholedrive.is_rule6_name(name)


@pytest.mark.parametrize("name", [
    "HDFC Bank event deck.pptx", "Passport stamp design.ai", "Kylaq passport booklet.pdf", "Bankside venue.jpg",
    "Panorama.jpg", "Pandal design.pdf", "attendance tally.xlsx", "Kitri.png", "Skoda proposal.pptx",
    "Itinerary.pdf", "Volunteers brief.docx",
])
def test_work_names_are_not_rule6(name):
    assert not wholedrive.is_rule6_name(name)


def test_cloud_only_and_protected_files():
    class St:
        st_file_attributes = 0x400000  # Windows: recall on data access (OneDrive online-only)
    assert wholedrive.is_cloud_only(St())
    St.st_file_attributes = 0x2 | 0x4
    assert wholedrive.is_protected_system(St()) and not wholedrive.is_cloud_only(St())
    St.st_file_attributes = 0x2  # hidden only: a person's own hidden file is still copied
    assert not wholedrive.is_protected_system(St())

    class Mac:
        st_flags = 0x40000000  # dataless: iCloud only
    assert wholedrive.is_cloud_only(Mac())


def test_photos_library_keeps_only_the_photos(tmp_path):
    home = tmp_path / "home"
    lib = home / "Pictures" / "Photos Library.photoslibrary"
    make_file(lib / "originals" / "A" / "IMG_1.heic", "photo")
    make_file(lib / "database" / "Photos.sqlite", "db")
    make_file(lib / "resources" / "derivatives" / "thumb.jpg", "thumb")
    make_file(home / "Library" / "Caches" / "x.db", "cache")
    make_file(home / "Applications" / "Tool.app" / "Contents" / "Info.plist", "app")
    make_file(home / "Movies" / "Event.mov", "movie")
    filt = wholedrive.WholeDriveFilter(home, kind="home")
    assert rels(home, filt) == {"Pictures/Photos Library.photoslibrary/originals/A/IMG_1.heic", "Movies/Event.mov"}


def test_folder_name_inside_inbox():
    name = wholedrive.folder_name_for("/Volumes/Work SSD", kind="mac_volume")
    assert name.startswith("Work SSD (") and name.endswith(")")
    assert wholedrive.folder_name_for("C:\\", kind="windows_drive").startswith("C drive (")
    assert wholedrive.folder_name_for(Path.home(), kind="home").startswith("Home folder (")


def test_local_drives_lists_c_on_windows():
    drives = wholedrive.local_drives([])
    assert isinstance(drives, list)
    if sys.platform == "win32":
        assert any(str(d.path).upper().startswith("C:") for d in drives), [d.label for d in drives]
    else:
        assert any(d.kind == "home" for d in drives)


def test_recheck_due():
    assert wholedrive.recheck_due("continuing", "2026-12-19T09:00:00+00:00", 30)
    assert wholedrive.recheck_due("synced", None, 30)
    assert wholedrive.recheck_due("synced", "2020-01-01T00:00:00+00:00", 30)
    from syncx.db import now_iso
    assert not wholedrive.recheck_due("synced", now_iso(), 30)


# ---------- engine ----------
def inbox(gdrive):
    p = gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha" / "Inbox"
    p.mkdir(parents=True, exist_ok=True)
    return p


def whole_conn(db, src, dst):
    db.select_employee("isha")
    db.set_setting("whole_drive_free_gb", "0.001")
    c = db.add_connection("isha", str(src), str(dst), "gloria drive ai", mode="whole_drive")
    return c


def run(db, cid, trigger="manual"):
    return SyncEngine(db, stable_seconds=0).run_connection(cid, trigger)


def test_whole_drive_copy_goes_into_own_inbox_under_drive_folder(db, cdrive, gdrive):
    dst = inbox(gdrive)
    c = whole_conn(db, cdrive, dst)
    r = run(db, c.id)
    assert r.status == "ok" and r.counts["copied"] == len(KEPT), r
    base = dst / db.drive_folder(c.id, cdrive)
    assert base.name.endswith(")")
    copied = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
    assert copied == KEPT
    assert r.counts["skipped"] == 10  # files left out one by one; left-out folders are not opened
    hist = db.history("isha")[0]
    assert "Left out:" in (hist["message"] or "")
    assert db.connection(c.id).last_status == "synced"
    again = run(db, c.id)
    assert again.counts["copied"] == 0 and again.counts["already"] == len(KEPT)
    for rel in KEPT:
        assert (cdrive / rel).exists(), "a source file must never be removed"


def test_big_drive_is_copied_in_parts(db, cdrive, gdrive):
    dst = inbox(gdrive)
    c = whole_conn(db, cdrive, dst)
    db.set_setting("whole_drive_gb_per_run", str(30 / 1024 ** 3))  # about one small file per run
    first = run(db, c.id)
    assert first.message.startswith("More files") and 1 <= first.counts["copied"] < len(KEPT)
    assert db.connection(c.id).last_status == "continuing"
    total, runs = first.counts["copied"], 1
    while db.connection(c.id).last_status == "continuing" and runs < 50:
        total += run(db, c.id, trigger="scheduled").counts["copied"]
        runs += 1
    assert total == len(KEPT) and db.connection(c.id).last_status == "synced"


def test_low_disk_space_waits_and_copies_nothing(db, cdrive, gdrive, monkeypatch):
    dst = inbox(gdrive)
    c = whole_conn(db, cdrive, dst)
    monkeypatch.setattr(wholedrive, "free_bytes", lambda path=None: 0)
    r = run(db, c.id)
    assert r.status == "low_space" and r.counts["copied"] == 0 and "GB free" in r.message
    assert db.connection(c.id).last_status == "low_space"
    monkeypatch.setattr(wholedrive, "free_bytes", lambda path=None: 1 << 50)
    assert run(db, c.id, trigger="scheduled").counts["copied"] == len(KEPT)


def test_google_drive_inside_c_is_never_copied_back(db, tmp_path, monkeypatch):
    """C: with Google Drive as a folder inside the profile: allowed, and Drive is skipped."""
    c_root = tmp_path / "C2"
    make_file(c_root / "Users" / "amit" / "Documents" / "plan.pdf", "plan")
    mount = c_root / "Users" / "amit" / "GDriveMount"
    team = mount / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha" / "Inbox"
    team.mkdir(parents=True)
    make_file(mount / "My Drive" / "mine.pdf", "in drive")
    make_file(team / "earlier.pdf", "already in the inbox")
    monkeypatch.setenv("SYNCX_DRIVE_ROOTS", str(mount))
    assert not validate(str(c_root), str(team), [], employee_key="isha").ok
    ok = validate(str(c_root), str(team), [], employee_key="isha", whole_drive=True)
    assert ok.ok, ok.message
    c = whole_conn(db, c_root, team)
    r = run(db, c.id)
    assert r.counts["copied"] == 1
    base = team / db.drive_folder(c.id, c_root)
    assert {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()} == {"Users/amit/Documents/plan.pdf"}
    assert run(db, c.id).counts["copied"] == 0, "the copy is never picked up again"


def test_validation_for_whole_drives(db, cdrive, gdrive, tmp_path):
    dst = inbox(gdrive)
    root = gdrive / "Shared drives" / "gloria drive ai"
    r = validate(str(gdrive), str(dst), [], employee_key="isha", whole_drive=True)
    assert not r.ok and "Google Drive itself" in r.message
    assert not validate(str(cdrive), str(root / "Team Members" / "Isha"), [], employee_key="isha",
                        whole_drive=True).ok, "still only into the person's own Inbox"
    db.select_employee("isha")
    db.add_connection("isha", str(cdrive / "Users" / "amit" / "Documents"), str(dst), "gloria drive ai")
    r = validate(str(cdrive), str(dst), db.connections("isha"), employee_key="isha", whole_drive=True)
    assert not r.ok and "Remove that folder connection" in r.message
    other = tmp_path / "D"
    other.mkdir()
    assert validate(str(other), str(dst), db.connections("isha"), employee_key="isha", whole_drive=True).ok


def test_scheduled_runs_recheck_a_finished_drive_every_30_minutes(db, cdrive, gdrive, tmp_path):
    dst = inbox(gdrive)
    c = whole_conn(db, cdrive, dst)
    folder = tmp_path / "work"
    make_file(folder / "a.pdf", "a")
    desk = dst / "Desk"
    desk.mkdir()
    f = db.add_connection("isha", str(folder), str(desk), "gloria drive ai")
    eng = SyncEngine(db, stable_seconds=0)
    first = eng.run_all("isha", trigger="scheduled")
    assert [r.connection_id for r in first] == [f.id, c.id], "folders first, then the whole drive"
    second = eng.run_all("isha", trigger="scheduled")
    assert [r.connection_id for r in second] == [f.id], "a finished drive waits for its 30-minute recheck"
    manual = eng.run_all("isha", trigger="manual")
    assert [r.connection_id for r in manual] == [f.id, c.id], "Start Sync always includes it"


def test_background_does_not_watch_a_whole_drive(db, cdrive, gdrive, tmp_path):
    dst = inbox(gdrive)
    whole_conn(db, cdrive, dst)
    folder = tmp_path / "work"
    folder.mkdir()
    (dst / "Desk").mkdir()
    db.add_connection("isha", str(folder), str(dst / "Desk"), "gloria drive ai")

    class Obs:
        def __init__(self):
            self.paths = []

        def schedule(self, handler, path, recursive):
            self.paths.append(path)
            return path

        def unschedule(self, w):
            pass

    bg = Background(db, use_watcher=False)
    bg._observer = Obs()
    bg._refresh_watches("isha")
    assert bg._observer.paths == [str(folder)]
