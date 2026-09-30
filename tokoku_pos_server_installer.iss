; Script generated for Inno Setup 7
; TOKOKU POS Server & Kasir Utama Installer

#define MyAppName "TOKOKU POS Server & Kasir Utama"
#define MyAppVersion "2.5.0"
#define MyAppPublisher "TOKOKU POS"
#define MyAppURL "https://github.com/ilikcute/TOKOKU"
#define MyAppExeName "TOKOKU_POS.exe"

[Setup]
AppId={{E48F959B-13E2-4D39-9A8B-9B0DE5D7F1E2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName=C:\TOKOKU_SERVER
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=no
OutputDir=dist
OutputBaseFilename=TOKOKU_POS_Server_Setup
SetupIconFile=desktop\assets\app_icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\TOKOKU_POS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "desktop\assets\app_icon.ico"; DestDir: "{app}\desktop\assets"; Flags: ignoreversion
Source: "START_SERVER.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "tools\INISIALISASI_DATABASE_MYSQL.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "tools\ALLOW_FIREWALL_PORT_8000.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "skema_database_mysql_pos_inventory.sql"; DestDir: "{app}"; Flags: ignoreversion
Source: "station_config.example.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Setup_Server.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\TOKOKU POS - Kasir Utama"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\app_icon.ico"
Name: "{group}\TOKOKU POS - Start Server"; Filename: "{app}\START_SERVER.bat"
Name: "{group}\TOKOKU POS - Setup Database MySQL"; Filename: "{app}\Setup_Server.exe"; IconFilename: "{app}\desktop\assets\app_icon.ico"
Name: "{autodesktop}\TOKOKU POS - Kasir Utama"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\desktop\assets\app_icon.ico"
Name: "{autodesktop}\TOKOKU POS - Start Server"; Filename: "{app}\START_SERVER.bat"; Tasks: desktopicon
Name: "{autodesktop}\TOKOKU POS - Setup Database MySQL"; Filename: "{app}\Setup_Server.exe"; Tasks: desktopicon; IconFilename: "{app}\desktop\assets\app_icon.ico"

[Run]
Filename: "{app}\Setup_Server.exe"; Description: "Jalankan Setup Wizard Konfigurasi Database MySQL & Server"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigFile: String;
  ConfigContent: String;
begin
  if CurStep = ssPostInstall then
  begin
    ConfigFile := ExpandConstant('{app}\station_config.json');
    if not FileExists(ConfigFile) then
    begin
      ConfigContent := '{'#13#10 +
        '  "server_url": "http://localhost:8000",'#13#10 +
        '  "station_id": "POS-01",'#13#10 +
        '  "station_name": "Kasir Utama (POS-01)",'#13#10 +
        '  "auto_print_receipt": true'#13#10 +
        '}';
      SaveStringToFile(ConfigFile, ConfigContent, False);
    end;
  end;
end;
