; Upvo remote's Windows setup program: a Start menu entry and an uninstaller, for this user only.
; Built by tools/package.py with Inno Setup 6 (ISCC), from the same app folder as the zip.
;
; The app goes into its own folder inside the install folder, under the name the zip uses, so the
; app's self-update (orbit_play/updater.py), which swaps that whole folder for the new release's,
; keeps working and never touches the uninstaller beside it. Nothing needs administrator rights.
#define Version GetEnv("ORBIT_PLAY_VERSION")
#define Folder GetEnv("ORBIT_PLAY_FOLDER")
#define Output GetEnv("ORBIT_PLAY_OUTPUT")
#define Icon GetEnv("ORBIT_PLAY_ICON")

[Setup]
; The same ID in every version: a newer setup replaces an older install. updater.py uses it to
; keep the version in Windows' list of installed apps right after a self-update.
AppId={{6E46F2EB-4463-4EF5-A083-52FBE9145234}
AppName=Upvo remote
AppVersion={#Version}
AppVerName=Upvo remote {#Version}
AppPublisher=Orbit
AppPublisherURL=https://github.com/devstoks/upvo-remote
AppSupportURL=https://github.com/devstoks/upvo-remote/issues
DefaultDirName={localappdata}\Programs\Upvo remote
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir={#Output}
OutputBaseFilename=UPVORemote-{#Version}-windows-x64-setup
SetupIconFile={#Icon}
UninstallDisplayName=Upvo remote
UninstallDisplayIcon={app}\Upvo remote\UPVORemote.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; A copy that updated itself holds files no setup listed: start from an empty app folder.
Type: filesandordirs; Name: "{app}\Upvo remote"

[Files]
Source: "{#Folder}\*"; DestDir: "{app}\Upvo remote"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Upvo remote"; Filename: "{app}\Upvo remote\UPVORemote.exe"
Name: "{autodesktop}\Upvo remote"; Filename: "{app}\Upvo remote\UPVORemote.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Upvo remote\UPVORemote.exe"; Description: "{cm:LaunchProgram,Upvo remote}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The app folder as the last self-update left it, and what an interrupted update may have left.
; Pairings and settings live in %APPDATA%\Upvo remote and are kept.
Type: filesandordirs; Name: "{app}\Upvo remote"
Type: filesandordirs; Name: "{app}\.Upvo remote.update"
Type: filesandordirs; Name: "{app}\.Upvo remote.old"
