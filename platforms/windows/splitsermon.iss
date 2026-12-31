; Inno Setup script for the Windows installer. platforms\windows\build.ps1 builds the app first and then runs this.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
; The AppId stays the same for every version, so a newer installer updates the installed app in place.
; Projects and recordings live in the user's own folders, never in the install folder, so they survive updates and uninstalling.
AppId={{981F8F1F-4C63-4311-8FE9-3DE59273BB40}
AppName=SplitSermon
AppVersion={#AppVersion}
AppPublisher=SplitSermon
DefaultDirName={autopf}\SplitSermon
DefaultGroupName=SplitSermon
LicenseFile=..\..\LICENSE
SetupIconFile=splitsermon.ico
UninstallDisplayIcon={app}\SplitSermon.exe
OutputDir=..\..\dist
OutputBaseFilename=SplitSermon-{#AppVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\dist\SplitSermon\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\SplitSermon"; Filename: "{app}\SplitSermon.exe"
Name: "{autodesktop}\SplitSermon"; Filename: "{app}\SplitSermon.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SplitSermon.exe"; Description: "Start SplitSermon"; Flags: nowait postinstall skipifsilent
