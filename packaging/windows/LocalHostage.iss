; The installer: for the current user only, no administrator rights. build_installer.py runs it with
; /DVersion /DStage (the unpacked files) /DProgram (the window app) /DOutput /DSetupName and, when there is a certificate, /DSign.

[Setup]
AppId={{6C1B7B0E-6B0B-4B7E-9C53-0E8F6D1C2A41}
AppName=LocalHostage
AppVersion={#Version}
AppPublisher=Shivansh Dubey
AppPublisherURL=https://localhostage.onrender.com/
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\LocalHostage
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
AppMutex=LocalHostage.App
DisableDirPage=yes
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=LocalHostage.ico
UninstallDisplayIcon={app}\LocalHostage.exe
UninstallDisplayName=LocalHostage
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
OutputDir={#Output}
OutputBaseFilename={#SetupName}
#ifdef Sign
SignTool=release
SignedUninstaller=yes
#endif

[Messages]
ReadyLabel1=LocalHostage will be installed for you only, with everything it needs.
ReadyLabel2b=Click Install to continue.
FinishedLabel=LocalHostage is installed. You can open it from the Start menu.
UninstalledAll=%1 was removed. Your runs and saved flows are still in the LocalHostage folder of your user folder.

[InstallDelete]
; an update must not leave files of the version before
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\browsers"
Type: filesandordirs; Name: "{app}\runtime"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Excludes: "\LocalHostage.exe,\README.txt,\Save a flow.cmd"; Flags: ignoreversion recursesubdirs
Source: "{#Program}\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\LocalHostage"; Filename: "{app}\LocalHostage.exe"; Comment: "Compare your app on localhost with its deployed copy"
Name: "{userprograms}\Save a flow (LocalHostage)"; Filename: "{app}\Save a flow.cmd"; IconFilename: "{app}\LocalHostage.exe"; Comment: "Save typing and clicking for LocalHostage to repeat"

[Run]
Filename: "{app}\LocalHostage.exe"; Description: "Open LocalHostage"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; only the cache of the window. Runs and saved flows are in %USERPROFILE%\LocalHostage and are never touched.
Type: filesandordirs; Name: "{localappdata}\LocalHostage\WebView2"
Type: dirifempty; Name: "{localappdata}\LocalHostage"
