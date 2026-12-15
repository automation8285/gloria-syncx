"""Settings, Sync History and About."""

from __future__ import annotations

import csv
import io
import os
import sys
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__, drive, paths, scheduler
from ..db import Database
from ..employees import by_key
from .first_run import employee_list, selected_key
from .widgets import card, label


class SettingsDialog(QDialog):
    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.changed_employee = False
        self.setWindowTitle("Settings")
        self.setMinimumSize(520, 780)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(12)
        root.addWidget(label("Settings", "H1"))

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 18, 18, 18)
        bl.addWidget(label("PROFILE ON THIS COMPUTER", "CardTitle"))
        bl.addWidget(label("Each person keeps their own folder connections. Switching shows that "
                           "person's connections only; nothing is mixed.", "Muted", wrap=True))
        self.list = employee_list(db.selected_employee_key())
        self.list.setMinimumHeight(260)
        bl.addWidget(self.list)
        root.addWidget(box)

        box2 = card()
        b2 = QVBoxLayout(box2)
        b2.setContentsMargins(18, 18, 18, 18)
        b2.addWidget(label("BACKGROUND SYNC", "CardTitle"))
        self.autostart = QCheckBox("Start SyncX in the background when I sign in (every 5 minutes)")
        self.autostart.setChecked(db.get_setting("autostart", "1") == "1")
        b2.addWidget(self.autostart)
        logs = QPushButton("Open log folder")
        logs.clicked.connect(lambda: open_path(paths.log_dir()))
        b2.addWidget(logs, 0, Qt.AlignLeft)
        root.addWidget(box2)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        save = QPushButton("Save")
        save.setObjectName("Primary")
        row.addWidget(cancel)
        row.addWidget(save)
        root.addLayout(row)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.save)

    def save(self) -> None:
        key = selected_key(self.list)
        if key and by_key(key) and key != self.db.selected_employee_key():
            self.db.select_employee(key)
            self.changed_employee = True
        want = "1" if self.autostart.isChecked() else "0"
        if want != self.db.get_setting("autostart", "1"):
            self.db.set_setting("autostart", want)
            ok, msg = scheduler.install() if want == "1" else scheduler.uninstall()
            if not ok and msg:
                QMessageBox.warning(self, "Background sync", msg)
        self.accept()


class HistoryDialog(QDialog):
    def __init__(self, db: Database, employee_key: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Sync history")
        self.resize(900, 520)
        self.rows = db.history(employee_key)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.addWidget(label("Sync history", "H1"))
        root.addWidget(label("Local copies only. A copied file reaches Google's servers when Google Drive "
                             "finishes uploading it.", "Muted", wrap=True))
        cols = ["Started", "Folder", "Trigger", "Result", "Copied", "Already synced", "Conflicts", "Errors"]
        t = QTableWidget(len(self.rows), len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setAlternatingRowColors(True)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for i, r in enumerate(self.rows):
            vals = [r["started_at"].replace("T", " ")[:19], r["source_path"], r["trigger"], r["status"],
                    r["copied"], r["already_synced"], r["conflicts"], r["errors"]]
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(str(v)))
        root.addWidget(t, 1)
        row = QHBoxLayout()
        exp = QPushButton("Export CSV")
        exp.clicked.connect(self.export)
        row.addWidget(exp)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        root.addLayout(row)

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export sync history", str(Path.home() / "SyncX history.csv"),
                                              "CSV (*.csv)")
        if path:
            write_history_csv(self.rows, Path(path))


def write_history_csv(rows, path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["started_at", "finished_at", "source", "destination", "trigger", "status", "copied",
                    "already_synced", "conflicts", "errors", "message"])
        for r in rows:
            w.writerow([r["started_at"], r["finished_at"], r["source_path"], r["dest_path"], r["trigger"],
                        r["status"], r["copied"], r["already_synced"], r["conflicts"], r["errors"], r["message"]])


def export_diagnostics(db: Database, path: Path) -> None:
    """Logs plus a short summary. No file contents and no database copy."""
    key = db.selected_employee_key()
    buf = io.StringIO()
    buf.write(f"SyncX {__version__} on {sys.platform}\nEmployee: {key}\n")
    buf.write(f"Background at login: {scheduler.is_installed()}\n\nGoogle Drive:\n")
    for m in drive.detect():
        buf.write(f"  {m.label}: {[d.name for d in m.shared_drives]}\n")
    buf.write("\nConnections:\n")
    for c in db.connections(key, include_removed=True) if key else []:
        buf.write(f"  {c.id[:8]} {c.source_path} -> {c.dest_path} status={c.last_status} paused={c.paused} "
                  f"removed={c.removed_at} last={c.last_sync_at} error={c.last_error}\n")
        for f in db.failures(c.id)[:50]:
            buf.write(f"     failed: {f['rel_path']} x{f['attempts']} {f['last_error']}\n")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("summary.txt", buf.getvalue())
        for p in paths.log_dir().glob("*.log*"):
            z.write(p, f"logs/{p.name}")


def open_path(p: str | Path) -> bool:
    p = Path(p)
    if not p.exists():
        return False
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


def about(parent: QWidget) -> None:
    QMessageBox.about(parent, "About SyncX",
                      f"<b>SyncX for Gloria World</b><br>Version {__version__}<br><br>"
                      "Copies new and changed files from your computer to Gloria's Shared Drive through "
                      "Google Drive for Desktop. Nothing is ever deleted. Gloria's filing system sorts "
                      "the files after they arrive.<br><br>Data folder: " + str(paths.data_dir()))


__all__ = ["SettingsDialog", "HistoryDialog", "export_diagnostics", "write_history_csv", "open_path", "about",
           "os"]
