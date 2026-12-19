"""Main dashboard."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import __version__, drive, scheduler
from ..db import Database
from ..employees import by_key
from ..engine import Progress, SyncEngine
from . import theme
from .add_folder import AddFolderDialog
from .dialogs import (HistoryDialog, SettingsDialog, about, export_diagnostics, open_path, write_history_csv)
from .widgets import GlassBackground, SyncIcon, card, label, logo_pixmap, pill, stat_block

COLS = ["Source folder", "Destination folder", "Sync mode", "Status", "Files copied", "Last sync", "Progress"]


def ago(iso: str | None) -> str:
    if not iso:
        return "Never"
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    s = int((datetime.now(timezone.utc) - t).total_seconds())
    if s < 60:
        return "Just now"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    return t.astimezone().strftime("%d %b %Y %H:%M")


class SyncWorker(QObject):
    progress = Signal(object)
    finished = Signal(list)

    def __init__(self, db_path: Path, employee_key: str, connection_ids: list[str] | None, trigger: str):
        super().__init__()
        self.db_path = db_path
        self.employee_key = employee_key
        self.connection_ids = connection_ids
        self.trigger = trigger
        self.cancel = threading.Event()

    def run(self) -> None:
        db = Database(self.db_path)  # own connection for this thread
        try:
            eng = SyncEngine(db, on_progress=self.progress.emit, cancel=self.cancel)
            if self.connection_ids is None:
                res = eng.run_all(self.employee_key, self.trigger)
            else:
                res = [eng.run_connection(c, self.trigger) for c in self.connection_ids if not self.cancel.is_set()]
        finally:
            db.close()
        self.finished.emit(res)


class MainWindow(QMainWindow):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.thread: QThread | None = None
        self.worker: SyncWorker | None = None
        self.progress: dict[str, Progress] = {}
        self.row_bars: dict[str, QProgressBar] = {}
        self.mounts: list[drive.DriveMount] = []
        self.setWindowTitle("Gloria Sync Manager")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)

        rootw = GlassBackground()
        self.setCentralWidget(rootw)
        root = QVBoxLayout(rootw)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._top_bar())

        body = QVBoxLayout()
        body.setContentsMargins(24, 20, 24, 20)
        body.setSpacing(16)
        root.addLayout(body, 1)

        cards = QHBoxLayout()
        cards.setSpacing(16)
        cards.addWidget(self._employee_card(), 1)
        cards.addWidget(self._drive_card(), 1)
        cards.addWidget(self._sync_card(), 1)
        body.addLayout(cards)
        body.addWidget(self._status_bar())

        actions = QHBoxLayout()
        actions.addWidget(label("Folder connections", "CardValue"))
        actions.addStretch(1)
        self.add_btn = QPushButton("Add Folder or Drive")
        self.add_btn.setObjectName("Primary")
        self.sync_btn = QPushButton("Start Sync")
        self.pause_btn = QPushButton("Pause")
        for b in (self.add_btn, self.sync_btn, self.pause_btn):
            b.setMinimumWidth(120)
            actions.addWidget(b)
        body.addLayout(actions)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(46)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        for i in range(2, len(COLS)):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        body.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.more_btn = QPushButton("More")
        self.edit_btn = QPushButton("Edit Connection")
        self.remove_btn = QPushButton("Remove Connection")
        self.remove_btn.setObjectName("Danger")
        self.history_btn = QPushButton("Sync History")
        for b in (self.more_btn, self.edit_btn, self.remove_btn):
            bottom.addWidget(b)
        bottom.addStretch(1)
        bottom.addWidget(self.history_btn)
        body.addLayout(bottom)
        self._build_more_menu()

        self.add_btn.clicked.connect(self.add_folder)
        self.sync_btn.clicked.connect(lambda: self.start_sync())
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.edit_btn.clicked.connect(self.edit_connection)
        self.remove_btn.clicked.connect(self.remove_connection)
        self.history_btn.clicked.connect(self.show_history)
        self.settings_btn.clicked.connect(self.open_settings)
        self.table.itemSelectionChanged.connect(self._update_buttons)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(5000)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start()
        self.schedule_timer = QTimer(self)
        self.schedule_timer.setInterval(int(self.db.get_setting("interval_seconds", "300") or 300) * 1000)
        self.schedule_timer.timeout.connect(self._scheduled_tick)
        self.schedule_timer.start()
        self._next_at = datetime.now().timestamp() + self.schedule_timer.interval() / 1000
        self.refresh_drive()
        self.refresh()

    # ---------- layout pieces ----------
    def _top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(24, 12, 24, 12)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(34))
        lay.addWidget(logo)
        lay.addWidget(label("Gloria Sync Manager", "Brand"))
        lay.addSpacing(8)
        lay.addWidget(label(f"v{__version__}", "Muted"))
        lay.addStretch(1)
        self.conn_pill = pill("pending")
        lay.addWidget(self.conn_pill)
        self.settings_btn = QPushButton("Settings")
        lay.addWidget(self.settings_btn)
        return bar

    def _employee_card(self) -> QWidget:
        c = card()
        lay = QVBoxLayout(c)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(label("EMPLOYEE", "CardTitle"))
        row = QHBoxLayout()
        self.emp_name = label("", "CardValue")
        row.addWidget(self.emp_name)
        self.emp_badge = QLabel()
        row.addWidget(self.emp_badge)
        row.addStretch(1)
        lay.addLayout(row)
        self.emp_conns = label("", "Muted")
        lay.addWidget(self.emp_conns)
        lay.addStretch(1)
        return c

    def _drive_card(self) -> QWidget:
        c = card()
        lay = QVBoxLayout(c)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(label("GOOGLE DRIVE", "CardTitle"))
        self.drive_name = label("", "CardValue")
        lay.addWidget(self.drive_name)
        self.drive_loc = label("", "Muted", wrap=True)
        lay.addWidget(self.drive_loc)
        self.drive_state = QLabel()
        lay.addWidget(self.drive_state, 0, Qt.AlignLeft)
        lay.addStretch(1)
        return c

    def _sync_card(self) -> QWidget:
        c = card()
        lay = QVBoxLayout(c)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(label("SYNCHRONIZATION", "CardTitle"))
        self.last_ok = label("", "CardValue")
        lay.addWidget(self.last_ok)
        grid = QHBoxLayout()
        w1, self.s_copied = stat_block("Copied", "0")
        w2, self.s_already = stat_block("Already synced", "0")
        w3, self.s_conf = stat_block("Conflicts", "0")
        w4, self.s_err = stat_block("Errors", "0")
        for w in (w1, w2, w3, w4):
            grid.addWidget(w)
        lay.addLayout(grid)
        self.next_sync = label("", "Muted")
        lay.addWidget(self.next_sync)
        return c

    def _status_bar(self) -> QWidget:
        c = card()
        lay = QHBoxLayout(c)
        lay.setContentsMargins(18, 12, 18, 12)
        self.icon = SyncIcon()
        lay.addWidget(self.icon)
        col = QVBoxLayout()
        col.setSpacing(4)
        top = QHBoxLayout()
        self.activity = label("Idle", None)
        self.activity.setStyleSheet("font-weight: 600;")
        top.addWidget(self.activity)
        top.addStretch(1)
        self.pending_lbl = label("", "Muted")
        top.addWidget(self.pending_lbl)
        self.percent_lbl = label("", "Muted")
        top.addWidget(self.percent_lbl)
        col.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedHeight(8)
        col.addWidget(self.bar)
        self.current_file = label("", "Muted")
        col.addWidget(self.current_file)
        lay.addLayout(col, 1)
        return c

    def _build_more_menu(self) -> None:
        m = QMenu(self)
        self.act_retry = m.addAction("Retry failed files", self.retry_failed)
        self.act_pause_one = m.addAction("Pause or resume this folder", self.toggle_pause_one)
        self.act_resync = m.addAction("Copy this folder again (resync)", self.resync_one)
        m.addSeparator()
        self.act_open_src = m.addAction("Open local source folder", lambda: self._open("source_path"))
        self.act_open_dst = m.addAction("Open destination folder", lambda: self._open("dest_path"))
        m.addSeparator()
        m.addAction("Refresh Drive detection", self.refresh_drive)
        m.addAction("Export diagnostics", self.export_diag)
        m.addAction("Export sync history", self.export_history)
        m.addSeparator()
        m.addAction("About Gloria Sync Manager", lambda: about(self))
        self.more_btn.setMenu(m)

    # ---------- state ----------
    @property
    def employee_key(self) -> str | None:
        return self.db.selected_employee_key()

    def selected_connection_id(self) -> str | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        it = self.table.item(rows[0].row(), 0)
        return it.data(Qt.UserRole) if it else None

    def _update_buttons(self) -> None:
        has = self.selected_connection_id() is not None
        for w in (self.edit_btn, self.remove_btn, self.act_retry, self.act_pause_one, self.act_resync,
                  self.act_open_src, self.act_open_dst):
            w.setEnabled(has)
        busy = self.thread is not None
        self.sync_btn.setEnabled(not busy and bool(self.employee_key))
        paused = self.db.get_setting("global_paused") == "1"
        self.pause_btn.setText("Resume" if paused else "Pause")

    def refresh_drive(self) -> None:
        self.mounts = drive.detect()
        gl = drive.gloria_drives(self.mounts)
        if gl:
            self.drive_name.setText(", ".join(d.name for d in gl))
            self.drive_loc.setText(str(gl[0].path.parent.parent))
            self._set_pill(self.drive_state, "Available", theme.SUCCESS, "#ECFDF3")
            self._set_pill(self.conn_pill, "Google Drive connected", theme.SUCCESS, "#ECFDF3")
        elif self.mounts:
            self.drive_name.setText("No Gloria drive")
            self.drive_loc.setText("Google Drive is running, but Gloria_Brain or gloria drive ai is not visible.")
            self._set_pill(self.drive_state, "No access", theme.WARNING, "#FFF7ED")
            self._set_pill(self.conn_pill, "Gloria drive not found", theme.WARNING, "#FFF7ED")
        else:
            self.drive_name.setText("Not detected")
            self.drive_loc.setText("Open Google Drive for Desktop and sign in.")
            self._set_pill(self.drive_state, "Disconnected", theme.ERROR, "#FEF2F2")
            self._set_pill(self.conn_pill, "Google Drive disconnected", theme.ERROR, "#FEF2F2")

    @staticmethod
    def _set_pill(lb: QLabel, text: str, fg: str, bg: str) -> None:
        lb.setText(text)
        lb.setStyleSheet(f"QLabel {{ color: {fg}; background: {bg}; border-radius: 10px; padding: 3px 10px;"
                         f" font-size: 12px; font-weight: 600; }}")

    def refresh(self) -> None:
        key = self.employee_key
        emp = by_key(key)
        conns = self.db.connections(key) if key else []
        self.emp_name.setText(emp.name if emp else "No profile")
        if emp:
            fg, bg = (theme.ACCENT, theme.ACCENT_SOFT) if emp.role == "Owner" else (theme.MUTED, "#F1F5F9")
            self._set_pill(self.emp_badge, emp.role, fg, bg)
        self.emp_conns.setText(f"{len(conns)} active folder connection{'s' if len(conns) != 1 else ''}")

        sel = self.selected_connection_id()
        if self.thread is not None:
            # Rebuilding the rows mid-sync would reset the moving bars; just refresh the cards.
            conns_changed = self.table.rowCount() != len(conns)
        else:
            conns_changed = True
        self.row_bars = self.row_bars if not conns_changed else {}
        if conns_changed:
            self.table.setRowCount(len(conns))
        if conns_changed:
            for i, c in enumerate(conns):
                what = ("Whole drive: new and changed files" if c.mode == "whole_drive"
                        else "Copy new and changed files")
                vals = [c.source_path, c.dest_path, what, None, str(c.files_copied),
                        ago(c.last_sync_at), None]
                for j, v in enumerate(vals):
                    if v is None:
                        continue
                    it = QTableWidgetItem(v)
                    it.setToolTip(v)
                    if j == 0:
                        it.setData(Qt.UserRole, c.id)
                    self.table.setItem(i, j, it)
                p = self.progress.get(c.id)
                status = "paused" if c.paused else ("syncing" if p and p.state == "syncing" else c.last_status)
                if status == "error" and c.last_error and "ermission" in c.last_error:
                    status = "permission_denied"
                holder = QWidget()
                hl = QHBoxLayout(holder)
                hl.setContentsMargins(6, 0, 6, 0)
                hl.addWidget(pill(status))
                hl.addStretch(1)
                if c.last_error and status in ("error", "permission_denied", "drive_disconnected"):
                    holder.setToolTip(c.last_error)
                self.table.setCellWidget(i, 3, holder)
                bar = QProgressBar()
                bar.setRange(0, 100)
                bar.setFixedHeight(8)
                bar.setValue(p.percent if p else (100 if c.last_status == "synced" else 0))
                self.row_bars[c.id] = bar
                wrap = QWidget()
                wl = QVBoxLayout(wrap)
                wl.setContentsMargins(8, 0, 8, 0)
                wl.addWidget(bar)
                wrap.setMinimumWidth(110)
                self.table.setCellWidget(i, 6, wrap)
                if c.id == sel:
                    self.table.selectRow(i)

        t = self.db.totals(key) if key else {"copied": 0, "already": 0, "conflicts": 0, "errors": 0, "last_ok": None}
        self.last_ok.setText(f"Last sync: {ago(t['last_ok'])}")
        self.s_copied.setText(str(t["copied"]))
        self.s_already.setText(str(t["already"]))
        self.s_conf.setText(str(t["conflicts"]))
        self.s_err.setText(str(t["errors"]))
        paused = self.db.get_setting("global_paused") == "1"
        if paused:
            self.next_sync.setText("Paused. Press Resume to continue.")
        else:
            mins = max(0, int((self._next_at - datetime.now().timestamp()) // 60))
            self.next_sync.setText(f"Next check in about {mins} min" if mins else "Next check within a minute")
        if self.thread is None:
            self.icon.set_state(False, theme.WARNING if paused else theme.MUTED)
            self.activity.setText("Paused" if paused else (
                "Live sync is on. New files are copied automatically." if conns else "Add a folder to start syncing"))
            if self.bar.maximum() == 0:
                self.bar.setRange(0, 100)
            if not paused and conns:
                self.bar.setValue(100)
            self.current_file.setText("")
            self.pending_lbl.setText("")
            self.percent_lbl.setText("")
        self._update_buttons()

    # ---------- sync ----------
    def _scheduled_tick(self) -> None:
        self._next_at = datetime.now().timestamp() + self.schedule_timer.interval() / 1000
        if self.db.get_setting("global_paused") != "1":
            self.start_sync(trigger="scheduled")

    def start_sync(self, connection_ids: list[str] | None = None, trigger: str = "manual") -> bool:
        key = self.employee_key
        if not key or self.thread is not None:
            return False
        if self.db.get_setting("global_paused") == "1" and trigger != "manual":
            return False
        if trigger == "manual" and self.db.get_setting("global_paused") == "1":
            self.db.set_setting("global_paused", "0")
        self.refresh_drive()
        self.thread = QThread(self)
        self.worker = SyncWorker(self.db.path, key, connection_ids, trigger)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._thread_done)
        self.icon.set_state(True, theme.ACCENT)
        self.activity.setText("Syncing…")
        self.thread.start()
        self._update_buttons()
        return True

    def _animate(self, bar: QProgressBar, value: int) -> None:
        if bar.maximum() == 0:  # leave the "busy" mode first
            bar.setRange(0, 100)
        anim = QPropertyAnimation(bar, b"value", bar)
        anim.setDuration(350)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(bar.value())
        anim.setEndValue(value)
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    def _on_progress(self, p: Progress) -> None:
        self.progress[p.connection_id] = Progress(p.connection_id, p.total, p.done, p.current, p.state, p.fraction)
        row_bar = self.row_bars.get(p.connection_id)
        if p.state == "scanning":
            self.activity.setText("Checking your folder for new files…")
            self.bar.setRange(0, 0)  # moving "busy" bar while we look
            if row_bar is not None:
                row_bar.setRange(0, 0)
        elif p.state == "syncing":
            self.activity.setText("Copying to Gloria's Drive…" if p.total else "Checking…")
            self._animate(self.bar, p.percent)
            if row_bar is not None:
                self._animate(row_bar, p.percent)
            self.percent_lbl.setText(f"{p.percent}%")
            self.pending_lbl.setText(f"{max(0, p.total - p.done)} of {p.total} left   ")
            self.current_file.setText(p.current)
        elif p.state == "drive_disconnected":
            self.activity.setText("Google Drive disconnected. Waiting for it to come back.")

    def _on_finished(self, results: list) -> None:
        msgs = [r.message for r in results if r.status in ("error", "drive_disconnected", "busy", "low_space") and r.message]
        more = [r.message for r in results if r.status in ("ok", "partial") and r.message.startswith("More files")]
        self.activity.setText(msgs[0] if msgs else (more[0] if more else "Local copy complete"))

    def _thread_done(self) -> None:
        if self.thread is not None:
            self.thread.deleteLater()
        if self.worker is not None:
            self.worker.deleteLater()
        self.thread = None
        self.worker = None
        self.progress.clear()
        self.icon.set_state(False, theme.SUCCESS)
        self.refresh()

    def stop_sync(self) -> None:
        if self.worker is not None:
            self.worker.cancel.set()

    def toggle_pause(self) -> None:
        paused = self.db.get_setting("global_paused") == "1"
        self.db.set_setting("global_paused", "0" if paused else "1")
        if not paused:
            self.stop_sync()
        else:
            self.start_sync()
        self.refresh()

    # ---------- connections ----------
    def add_folder(self) -> None:
        key = self.employee_key
        if not key:
            return
        dlg = AddFolderDialog(self.db, key, self, mounts=self.mounts)
        if dlg.exec() and dlg.result_connection:
            # A new folder is live at once and stays live until it is removed.
            self.db.set_setting("global_paused", "0")
            self.refresh()
            self.start_sync([dlg.result_connection.id], trigger="manual")
            self._ensure_background()

    def edit_connection(self) -> None:
        cid = self.selected_connection_id()
        c = self.db.connection(cid) if cid else None
        if not c or not self.employee_key:
            return
        dlg = AddFolderDialog(self.db, self.employee_key, self, editing=c, mounts=self.mounts)
        if dlg.exec():
            self.refresh()
            self.start_sync([c.id])

    def remove_connection(self) -> None:
        cid = self.selected_connection_id()
        c = self.db.connection(cid) if cid else None
        if not c:
            return
        ans = QMessageBox.question(self, "Remove connection",
                                   f"Stop syncing this folder?\n\n{c.source_path}\n→ {c.dest_path}\n\n"
                                   "Files already copied stay in the Shared Drive. Your local files are not touched.")
        if ans != QMessageBox.Yes:
            return
        self.db.remove_connection(cid)  # the running sync sees this before its next file and stops
        self.refresh()

    def toggle_pause_one(self) -> None:
        cid = self.selected_connection_id()
        c = self.db.connection(cid) if cid else None
        if c:
            self.db.set_paused(cid, not c.paused)
            self.refresh()

    def retry_failed(self) -> None:
        cid = self.selected_connection_id()
        if cid:
            for f in self.db.failures(cid):
                self.db.requeue(cid, f["rel_path"])
            self.db.clear_failures(cid)
            self.start_sync([cid])

    def resync_one(self) -> None:
        cid = self.selected_connection_id()
        if not cid:
            return
        ans = QMessageBox.question(self, "Copy again",
                                   "Check every file in this folder again and copy any file that is not "
                                   "already in the destination? Files Gloria has already filed elsewhere "
                                   "may be copied again.")
        if ans == QMessageBox.Yes:
            self.db.requeue(cid)
            self.start_sync([cid])

    def _open(self, field: str) -> None:
        cid = self.selected_connection_id()
        c = self.db.connection(cid) if cid else None
        if c and not open_path(getattr(c, field)):
            QMessageBox.information(self, "Folder not available", f"This folder is not reachable now:\n{getattr(c, field)}")

    def show_history(self) -> None:
        if self.employee_key:
            HistoryDialog(self.db, self.employee_key, self).exec()

    def export_history(self) -> None:
        if not self.employee_key:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export sync history", str(Path.home() / "Gloria Sync Manager history.csv"),
                                              "CSV (*.csv)")
        if path:
            write_history_csv(self.db.history(self.employee_key, 100000), Path(path))

    def export_diag(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export diagnostics", str(Path.home() / "SyncX diagnostics.zip"),
                                              "Zip (*.zip)")
        if path:
            export_diagnostics(self.db, Path(path))

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.db, self)
        if dlg.exec() and dlg.changed_employee:
            self.stop_sync()
            self.table.clearSelection()
            self.refresh()

    def _ensure_background(self) -> None:
        if self.db.get_setting("autostart", "1") != "1":
            return
        try:
            if not scheduler.is_installed():
                scheduler.install()
            scheduler.start_now()
        except Exception:
            pass

    def closeEvent(self, e):  # noqa: N802
        # The background process keeps syncing; make sure it is running before the window goes.
        if self.db.get_setting("autostart", "1") == "1":
            try:
                scheduler.start_now()
            except Exception:
                pass
        self.stop_sync()
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait(5000)
        super().closeEvent(e)
