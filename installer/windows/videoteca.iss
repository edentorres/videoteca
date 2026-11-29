; videoteca installer for Windows (Inno Setup 6). Built by .github/workflows/installers.yml:
;   ISCC /DAppVersion=1.2.3 installer\windows\videoteca.iss
; It expects the repo files staged in installer\windows\payload\ (the workflow does that).
; This .exe only copies files and asks three questions; install.ps1 does the work, with its
; own progress window, after the wizard closes.

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif

[Setup]
AppId={{6E0C7B1A-9B7E-4C55-9A3E-6D0F9E3B2C41}
AppName=videoteca
AppVersion={#AppVersion}
AppPublisher=videoteca
AppPublisherURL=https://edentorres.github.io/videoteca/
AppSupportURL=https://edentorres.github.io/videoteca/help.html
DefaultDirName={localappdata}\Programs\videoteca
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UsedUserAreasWarning=no
MinVersion=10.0.19045
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=videoteca-setup-windows
SetupIconFile=videoteca.ico
UninstallDisplayIcon={app}\installer\windows\videoteca.ico
UninstallDisplayName=videoteca
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "docker-en.txt"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"; InfoBeforeFile: "docker-es.txt"

[CustomMessages]
en.DataTitle=Your library folder
en.DataSub=Where should videoteca keep your movies, shows and audiobooks?
en.DataText=videoteca creates folders for movies, shows, ebooks and audiobooks inside this one. Pick a disk with plenty of free space; an external disk works if it's always connected.
en.TaskAutostart=Start videoteca when I sign in to Windows
en.TaskLan=Let my TV and phone use videoteca (home network only; also marks your current Wi-Fi as a private home network)
en.TaskAwake=Don't let this computer sleep while it's plugged in (so the TV can always reach it)
en.Group=Options:
es.DataTitle=La carpeta de tu biblioteca
es.DataSub=¿Dónde querés que videoteca guarde tus películas, series y audiolibros?
es.DataText=videoteca crea adentro de esta carpeta las carpetas para películas, series, ebooks y audiolibros. Elegí un disco con bastante espacio libre; un disco externo sirve si está siempre conectado.
es.TaskAutostart=Arrancar videoteca cuando entro a Windows
es.TaskLan=Que la tele y el celular puedan usar videoteca (solo en la red de casa; también marca tu Wi-Fi actual como red privada de casa)
es.TaskAwake=Que esta computadora no se duerma mientras está enchufada (así la tele siempre la encuentra)
es.Group=Opciones:

[Tasks]
Name: "autostart"; Description: "{cm:TaskAutostart}"; GroupDescription: "{cm:Group}"
Name: "lan"; Description: "{cm:TaskLan}"; GroupDescription: "{cm:Group}"
Name: "awake"; Description: "{cm:TaskAwake}"; GroupDescription: "{cm:Group}"; Flags: unchecked

[Files]
Source: "payload\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Run]
; nowait: the wizard closes and install.ps1's own window takes over (it can take a while,
; restart the PC, and continue after sign-in).
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\installer\windows\install.ps1"" -DataRoot ""{code:GetDataDir}"" -Tasks ""{code:GetTasks}"""; \
  Flags: nowait

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\installer\windows\uninstall.ps1"""; \
  Flags: runhidden waituntilterminated; RunOnceId: "videoteca-uninstall"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\logs"

[Code]
var
  DataPage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  DataPage := CreateInputDirPage(wpInfoBefore, CustomMessage('DataTitle'), CustomMessage('DataSub'),
    CustomMessage('DataText'), False, '');
  DataPage.Add('');
  DataPage.Values[0] := GetPreviousData('DataDir', ExpandConstant('{%USERPROFILE}\Videoteca'));
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'DataDir', DataPage.Values[0]);
end;

function GetDataDir(Param: String): String;
begin
  Result := RemoveBackslashUnlessRoot(DataPage.Values[0]);
end;

function GetTasks(Param: String): String;
begin
  Result := '';
  if WizardIsTaskSelected('autostart') then Result := Result + 'autostart,';
  if WizardIsTaskSelected('lan') then Result := Result + 'lan,';
  if WizardIsTaskSelected('awake') then Result := Result + 'awake,';
end;
