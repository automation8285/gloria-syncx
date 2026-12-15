"""Start the window: first-run setup if needed, then the dashboard."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_NAME, APP_ORG, scheduler
from ..db import Database
from ..locks import FileLock, LockBusy
from . import theme
from .widgets import app_icon


def make_app() -> QApplication:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.QSS)
    app.setWindowIcon(app_icon())
    return app


def ensure_background(db: Database) -> None:
    if db.get_setting("autostart", "1") != "1":
        return
    try:
        if not scheduler.is_installed():
            scheduler.install()
        scheduler.start_now()
    except Exception:
        pass  # the window still syncs while open; Settings shows the option again


def run_gui() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = make_app()
    gui_lock = FileLock("window")
    try:
        gui_lock.acquire()
    except LockBusy:
        QMessageBox.information(None, "Gloria Sync Manager", "Gloria Sync Manager is already open.")
        return 0
    db = Database()
    from .first_run import FirstRunDialog
    from .main_window import MainWindow

    first = db.selected_employee_key() is None
    if first:
        dlg = FirstRunDialog(db)
        if not dlg.exec():
            return 0
    win = MainWindow(db)
    win.show()
    ensure_background(db)
    if first:
        win.add_folder()  # guide straight into the first connection; it starts syncing on save
    code = app.exec()
    gui_lock.release()
    return code
