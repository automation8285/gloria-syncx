"""Window tests (pytest-qt). Each test names the old bug it guards against."""
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from conftest import make_file
from syncx.ui import add_folder as af
from syncx.ui.add_folder import AddFolderDialog, _start_dir
from syncx.ui.first_run import FirstRunDialog
from syncx.ui.main_window import MainWindow


@pytest.fixture
def app(qapp):
    from syncx.ui.app import make_app
    return make_app()


def isha_dest(gdrive):
    d = gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Isha" / "Inbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_regression_employee_dropdown_not_empty(qtbot, db, app):
    dlg = FirstRunDialog(db)
    qtbot.addWidget(dlg)
    assert dlg.list.count() == 11  # "Select your name" + 10 people
    keys = [dlg.list.itemData(i) for i in range(1, 11)]
    assert keys[-1] == "smriti" and "member1" not in keys
    assert dlg.selected_key() is None and not dlg.next.isEnabled(), "must not pre-select anyone"


def test_first_run_requires_explicit_choice_and_saves(qtbot, db, app, gdrive):
    dlg = FirstRunDialog(db)
    qtbot.addWidget(dlg)
    dlg.list.setCurrentIndex(10)
    assert dlg.next.isEnabled() and "Smriti" in dlg.role.text()
    qtbot.mouseClick(dlg.next, Qt.LeftButton)
    assert "gloria drive ai" in dlg.drive_text.text()
    qtbot.mouseClick(dlg.next, Qt.LeftButton)
    assert db.selected_employee_key() == "smriti"


def test_regression_add_folder_button_opens_dialog(qtbot, db, app, gdrive, monkeypatch):
    db.select_employee("isha")
    win = MainWindow(db)
    qtbot.addWidget(win)
    opened = []
    monkeypatch.setattr(AddFolderDialog, "exec", lambda self: opened.append(self) or 0)
    qtbot.mouseClick(win.add_btn, Qt.LeftButton)
    assert len(opened) == 1


def test_regression_browse_buttons_work_with_empty_fields(qtbot, db, app, gdrive, monkeypatch):
    db.select_employee("isha")
    dlg = AddFolderDialog(db, "isha", mounts=None)
    qtbot.addWidget(dlg)
    dlg.dest.setText("")
    calls = []

    def fake_pick(parent, title, start):
        calls.append(start)
        return ""  # user pressed Cancel

    monkeypatch.setattr(af, "pick_folder", fake_pick)
    qtbot.mouseClick(dlg.source_btn, Qt.LeftButton)
    qtbot.mouseClick(dlg.dest_btn, Qt.LeftButton)
    assert len(calls) == 2 and all(c and Path(c).is_dir() for c in calls), "picker never gets an empty path"
    assert dlg.source.text() == "" and dlg.dest.text() == ""  # cancel leaves fields alone, no crash


def test_regression_literalpath_empty_string(qtbot, db, app, gdrive):
    assert _start_dir("") and _start_dir("   ") and _start_dir('""')
    db.select_employee("isha")
    dlg = AddFolderDialog(db, "isha")
    qtbot.addWidget(dlg)
    dlg.source.setText("")
    dlg.dest.setText("")
    dlg.save()  # must not raise
    assert dlg.result_connection is None and not dlg.save_btn.isEnabled()


def test_add_folder_saves_and_syncs(qtbot, db, app, gdrive, tmp_path, monkeypatch):
    db.select_employee("isha")
    src = tmp_path / "Work Files"
    make_file(src / "deck.pdf", "deck")
    win = MainWindow(db)
    qtbot.addWidget(win)

    def fake_exec(self):
        self.drive_combo.setCurrentIndex(1)
        self.source.setText(str(src))
        self.dest.setText(str(isha_dest(gdrive)))
        assert self.check(), self.status.text()
        self.save()
        return 1

    monkeypatch.setattr(AddFolderDialog, "exec", fake_exec)
    import syncx.engine as eng
    monkeypatch.setattr(eng, "STABLE_SECONDS", 0)
    monkeypatch.setattr(eng.SyncEngine.__init__, "__defaults__", (None, None, 0, None))
    win.add_folder()
    qtbot.waitUntil(lambda: win.thread is None, timeout=10000)
    assert (isha_dest(gdrive) / "deck.pdf").read_text() == "deck"
    assert win.table.rowCount() == 1


def test_regression_employee_change_updates_window(qtbot, db, app, gdrive, monkeypatch):
    db.select_employee("isha")
    win = MainWindow(db)
    qtbot.addWidget(win)
    assert win.emp_name.text() == "Isha"
    db.select_employee("rishab")
    win.refresh()
    assert win.emp_name.text() == "Rishab" and win.emp_badge.text() == "Owner"


def test_remove_connection_from_window(qtbot, db, app, gdrive, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    db.select_employee("isha")
    src = tmp_path / "w"
    src.mkdir()
    c = db.add_connection("isha", str(src), str(isha_dest(gdrive)), "gloria drive ai")
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.table.selectRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    qtbot.mouseClick(win.remove_btn, Qt.LeftButton)
    assert db.connections("isha") == [] and db.connection(c.id).removed_at


def test_pause_resume(qtbot, db, app, gdrive):
    db.select_employee("isha")
    win = MainWindow(db)
    qtbot.addWidget(win)
    qtbot.mouseClick(win.pause_btn, Qt.LeftButton)
    assert db.get_setting("global_paused") == "1" and win.pause_btn.text() == "Resume"
    qtbot.mouseClick(win.pause_btn, Qt.LeftButton)
    qtbot.waitUntil(lambda: win.thread is None, timeout=10000)
    assert db.get_setting("global_paused") == "0"


def test_whole_drive_can_be_chosen_saved_and_synced(qtbot, db, app, gdrive, tmp_path, monkeypatch):
    """C: as a whole drive: chosen from the list, saved as a whole-drive connection, then copied."""
    c_drive = tmp_path / "C"
    make_file(c_drive / "Users" / "isha" / "Desktop" / "deck.pdf", "deck")
    make_file(c_drive / "Users" / "isha" / "Pictures" / "Family" / "home.jpg", "photo")
    make_file(c_drive / "Windows" / "System32" / "x.dll", "system")
    make_file(c_drive / "Users" / "isha" / "Downloads" / "setup.exe", "installer")
    monkeypatch.setenv("SYNCX_LOCAL_DRIVES", str(c_drive))
    db.select_employee("isha")
    db.set_setting("whole_drive_free_gb", "0.001")
    win = MainWindow(db)
    qtbot.addWidget(win)

    def fake_exec(self):
        self.drive_combo.setCurrentIndex(1)
        assert not self.drive_pick.isVisibleTo(self) and self.source.isVisibleTo(self)
        self.kind.setCurrentIndex(1)
        assert self.whole_drive and self.drive_pick.isVisibleTo(self) and not self.source.isVisibleTo(self)
        assert self.drive_pick.count() == 1 and self.source.text() == str(c_drive)
        self.dest.setText(str(isha_dest(gdrive)))
        assert self.check(), self.status.text()
        self.show_preview()
        assert "2 file(s)" in self.preview.text() and "Left out:" in self.preview.text()
        self.save()
        return 1

    monkeypatch.setattr(AddFolderDialog, "exec", fake_exec)
    import syncx.engine as eng
    monkeypatch.setattr(eng.SyncEngine.__init__, "__defaults__", (None, None, 0, None))
    win.add_folder()
    qtbot.waitUntil(lambda: win.thread is None, timeout=10000)
    (conn,) = db.connections("isha")
    assert conn.mode == "whole_drive" and conn.source_path == str(c_drive)
    base = isha_dest(gdrive) / db.drive_folder(conn.id, c_drive)
    assert (base / "Users" / "isha" / "Desktop" / "deck.pdf").read_text() == "deck"
    assert (base / "Users" / "isha" / "Pictures" / "Family" / "home.jpg").exists(), "personal files are copied"
    assert not (base / "Windows").exists() and not (base / "Users" / "isha" / "Downloads" / "setup.exe").exists()
    assert win.table.item(0, 2).text().startswith("Whole drive")

    # Editing keeps it a whole drive.
    dlg = AddFolderDialog(db, "isha", editing=conn, mounts=win.mounts)
    qtbot.addWidget(dlg)
    assert dlg.whole_drive and dlg.source.text() == str(c_drive) and dlg.check(), dlg.status.text()
