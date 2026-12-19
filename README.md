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
3. Click **Add Folder or Drive**. Under **What to copy**, choose **A folder** and pick your local work
   folder, or choose **A whole drive** and pick a drive such as C: or D:. Then pick the destination
   inside the Gloria Shared Drive (members: `Team Members/<your name>/Inbox`, owners:
   `007_OWNER/Inbox`). Click **Save & Sync**.
4. SyncX copies right away, then checks every 5 minutes, also after you close the window and
   after you restart the computer. It cannot copy while the computer is off.

## Whole drive (3.1.0)

A whole drive (C:, D:, a USB drive, or a Mac home folder) copies everything the person keeps on
it: Desktop, Documents, Downloads, Pictures, Videos, Music and every folder they made. The copy
goes into their own Inbox, inside a folder named after the drive and the computer, for example
`Team Members/Amit/Inbox/C drive (AMIT-LAPTOP)/Users/amit/Documents/...`.

Left out, and counted in the history:

- Windows and installed programs (`Windows`, `Program Files`, `ProgramData` and similar folders
  directly on the drive), the Mac `Library` and `Applications` folders;
- app data and settings (`AppData`, folders and files whose names start with a dot);
- program and system files by type (`.exe`, `.msi`, `.dll`, `.sys`, shortcuts, logs, disk images,
  virtual machines, Outlook's `.ost` cache);
- files that are only in OneDrive, Dropbox or iCloud and not on the computer: opening them would
  download all of them onto the laptop's disk;
- Google Drive itself and every SyncX destination, so nothing in Drive is copied back into Drive;
- salary, bank, KYC and password files, found by clear words in the file or folder name (salary,
  payslip, bank statement, KYC, Aadhaar, PAN card, passport copy, passwords, ITR, Form 16, Tally
  data) and password-manager or key files. Gloria team rule 6: these never go into the shared
  Gloria folders.

A large drive is copied in parts: at most 2 GB or 20 minutes per run, and never while less than
10 GB is free on the computer, because Google Drive for Desktop keeps a copy in its cache until the
upload finishes. Each run continues where the last one stopped. Once the whole drive is copied,
it is checked for new and changed files every 30 minutes (folders: every 5 minutes). A whole drive
is not watched for changes, and folder connections always run before it.

Settings (in the `settings` table): `whole_drive_gb_per_run`, `whole_drive_minutes_per_run`,
`whole_drive_free_gb`, `whole_drive_recheck_minutes`.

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
