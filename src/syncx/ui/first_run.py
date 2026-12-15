"""First launch: welcome, choose who you are, check Google Drive."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, drive
from ..db import Database
from ..employees import EMPLOYEES, by_key
from .widgets import card, label, logo_pixmap


ROW_H = 34


def employee_list(selected: str | None = None) -> QListWidget:
    """All registered employees with a role badge. Nothing is pre-selected unless asked."""
    from .widgets import pill_text

    lw = QListWidget()
    lw.setSelectionMode(QListWidget.SingleSelection)
    for e in EMPLOYEES:
        it = QListWidgetItem()
        it.setData(Qt.UserRole, e.key)
        it.setData(Qt.AccessibleTextRole, f"{e.name}, {e.role}")
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(8, 2, 8, 2)
        name = QLabel(e.name)
        name.setStyleSheet("font-size: 14px; font-weight: 600;")
        hl.addWidget(name)
        hl.addStretch(1)
        badge = pill_text(e.role)
        badge.setFixedHeight(22)
        hl.addWidget(badge, 0, Qt.AlignVCenter)
        it.setSizeHint(QSize(row.sizeHint().width(), ROW_H))
        lw.addItem(it)
        lw.setItemWidget(it, row)
        if e.key == selected:
            it.setSelected(True)
            lw.setCurrentItem(it)
    lw.setSpacing(0)
    lw.setFixedHeight(ROW_H * len(EMPLOYEES) + 16)  # all names visible, no empty space
    return lw


def selected_key(lw: QListWidget) -> str | None:
    items = lw.selectedItems()
    return items[0].data(Qt.UserRole) if items else None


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
        l1.addWidget(label("Who is using this computer? This only sets up SyncX here. "
                           "What you can open is still decided by your Google Drive access.", "Muted", wrap=True))
        self.list = employee_list()
        l1.addWidget(self.list)
        self.role = label("Select your name to continue.", "Muted")
        l1.addWidget(self.role)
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
        l2.addWidget(label("Next, add your first folder. SyncX will start copying right away and keep "
                           "checking every 5 minutes, also after you close the window.", "Muted", wrap=True))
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

        self.list.itemSelectionChanged.connect(self._picked)
        self.next.clicked.connect(self._next)
        self.back.clicked.connect(lambda: self._go(0))
        self.recheck.clicked.connect(self._check_drive)

    def selected_key(self) -> str | None:
        return selected_key(self.list)

    def _picked(self) -> None:
        e = by_key(self.selected_key())
        self.next.setEnabled(e is not None)
        if e:
            self.role.setText(f"{e.name}  ·  {e.role}")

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
