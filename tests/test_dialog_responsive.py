"""Regression (3.1.0, 19 December 2026): choosing "A whole drive" froze the Add Folder window on
Windows (the window grew, a black box appeared, then "Not Responding"). The window must stay
responsive at the usual Windows display scales, with the real drives of the computer (C: on Windows)."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SCRIPT = textwrap.dedent(r'''
    import faulthandler, os, sys, tempfile, time
    from pathlib import Path
    faulthandler.dump_traceback_later(45, exit=True)
    def mark(s):
        print(s, flush=True)
    tmp = Path(tempfile.mkdtemp())
    os.environ["SYNCX_HOME"] = str(tmp / "home")
    gd = tmp / "GoogleDrive"
    (gd / "Shared drives" / "gloria drive ai" / "Team Members" / "Sagnik" / "Inbox").mkdir(parents=True)
    (gd / "My Drive").mkdir()
    os.environ["SYNCX_DRIVE_ROOTS"] = str(gd)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    from syncx.ui.app import make_app
    app = make_app()
    from syncx.db import Database
    from syncx.ui.main_window import MainWindow
    from syncx.ui.add_folder import AddFolderDialog
    db = Database()
    db.select_employee("sagnik")
    win = MainWindow(db)
    win.show()
    dlg = AddFolderDialog(db, "sagnik", win, mounts=win.mounts)
    dlg.show()
    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
    pump(1)
    mark("SHOWN %dx%d" % (dlg.width(), dlg.height()))
    for i in range(3):
        dlg.kind.setCurrentIndex(1)
        mark("SWITCHED %d" % i)
        pump(1.5)
        mark("WHOLE %d %dx%d %s | %s" % (i, dlg.width(), dlg.height(), dlg.source.text(), dlg.status.text()))
        assert dlg.whole_drive and dlg.source.text()
        dlg.kind.setCurrentIndex(0)
        pump(1.5)
        mark("FOLDER %d %dx%d" % (i, dlg.width(), dlg.height()))
    dlg.kind.setCurrentIndex(1)
    pump(0.5)
    t = time.time()
    dlg.show_preview()
    mark("PREVIEW %.1fs %s" % (time.time() - t, dlg.preview.text().splitlines()[0] if dlg.preview.text() else ""))
    pump(1)
    mark("RESPONSIVE")
''')


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5"])
def test_choosing_whole_drive_keeps_window_responsive(scale):
    env = dict(os.environ, QT_SCALE_FACTOR=scale, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    env.pop("SYNCX_LOCAL_DRIVES", None)  # the computer's real drives: C: on Windows
    p = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, timeout=180)
    print(p.stdout)
    assert "RESPONSIVE" in p.stdout, f"exit {p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-6000:]}"
