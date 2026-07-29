#define AppName "本地成本台账系统"
#define OldAppName "地产成本台账管理系统"
#define InstallDirName "本地成本台账系统"
#define LegacyInstallDirName "地产成本综合台账管理系统"
#define LegacyV11AppName "地产成本综合台账管理系统V1.1"
#define LegacyV12AppName "地产成本综合台账管理系统V1.2"
#define LegacyV122AppName "地产成本综合台账管理系统V1.2.2"
#define DataDirName "地产成本台账管理系统"
#ifndef AppVersion
  #define AppVersion "1.3.5"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\本地成本台账系统"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif

[Setup]
AppId={{6B10B89B-CC18-49E3-9328-041B4945BC37}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName}
VersionInfoVersion=1.3.5.0
DefaultDirName={autopf}\{#InstallDirName}
DefaultGroupName={#InstallDirName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir={#OutputDir}
OutputBaseFilename={#AppName}_Setup_x64
SetupIconFile=..\assets\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppName}.exe
SetupLogging=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"

[Dirs]
Name: "{commonappdata}\{#DataDirName}"; Permissions: users-modify
Name: "{commonappdata}\{#DataDirName}\files"; Permissions: users-modify
Name: "{commonappdata}\{#DataDirName}\logs"; Permissions: users-modify
Name: "{commonappdata}\{#DataDirName}\backups"; Permissions: users-modify

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; IconFilename: "{app}\{#AppName}.exe"
Name: "{commondesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; IconFilename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式："; Flags: checkedonce

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "启动 {#AppName}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
Type: files; Name: "{app}\{#OldAppName}.exe"
Type: files; Name: "{commondesktop}\{#OldAppName}.lnk"
Type: files; Name: "{group}\{#OldAppName}.lnk"
; Remove program files and shortcuts from versioned releases. ProgramData is not touched.
Type: filesandordirs; Name: "{autopf}\{#LegacyV11AppName}"
Type: filesandordirs; Name: "{autopf}\{#LegacyV12AppName}"
Type: filesandordirs; Name: "{autopf}\{#LegacyV122AppName}"
Type: filesandordirs; Name: "{autopf}\{#LegacyInstallDirName}"
Type: filesandordirs; Name: "{commonprograms}\{#LegacyV11AppName}"
Type: filesandordirs; Name: "{commonprograms}\{#LegacyV12AppName}"
Type: filesandordirs; Name: "{commonprograms}\{#LegacyV122AppName}"
Type: files; Name: "{commondesktop}\{#LegacyV11AppName}.lnk"
Type: files; Name: "{commondesktop}\{#LegacyV12AppName}.lnk"
Type: files; Name: "{commondesktop}\{#LegacyV122AppName}.lnk"

[UninstallDelete]
; Deliberately keep everything below {commonappdata}\{#DataDirName}.
