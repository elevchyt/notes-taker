; Inno Setup script for NotesTaker.
; Builds a per-user Windows installer (no admin/UAC) that installs the single
; NotesTaker.exe, creates Start Menu + optional Desktop shortcuts, and registers
; an uninstaller. Per-user install keeps the app in a writable folder so its
; data/ subfolder (models, transcripts, summaries) works without elevation.
;
; Compile with:  build_installer.ps1   (or ISCC.exe installer\notes-taker.iss)

#define MyAppName "NotesTaker"
#define MyAppVersion "1.3.0"
#define MyAppPublisher "Lefteris Hytiroglou"
#define MyAppURL "https://github.com/elevchyt/notes-taker"
#define MyAppExeName "NotesTaker.exe"

[Setup]
AppId={{B7E5B1A0-2C3D-4E5F-9A8B-1F2E3D4C5B6A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\NotesTaker
DefaultGroupName=NotesTaker
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=NotesTakerSetup
SetupIconFile=..\assets\notes-taker.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
LicenseFile=..\LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\NotesTaker.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; On uninstall, remove the large downloaded caches (binaries, models, logs) but
; deliberately KEEP data\sessions (the user's transcripts and summaries).
Type: filesandordirs; Name: "{app}\data\bin"
Type: filesandordirs; Name: "{app}\data\models"
Type: filesandordirs; Name: "{app}\data\logs"
Type: filesandordirs; Name: "{app}\data\run"
Type: files; Name: "{app}\config.json"
