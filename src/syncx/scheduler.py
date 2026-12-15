"""Register the background sync to start at login, once per user.

Windows: a per-user Task Scheduler task "Gloria SyncX" (logon trigger, restart on failure).
macOS: ~/Library/LaunchAgents/in.gloriaworld.syncx.plist (RunAtLoad, KeepAlive).
Registering again replaces the old entry, so there is never a duplicate.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from . import APP_ID

TASK_NAME = "Gloria Sync Manager"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist"


def launch_command() -> list[str]:
    """How to start the background sync with the same program that is running now."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--background"]
    return [sys.executable, "-m", "syncx", "--background"]


def windows_task_xml(cmd: list[str]) -> str:
    exe, args = cmd[0], " ".join(f'"{a}"' if " " in a else a for a in cmd[1:])
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Gloria Sync Manager background copy to Google Shared Drive</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{escape(user)}</UserId><Delay>PT30S</Delay></LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{escape(user)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT5M</Interval><Count>999</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(exe)}</Command><Arguments>{escape(args)}</Arguments></Exec></Actions>
</Task>
"""


def launch_agent_plist(cmd: list[str]) -> bytes:
    from . import paths

    logs = paths.log_dir()
    return plistlib.dumps({
        "Label": APP_ID,
        "ProgramArguments": cmd,
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Background",
        "LimitLoadToSessionType": "Aqua",
        "StandardOutPath": str(logs / "launchagent.out.log"),
        "StandardErrorPath": str(logs / "launchagent.err.log"),
    })


def _run(args: list[str]) -> subprocess.CompletedProcess:
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run(args, capture_output=True, text=True, **kw)


def install() -> tuple[bool, str]:
    cmd = launch_command()
    if sys.platform == "win32":
        from . import paths

        xml_path = paths.data_dir() / "syncx-task.xml"
        xml_path.write_text(windows_task_xml(cmd), encoding="utf-16")
        r = _run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(xml_path), "/F"])
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    if sys.platform == "darwin":
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        uid = str(os.getuid())
        _run(["launchctl", "bootout", f"gui/{uid}/{APP_ID}"])
        PLIST.write_bytes(launch_agent_plist(cmd))
        r = _run(["launchctl", "bootstrap", f"gui/{uid}", str(PLIST)])
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    return False, "Background start at login is supported on Windows and macOS only."


def uninstall() -> tuple[bool, str]:
    if sys.platform == "win32":
        _run(["schtasks", "/End", "/TN", TASK_NAME])
        r = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    if sys.platform == "darwin":
        r = _run(["launchctl", "bootout", f"gui/{os.getuid()}/{APP_ID}"])
        try:
            PLIST.unlink()
        except FileNotFoundError:
            pass
        return True, (r.stdout + r.stderr).strip()
    return True, ""


def is_installed() -> bool:
    if sys.platform == "win32":
        return _run(["schtasks", "/Query", "/TN", TASK_NAME]).returncode == 0
    if sys.platform == "darwin":
        return PLIST.exists()
    return False


def start_now() -> None:
    """Start the background process now (it exits by itself if one is already running)."""
    if sys.platform == "win32" and is_installed():
        _run(["schtasks", "/Run", "/TN", TASK_NAME])
        return
    if sys.platform == "darwin" and PLIST.exists():
        _run(["launchctl", "kickstart", f"gui/{os.getuid()}/{APP_ID}"])
        return
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000 | 0x00000008  # no window, detached
    else:
        kw["start_new_session"] = True
    subprocess.Popen(launch_command(), **kw)
