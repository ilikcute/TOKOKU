; Script generated for Inno Setup 7
; TOKOKU POS Client Workstation Installer

#define MyAppName "TOKOKU POS Client"
#define MyAppVersion "2.5.0"
#define MyAppPublisher "TOKOKU POS"
#define MyAppURL "https://github.com/ilikcute/TOKOKU"
#define MyAppExeName "TOKOKU_POS.exe"

[Setup]
AppId={{D37E848A-02F1-4F29-8C79-8F9CD5C6F9D1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName=C:\TOKOKU_POS
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=no
OutputDir=dist
OutputBaseFilename=TOKOKU_POS_Client_Setup
SetupIconFile=desktop\assets\app_icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\TOKOKU_POS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "desktop\assets\app_icon.ico"; DestDir: "{app}\desktop\assets"; Flags: ignoreversion
Source: "station_config.example.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\app_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\desktop\assets\app_icon.ico"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  ServerPage: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  ServerPage := CreateInputQueryPage(wpSelectDir,
    'Konfigurasi Kasir Client POS',
    'Pengaturan Alamat Server Utama dan Identitas Kasir',
    'Silakan tentukan alamat Server backend dan Terminal Station ID untuk kasir ini:');
  ServerPage.Add('Alamat Server URL (contoh: http://192.168.1.100:8000):', False);
  ServerPage.Add('Station ID (contoh: POS-02):', False);
  ServerPage.Values[0] := 'http://192.168.1.100:8000';
  ServerPage.Values[1] := 'POS-02';
end;

function JsonEscape(const S: String): String;
var
  Res: String;
begin
  Res := S;
  StringChangeEx(Res, '\', '\\', True);
  StringChangeEx(Res, '"', '\"', True);
  StringChangeEx(Res, #13, '', True);
  StringChangeEx(Res, #10, '', True);
  Result := Res;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigFile: String;
  ConfigContent: String;
  SafeUrl: String;
  SafeStationId: String;
begin
  if CurStep = ssPostInstall then
  begin
    SafeUrl := JsonEscape(ServerPage.Values[0]);
    SafeStationId := JsonEscape(ServerPage.Values[1]);
    ConfigFile := ExpandConstant('{app}\station_config.json');
    if not FileExists(ConfigFile) then
    begin
      ConfigContent := '{'#13#10 +
        '  "server_url": "' + SafeUrl + '",'#13#10 +
        '  "station_id": "' + SafeStationId + '",'#13#10 +
        '  "station_name": "Kasir ' + SafeStationId + '",'#13#10 +
        '  "is_client_workstation": true,'#13#10 +
        '  "auto_print_receipt": true'#13#10 +
        '}';
      SaveStringToFile(ConfigFile, ConfigContent, False);
    end;
  end;
end;
