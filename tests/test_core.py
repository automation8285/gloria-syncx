import os
import plistlib
import threading
from pathlib import Path

import pytest

from conftest import make_file
from syncx import drive, scheduler
from syncx.background import Background
from syncx.db import SCHEMA_VERSION, Database
from syncx.employees import EMPLOYEES, by_key, suggested_destination_parts
from syncx.engine import SyncEngine
from syncx.locks import FileLock, LockBusy, is_locked
from syncx.validation import validate


def test_registry_has_exactly_ten_named_employees():
    names = [e.name for e in EMPLOYEES]
    assert names == ["Rakesh", "Rishab", "Moin", "Amit", "Sagnik", "Shakil", "Vedashree", "Isha", "Mehek", "Smriti"]
    assert [e.name for e in EMPLOYEES if e.role == "Owner"] == ["Rakesh", "Rishab"]
    assert not any(n.lower().startswith(("member", "employee")) for n in names)


def test_destination_suggestion():
    assert suggested_destination_parts(by_key("isha")) == ("Team Members", "Isha", "Inbox")
    assert suggested_destination_parts(by_key("rishab")) == ("007_OWNER", "Inbox")


def test_migrations_and_employee_table(db):
    assert db.conn.execute("SELECT version FROM schema_version").fetchone()[0] == SCHEMA_VERSION
    assert len(db.employees()) == 10
    Database(db.path).close()  # migrating twice is harmless


def test_profile_persists_across_restart(home):
    d = Database()
    assert d.selected_employee_key() is None, "no one is assigned silently"
    d.select_employee("smriti")
    d.close()
    assert Database().selected_employee_key() == "smriti"


def test_unknown_employee_rejected(db):
    with pytest.raises(ValueError):
        db.select_employee("member1")


def test_drive_detection(gdrive):
    mounts = drive.detect()
    assert len(mounts) == 1
    assert sorted(d.name for d in mounts[0].gloria_drives) == ["Gloria_Brain", "gloria drive ai"]
    assert drive.shared_drive_for(gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha").name == "gloria drive ai"
    assert drive.shared_drive_for(gdrive / "My Drive") is None


def test_no_drive_found(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNCX_DRIVE_ROOTS", str(tmp_path / "nothing"))
    monkeypatch.setattr(drive.sys, "platform", "linux")
    assert drive.detect() == []


class TestValidation:
    def dest(self, gdrive):
        return gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha"

    def test_empty_paths_give_messages_not_exceptions(self, gdrive):
        # Regression: "Cannot bind argument to parameter 'LiteralPath' because it is an empty string."
        for s, d in [("", ""), (None, None), ("   ", ""), ('""', "''")]:
            r = validate(s, d, [])
            assert not r.ok and r.message

    def test_ok(self, gdrive, tmp_path):
        src = tmp_path / "my work"
        src.mkdir()
        r = validate(str(src), str(self.dest(gdrive)), [])
        assert r.ok and r.shared_drive == "gloria drive ai"

    def test_unicode_and_spaces(self, gdrive, tmp_path):
        src = tmp_path / "काम & Clients (2026) #1"
        src.mkdir()
        assert validate(str(src), str(self.dest(gdrive)), []).ok

    def test_missing_folder(self, gdrive, tmp_path):
        assert not validate(str(tmp_path / "nope"), str(self.dest(gdrive)), []).ok

    def test_same_and_recursive(self, gdrive, tmp_path):
        d = self.dest(gdrive)
        assert not validate(str(d), str(d), []).ok
        inner = d / "sub"
        inner.mkdir()
        assert not validate(str(inner), str(d), []).ok

    def test_not_gloria_drive(self, gdrive, tmp_path):
        src = tmp_path / "w"
        src.mkdir()
        assert not validate(str(src), str(gdrive / "My Drive"), []).ok
        assert not validate(str(src), str(gdrive / "Shared drives" / "Other Team Drive"), []).ok

    def test_overlapping_mapping_rejected(self, db, gdrive, tmp_path):
        src = tmp_path / "w"
        (src / "sub").mkdir(parents=True)
        db.select_employee("isha")
        db.add_connection("isha", str(src), str(self.dest(gdrive)), "gloria drive ai")
        conns = db.connections("isha")
        assert not validate(str(src), str(self.dest(gdrive)), conns).ok
        assert not validate(str(src / "sub"), str(self.dest(gdrive)), conns).ok
        # Same files to a different approved destination is a legitimate second mapping.
        other = gdrive / "Shared drives" / "Gloria_Brain"
        assert validate(str(src), str(other), conns).ok


def _conn(db, tmp_path, gdrive, emp="isha", sub="work"):
    src = tmp_path / sub
    src.mkdir(exist_ok=True)
    dst = gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha"
    db.select_employee(emp)
    return db.add_connection(emp, str(src), str(dst), "gloria drive ai"), src, dst


def test_removed_connection_never_syncs_again(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    make_file(src / "a.txt")
    db.remove_connection(c.id)
    assert SyncEngine(db, stable_seconds=0).run_connection(c.id).status == "removed"
    assert SyncEngine(db, stable_seconds=0).run_all("isha") == []
    assert not (dst / "a.txt").exists()


def test_removed_during_sync_stops_before_next_file(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    for i in range(10):
        make_file(src / f"{i}.txt", str(i))
    seen = []

    def on_progress(p):
        seen.append(p.done)
        if p.done == 2:
            db.remove_connection(c.id)

    r = SyncEngine(db, on_progress=on_progress, stable_seconds=0).run_connection(c.id)
    assert r.status == "removed"
    assert len(list(dst.iterdir())) <= 3


def test_paused_connection_stays_paused(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    make_file(src / "a.txt")
    db.set_paused(c.id, True)
    assert SyncEngine(db, stable_seconds=0).run_connection(c.id).status == "skipped"
    assert db.connection(c.id).paused


def test_overlapping_runs_are_prevented(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    make_file(src / "a.txt")
    with FileLock(f"conn-{c.id}"):
        assert SyncEngine(db, stable_seconds=0).run_connection(c.id).status == "busy"
    assert SyncEngine(db, stable_seconds=0).run_connection(c.id).status == "ok"


def test_parallel_threads_copy_once(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    for i in range(30):
        make_file(src / f"{i}.bin", os.urandom(20000))
    results = []

    def go():
        d = Database(db.path)
        results.append(SyncEngine(d, stable_seconds=0).run_connection(c.id))
        d.close()

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(list(dst.iterdir())) == 30
    assert sum(r.counts["copied"] for r in results) == 30


def test_employee_switch_keeps_mappings_apart(db, tmp_path, gdrive):
    c1, *_ = _conn(db, tmp_path, gdrive, "isha", "isha-work")
    db.select_employee("moin")
    assert db.connections("moin") == []
    assert [c.id for c in db.connections("isha")] == [c1.id]
    db.select_employee("isha")
    assert db.selected_employee_key() == "isha"


def test_failed_copy_is_retried(db, tmp_path, gdrive, monkeypatch):
    c, src, dst = _conn(db, tmp_path, gdrive)
    make_file(src / "a.txt", "x")
    eng = SyncEngine(db, stable_seconds=0)
    real = eng._copy_verified
    monkeypatch.setattr(eng, "_copy_verified", lambda *a: (_ for _ in ()).throw(PermissionError("denied")))
    r = eng.run_connection(c.id)
    assert r.status == "partial" and r.counts["errors"] == 1
    assert db.failures(c.id)
    monkeypatch.setattr(eng, "_copy_verified", real)
    r = eng.run_connection(c.id)
    assert r.counts["copied"] == 1 and not db.failures(c.id)
    assert (src / "a.txt").exists()


def test_background_cycle_reloads_config(db, tmp_path, gdrive):
    c, src, dst = _conn(db, tmp_path, gdrive)
    make_file(src / "a.txt")
    bg = Background(db, use_watcher=False)
    import syncx.engine as eng
    old = eng.STABLE_SECONDS
    eng.STABLE_SECONDS = 0
    try:
        bg.cycle()
        assert (dst / "a.txt").exists()
        db.remove_connection(c.id)
        make_file(src / "b.txt")
        bg.cycle()
        assert not (dst / "b.txt").exists()
        db.set_setting("global_paused", "1")
        c2 = db.add_connection("isha", str(src), str(dst), "gloria drive ai")
        bg.cycle()
        assert not (dst / "b.txt").exists()
    finally:
        eng.STABLE_SECONDS = old


def test_background_single_instance(home):
    with FileLock("background"):
        assert is_locked("background")
        with pytest.raises(LockBusy):
            FileLock("background").acquire()
    assert not is_locked("background")


def test_windows_task_xml_is_hidden_and_single_instance():
    xml = scheduler.windows_task_xml([r"C:\Program Files\Gloria SyncX\SyncX.exe", "--background"])
    assert "<LogonTrigger>" in xml and "<Hidden>true</Hidden>" in xml
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in xml
    assert "SyncX.exe</Command>" in xml and "<Arguments>--background</Arguments>" in xml


def test_launch_agent_plist(home):
    d = plistlib.loads(scheduler.launch_agent_plist(["/Applications/SyncX.app/Contents/MacOS/SyncX", "--background"]))
    assert d["Label"] == "in.gloriaworld.syncx" and d["RunAtLoad"] is True
    assert d["ProgramArguments"][-1] == "--background"


def test_members_only_into_their_own_inbox(gdrive, tmp_path):
    root = gdrive / "Shared drives" / "gloria drive ai"
    for n in ("Isha", "Amit"):
        (root / "Team Members" / n / "Inbox").mkdir(parents=True, exist_ok=True)
    src = tmp_path / "w"
    src.mkdir()
    ok = validate(str(src), str(root / "Team Members" / "Isha" / "Inbox"), [], employee_key="isha")
    assert ok.ok, ok.message
    (root / "Team Members" / "Isha" / "Inbox" / "Skoda").mkdir()
    assert validate(str(src), str(root / "Team Members" / "Isha" / "Inbox" / "Skoda"), [], employee_key="isha").ok
    for bad in (root / "Team Members" / "Amit" / "Inbox", root / "Team Members" / "Isha", root / "007_OWNER" / "Inbox"):
        r = validate(str(src), str(bad), [], employee_key="isha")
        assert not r.ok and "Inbox" in r.message
    (root / "007_OWNER" / "Inbox").mkdir(parents=True, exist_ok=True)
    assert validate(str(src), str(root / "007_OWNER" / "Inbox"), [], employee_key="rishab").ok
    assert not validate(str(src), str(root / "Team Members" / "Isha" / "Inbox"), [], employee_key="rakesh").ok
