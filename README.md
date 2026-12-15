# Gloria Sync Manager

SyncX copies work files from an employee's computer into Gloria's Google Shared Drive.
Google Drive for Desktop uploads them, and Gloria's n8n filing system sorts them after that.

- One-way only: computer to Shared Drive.
- Nothing is ever deleted, on either side. Nothing is overwritten.
- Files are copied as they are. No AI, no sorting, no renaming, except a conflict copy when a
  different file with the same name is already there.
- It works without Gloria's Cloudflare, n8n or any AI service. It only needs Google Drive for Desktop.

## Download

| Computer | Installer |
|---|---|
| Windows 10 or 11 | [GloriaSyncManager-Setup.exe](https://github.com/automation8285/gloria-syncx/releases/latest/download/GloriaSyncManager-Setup.exe) |
| Mac with Apple chip (M1 or newer) | [GloriaSyncManager-mac-AppleSilicon.dmg](https://github.com/automation8285/gloria-syncx/releases/latest/download/GloriaSyncManager-mac-AppleSilicon.dmg) |
| Mac with Intel chip | [GloriaSyncManager-mac-Intel.dmg](https://github.com/automation8285/gloria-syncx/releases/latest/download/GloriaSyncManager-mac-Intel.dmg) |

These links always point to the newest release. The repository is private, so the links work only
for people signed in to GitHub with access. For the team, the same files are also placed in the
Gloria Shared Drive.

The installers are not code-signed yet:

- **Windows:** if "Windows protected your PC" appears, click **More info**, then **Run anyway**.
- **Mac:** open the DMG and drag Gloria Sync Manager to Applications. The first time, right-click Gloria Sync Manager, choose
  **Open**, then **Open** again.

## Using SyncX

1. Install Google Drive for Desktop and sign in with your gloriaworld.in account.
2. Open Gloria Sync Manager and choose your name. This only sets up SyncX on this computer; what you can open
   is decided by your Google Drive access.
3. Click **Add Folder**. Pick your local work folder and the destination inside the Gloria Shared
   Drive (members: `Team Members/<your name>`, owners: `007_OWNER/Inbox`). Click **Save & Sync**.
4. SyncX copies right away, then checks every 5 minutes, also after you close the window and
   after you restart the computer. It cannot copy while the computer is off.

The status shows what SyncX did locally: "copied" means the file is now in the Google Drive folder
on this computer. Google Drive then uploads it; SyncX does not claim the upload has finished.

## How duplicates are avoided

Every copied file gets a receipt (path, size, change time, SHA-256) in a local database. An
unchanged file is never copied twice, even after Gloria's filing has moved or filed the copy.
Changed files are copied again; if a different file with the same name is already in the
destination, the new one is saved as `name (SyncX date time).ext` and nothing is overwritten.
A renamed local file with the same content is not sent again. Two connections cannot copy the same
files into the same destination. **More > Copy this folder again** forces a fresh copy when needed.

Deleting duplicates in the Shared Drive stays the job of Gloria's server-side duplicate workflow.

## Team list

The ten names live in `src/syncx/employees.py`. Change them there and release a new version.

## For developers

```
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest      # all tests, including the 11 regression tests
python -m syncx                                  # run from source (set PYTHONPATH=src)
```

GitHub Actions (`.github/workflows/build.yml`) runs the tests on Linux, Windows and macOS, builds the
app with PyInstaller, makes the Windows installer with Inno Setup and the Mac DMGs, installs the
Windows build silently to check it, and publishes a release when a `v*` tag is pushed.

Data and logs: Windows `%LOCALAPPDATA%\GloriaWorld\SyncX`, Mac `~/Library/Application Support/GloriaWorld/SyncX`.
Background sync: Windows Task Scheduler task "Gloria Sync Manager"; Mac LaunchAgent `in.gloriaworld.syncx`.
