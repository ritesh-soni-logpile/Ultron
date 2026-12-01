#define AppName "ULTRON"
#define AppVersion GetEnv("ULTRON_VERSION")
#define BuildDir GetEnv("ULTRON_BUILD_DIR")
#define ProjectDir GetEnv("ULTRON_PROJECT_DIR")

[Setup]
AppId={{2B247D58-8D3B-4AA5-9E12-5D823F24AB61}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=ULTRON contributors
DefaultDirName={localappdata}\Programs\ULTRON
DefaultGroupName=ULTRON
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#ProjectDir}\release-output
OutputBaseFilename=ULTRON-Setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
LicenseFile={#ProjectDir}\LICENSE
UninstallDisplayIcon={app}\ULTRON.exe
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#ProjectDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectDir}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ULTRON"; Filename: "{app}\ULTRON.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\ULTRON"; Filename: "{app}\ULTRON.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\ULTRON.exe"; Description: "Launch ULTRON"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent
