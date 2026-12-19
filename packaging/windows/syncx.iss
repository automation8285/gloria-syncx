; Inno Setup script: a real Windows installer (SyncX-Setup-x.y.z.exe), per user, no admin needed.
#define AppVersion GetEnv("SYNCX_VERSION")
#if AppVersion == ""
  #define AppVersion "3.1.1"
#endif

[Setup]
AppId={{6B0C6F7E-6B2B-4C8E-9C9C-6A9B0F1C5A11}
AppName=Gloria Sync Manager
AppVersion={#AppVersion}
AppPublisher=Gloria World Vision Pvt. Ltd.
DefaultDirName={localappdata}\Programs\Gloria Sync Manager
DefaultGroupName=Gloria Sync Manager
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=GloriaSyncManager-Setup-{#AppVersion}
SetupIconFile=..\..\assets\syncx.ico
UninstallDisplayIcon={app}\SyncX.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "..\..\dist\SyncX\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Gloria Sync Manager"; Filename: "{app}\SyncX.exe"
Name: "{userdesktop}\Gloria Sync Manager"; Filename: "{app}\SyncX.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce

[Run]
; Register background sync at login, then open SyncX when the installer finishes.
Filename: "{app}\SyncX.exe"; Parameters: "--install-schedule"; Flags: runhidden waituntilterminated
Filename: "{app}\SyncX.exe"; Description: "Open Gloria Sync Manager now"; Flags: postinstall nowait

[UninstallRun]
Filename: "{app}\SyncX.exe"; Parameters: "--uninstall-schedule"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveSchedule"
