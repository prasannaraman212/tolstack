; Inno Setup 6 script - builds dist\TolStack-Setup.exe from dist\TolStack\
; Compile with:  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\TolStack.iss
#define AppName "TolStack"
#define AppVersion "0.1.0"

[Setup]
AppId={{6C1F7A52-3B1E-4C7B-9E55-7A0D5A1B7E11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=TolStack
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\dist
OutputBaseFilename=TolStack-Setup
SetupIconFile=..\assets\tolstack.ico
UninstallDisplayIcon={app}\TolStack.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; per-user install by default (no administrator rights needed); the user may choose "all users" in the dialog
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "assoc"; Description: "Open .tsproj session files with TolStack"; GroupDescription: "File types:"

[Files]
Source: "..\dist\TolStack\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\TolStack.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\TolStack.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.tsproj"; ValueType: string; ValueData: "TolStack.Session"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\TolStack.Session"; ValueType: string; ValueData: "TolStack session"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\TolStack.Session\DefaultIcon"; ValueType: string; ValueData: "{app}\TolStack.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\TolStack.Session\shell\open\command"; ValueType: string; ValueData: """{app}\TolStack.exe"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\TolStack.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
