"""First launch: welcome, choose who you are, check Google Drive."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, drive
from ..db import Database
from ..employees import EMPLOYEES, by_key
from .widgets import card, label, logo_pixmap


def employee_list(selected: str | None = None) -> QComboBox:
    """Dropdown of all registered employees. Starts on "Select your name" unless one is given."""
    cb = QComboBox()
    cb.setMinimumHeight(38)
    cb.addItem("Select your name…", None)
    for e in EMPLOYEES:
        cb.addItem(f"{e.name}   ·   {e.role}", e.key)
    cb.setMaxVisibleItems(len(EMPLOYEES) + 1)
    idx = cb.findData(selected) if selected else 0
    cb.setCurrentIndex(max(idx, 0))
    return cb


def selected_key(cb: QComboBox) -> str | None:
    return cb.currentData()


class FirstRunDialog(QDialog):
    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Welcome to SyncX")
        self.setMinimumWidth(540)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(10)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(logo_pixmap(40))
        head.addWidget(logo)
        t = QVBoxLayout()
        t.addWidget(label("Welcome to SyncX", "H1"))
        t.addWidget(label(f"Gloria World  ·  version {__version__}", "Muted"))
        head.addLayout(t)
        head.addStretch(1)
        root.addLayout(head)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        # Page 1: who are you
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.addWidget(label("Setup takes two steps:", None))
        l1.addWidget(label("1.  Choose your name below.\n"
                           "2.  Pick the folder on this computer where you keep your work files. SyncX then copies "
                           "new and changed files from it into your folder in Gloria's Google Shared Drive, "
                           "every 5 minutes. Your own files are never moved or deleted.", "Muted", wrap=True))
        self.list = employee_list()
        l1.addWidget(self.list)
        self.role = label("Select your name to continue.", "Muted", wrap=True)
        l1.addWidget(self.role)
        l1.addStretch(1)
        self.pages.addWidget(p1)

        # Page 2: Google Drive check
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(0, 0, 0, 0)
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 18, 18, 18)
        bl.addWidget(label("GOOGLE DRIVE", "CardTitle"))
        self.drive_text = label("", wrap=True)
        bl.addWidget(self.drive_text)
        self.recheck = QPushButton("Check again")
        bl.addWidget(self.recheck, 0, Qt.AlignLeft)
        l2.addWidget(box)
        l2.addWidget(label("Next: click \"Add my first folder\". In the window that opens:\n"
                           "1.  Local work folder: click Browse and pick the folder on this computer you work in.\n"
                           "2.  Destination: it is filled in for you (your folder in Gloria's Shared Drive). "
                           "Change it only if Rakesh or Rishab asked you to.\n"
                           "3.  Click Save & Sync. Copying starts at once and repeats every 5 minutes, "
                           "even after you close SyncX.", "Muted", wrap=True))
        l2.addStretch(1)
        self.pages.addWidget(p2)

        row = QHBoxLayout()
        self.back = QPushButton("Back")
        self.back.setVisible(False)
        row.addWidget(self.back)
        row.addStretch(1)
        self.next = QPushButton("Continue")
        self.next.setObjectName("Primary")
        self.next.setEnabled(False)
        row.addWidget(self.next)
        root.addLayout(row)

        self.list.currentIndexChanged.connect(self._picked)
        self.next.clicked.connect(self._next)
        self.back.clicked.connect(lambda: self._go(0))
        self.recheck.clicked.connect(self._check_drive)

    def selected_key(self) -> str | None:
        return selected_key(self.list)

    def _picked(self) -> None:
        e = by_key(self.selected_key())
        self.next.setEnabled(e is not None)
        if e:
            from ..employees import suggested_destination_parts
            where = " > ".join(suggested_destination_parts(e))
            self.role.setText(f"Hi {e.name} ({e.role}). Your files will usually go to {where} in the Gloria Shared Drive. "
                              "Click Continue.")
        else:
            self.role.setText("Select your name to continue.")

    def _go(self, i: int) -> None:
        self.pages.setCurrentIndex(i)
        self.back.setVisible(i > 0)
        self.next.setText("Add my first folder" if i == 1 else "Continue")
        self.next.setEnabled(i == 1 or self.selected_key() is not None)

    def _check_drive(self) -> None:
        mounts = drive.detect()
        gl = drive.gloria_drives(mounts)
        if gl:
            self.drive_text.setText("Found: " + ", ".join(f"{d.name}" for d in gl) +
                                    f"\n{gl[0].path.parent}")
        elif mounts:
            self.drive_text.setText("Google Drive is running, but no Gloria Shared Drive is visible. "
                                    "Ask Rakesh or Rishab to give you access to Gloria's Shared Drive.")
        else:
            self.drive_text.setText("Google Drive for Desktop was not found. Install it, sign in with your "
                                    "gloriaworld.in account, then press Check again.")

    def _next(self) -> None:
        if self.pages.currentIndex() == 0:
            if not self.selected_key():
                return
            self._check_drive()
            self._go(1)
            return
        key = self.selected_key()
        if key:
            self.db.select_employee(key)
            self.accept()
