"""Add Folder / Edit Connection dialog."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .. import drive
from ..db import Connection, Database
from ..employees import by_key, suggested_destination_parts
from ..engine import _walk
from ..validation import validate
from .widgets import card, label


def _start_dir(text: str, fallback: Path | None = None) -> str:
    """A folder the picker can open. Never an empty string."""
    for cand in (text.strip().strip('"'), str(fallback) if fallback else ""):
        if cand:
            try:
                p = Path(os.path.expanduser(cand))
                while not p.is_dir() and p != p.parent:
                    p = p.parent
                if p.is_dir():
                    return str(p)
            except (OSError, ValueError):
                pass
    return str(Path.home())


def pick_folder(parent: QWidget, title: str, start: str) -> str:
    """Native folder picker. Returns '' when cancelled; never raises."""
    try:
        return QFileDialog.getExistingDirectory(parent, title, start, QFileDialog.ShowDirsOnly) or ""
    except Exception:  # the picker must never take the app down
        return ""


class AddFolderDialog(QDialog):
    def __init__(self, db: Database, employee_key: str, parent: QWidget | None = None,
                 editing: Connection | None = None, mounts: list[drive.DriveMount] | None = None):
        super().__init__(parent)
        self.db = db
        self.employee = by_key(employee_key)
        self.editing = editing
        self.mounts = drive.detect() if mounts is None else mounts
        self.result_connection: Connection | None = None
        self.setWindowTitle("Edit connection" if editing else "Add folder")
        self.setMinimumWidth(640)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(14)
        root.addWidget(label("Edit folder connection" if editing else "Add a folder to sync", "H1"))
        root.addWidget(label("Gloria Sync Manager copies new and changed files from your computer to Gloria's Shared Drive. "
                             "Your files stay where they are. Nothing is ever deleted.", "Muted", wrap=True))

        box = card()
        g = QGridLayout(box)
        g.setContentsMargins(18, 18, 18, 18)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)

        g.addWidget(label("Local work folder", "CardTitle"), 0, 0, 1, 2)
        self.source = QLineEdit()
        self.source.setPlaceholderText("For example D:\\Work\\Proposals")
        self.source_btn = QPushButton("Browse…")
        g.addWidget(self.source, 1, 0)
        g.addWidget(self.source_btn, 1, 1)

        g.addWidget(label("Gloria Shared Drive", "CardTitle"), 2, 0, 1, 2)
        self.drive_combo = QComboBox()
        g.addWidget(self.drive_combo, 3, 0, 1, 2)

        g.addWidget(label("Destination folder", "CardTitle"), 4, 0, 1, 2)
        self.dest = QLineEdit()
        self.dest.setPlaceholderText("A folder inside the Gloria Shared Drive")
        self.dest_btn = QPushButton("Browse…")
        g.addWidget(self.dest, 5, 0)
        g.addWidget(self.dest_btn, 5, 1)
        root.addWidget(box)

        self.status = label("", "Muted", wrap=True)
        root.addWidget(self.status)
        self.preview = label("", "Muted", wrap=True)
        self.preview.setTextFormat(Qt.PlainText)
        root.addWidget(self.preview)

        row = QHBoxLayout()
        self.preview_btn = QPushButton("Preview")
        row.addWidget(self.preview_btn)
        row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.save_btn = QPushButton("Save && Sync")
        self.save_btn.setObjectName("Primary")
        self.save_btn.setDefault(True)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.save_btn)
        root.addLayout(row)

        self.source_btn.clicked.connect(self.browse_source)
        self.dest_btn.clicked.connect(self.browse_dest)
        self.drive_combo.currentIndexChanged.connect(self._drive_changed)
        self.preview_btn.clicked.connect(self.show_preview)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn.clicked.connect(self.save)
        self.source.textChanged.connect(self.check)
        self.dest.textChanged.connect(self.check)

        self._fill_drives()
        if editing:
            self.source.setText(editing.source_path)
            self.dest.setText(editing.dest_path)
        self.check()

    # ---------- drives ----------
    def _fill_drives(self) -> None:
        self.drive_combo.blockSignals(True)
        self.drive_combo.clear()
        gl = [d for m in self.mounts for d in m.gloria_drives]
        if not gl:
            self.drive_combo.addItem("No Gloria Shared Drive found. Open Google Drive and sign in.", None)
            self.drive_combo.setEnabled(False)
        else:
            if len(gl) > 1:
                self.drive_combo.addItem("Choose the Gloria Shared Drive…", None)
            for d in gl:
                self.drive_combo.addItem(f"{d.name}   ({d.path})", str(d.path))
            self.drive_combo.setEnabled(True)
        self.drive_combo.blockSignals(False)
        if len(gl) == 1 and not self.editing:
            self._drive_changed()

    def _drive_changed(self) -> None:
        root = self.drive_combo.currentData()
        if not root or self.editing:
            return
        suggested = Path(root).joinpath(*suggested_destination_parts(self.employee)) if self.employee else None
        if suggested and suggested.is_dir() and not self.dest.text().strip():
            self.dest.setText(str(suggested))

    # ---------- browse ----------
    def browse_source(self) -> None:
        path = pick_folder(self, "Choose your local work folder", _start_dir(self.source.text()))
        if path:
            self.source.setText(os.path.normpath(path))

    def browse_dest(self) -> None:
        fallback = self.drive_combo.currentData()
        path = pick_folder(self, "Choose the destination in the Gloria Shared Drive",
                           _start_dir(self.dest.text(), Path(fallback) if fallback else None))
        if path:
            self.dest.setText(os.path.normpath(path))

    # ---------- validation, preview, save ----------
    def _existing(self) -> list[Connection]:
        return self.db.connections(self.employee.key) if self.employee else []

    def check(self) -> bool:
        if not self.source.text().strip() and not self.dest.text().strip():
            self.status.setObjectName("Muted")
            self.status.setText("Choose a local folder and a destination.")
            self._restyle()
            self.save_btn.setEnabled(False)
            return False
        r = validate(self.source.text(), self.dest.text(), self._existing(),
                     self.editing.id if self.editing else None, mounts=self.mounts,
                     employee_key=self.employee.key if self.employee else None)
        self.status.setObjectName("Ok" if r.ok else "Error")
        self.status.setText(f"Ready. Files will be copied to {r.shared_drive}." if r.ok else r.message)
        self._restyle()
        self.save_btn.setEnabled(r.ok)
        return r.ok

    def _restyle(self) -> None:
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def show_preview(self) -> None:
        r = validate(self.source.text(), self.dest.text(), self._existing(),
                     self.editing.id if self.editing else None, mounts=self.mounts,
                     employee_key=self.employee.key if self.employee else None)
        if not r.ok:
            self.check()
            return
        count, size, sample = 0, 0, []
        for _abs, rel, st in _walk(r.source):
            count += 1
            size += st.st_size
            if len(sample) < 5:
                sample.append(str(Path(r.dest) / rel))
            if count >= 20000:
                break
        lines = [f"{count} file(s), {size / 1_048_576:.1f} MB will be checked. Examples of where they go:"]
        lines += [f"  {s}" for s in sample] or ["  (the folder is empty)"]
        self.preview.setText("\n".join(lines))

    def save(self) -> None:
        if not self.employee:
            return
        r = validate(self.source.text(), self.dest.text(), self._existing(),
                     self.editing.id if self.editing else None, mounts=self.mounts,
                     employee_key=self.employee.key if self.employee else None)
        if not r.ok:
            self.check()
            return
        try:
            if self.editing:
                self.db.update_connection_paths(self.editing.id, str(r.source), str(r.dest), r.shared_drive)
                self.result_connection = self.db.connection(self.editing.id)
            else:
                self.result_connection = self.db.add_connection(self.employee.key, str(r.source), str(r.dest),
                                                                r.shared_drive)
        except Exception as e:  # show, never crash
            self.status.setObjectName("Error")
            self.status.setText(f"Could not save: {e}")
            self._restyle()
            return
        self.accept()


__all__ = ["AddFolderDialog", "pick_folder", "_start_dir", "QLabel"]
