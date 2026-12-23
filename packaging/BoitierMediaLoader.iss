#define MyAppName "Boitier Media Downloader"
#ifndef MyAppVersion
  #error Fournir MyAppVersion depuis app_version.py
#endif
#define MyAppExeName "BoitierMediaLoader.exe"

[Setup]
AppId={{50F634D2-F29F-43CE-9B38-2DF8C09B70A3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
SetupIconFile=..\assets\icon\boitier.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
AppPublisher=Boitier Media Downloader
DefaultDirName={localappdata}\Programs\BoitierMediaLoader
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=BoitierMediaLoader-Installation-{#MyAppVersion}-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis :"; Flags: unchecked

[Files]
Source: "..\dist\BoitierMediaLoader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LISEZMOI.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer {#MyAppName}"; Flags: nowait postinstall skipifsilent; Check: NotUpdate

[Code]
function NotUpdate: Boolean;
var I: Integer;
begin
  Result := True;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/BOITIERUPDATE') = 0 then Result := False;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { La mise à jour doit rester dans le dossier sauvegardé par l'assistant. }
  Result := (not NotUpdate) and ((PageID = wpSelectDir) or
    (PageID = wpSelectProgramGroup) or (PageID = wpSelectTasks));
end;
