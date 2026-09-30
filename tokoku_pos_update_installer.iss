; Script generated for Inno Setup 7
; TOKOKU POS Application Updater (Update Version 2.5.0)

#define MyAppName "TOKOKU POS Update"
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
DirExistsWarning=no
DisableDirPage=no
DefaultGroupName=TOKOKU POS
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=TOKOKU_POS_Update_Setup
SetupIconFile=desktop\assets\app_icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
; Memperbarui binary inti aplikasi dan folder _internal tanpa menghapus database atau config lokal
Source: "dist\TOKOKU_POS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "desktop\assets\app_icon.ico"; DestDir: "{app}\desktop\assets"; Flags: ignoreversion

[Icons]
Name: "{group}\TOKOKU POS"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\app_icon.ico"
Name: "{autodesktop}\TOKOKU POS"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\assets\app_icon.ico"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
