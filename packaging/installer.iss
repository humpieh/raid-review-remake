; Inno Setup script for RaidReview-Setup-<version>.exe. Built by scripts\build-installer.ps1, which passes
; /DAppVersion=<version from pyproject.toml>. Installs for the current user only (no admin prompt).
; The data (%LOCALAPPDATA%\RaidReview) is never touched: updates and uninstalls keep it.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6C1E9A52-3F0B-4B8E-9D2A-7A4F2E5B81C3}
AppName=Raid Review
AppVersion={#AppVersion}
AppVerName=Raid Review {#AppVersion}
DefaultDirName={localappdata}\Programs\Raid Review
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=RaidReview-Setup-{#AppVersion}
SetupIconFile=..\app\static\app.ico
UninstallDisplayIcon={app}\Raid Review.exe
UninstallDisplayName=Raid Review
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[InstallDelete]
; An update replaces the old program files completely (leftovers from an older version can break imports).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\RaidReview\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Raid Review"; Filename: "{app}\Raid Review.exe"
Name: "{autodesktop}\Raid Review"; Filename: "{app}\Raid Review.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Raid Review.exe"; Description: "Start Raid Review"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2: Boolean;
var
  Version: String;
begin
  Result := (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version)
             or RegQueryStringValue(HKLM, WebView2Key, 'pv', Version)
             or RegQueryStringValue(HKCU, WebView2Key, 'pv', Version))
            and (Version <> '') and (Version <> '0.0.0.0');
end;

function InitializeSetup: Boolean;
var
  ErrorCode: Integer;
begin
  Result := True;
  if not HasWebView2 then
  begin
    if MsgBox('Raid Review needs the Microsoft Edge WebView2 Runtime, which is missing on this computer.' + #13#10#13#10 +
              'Open Microsoft''s download page now? (Install the "Evergreen Bootstrapper", then run this setup again.)',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://developer.microsoft.com/microsoft-edge/webview2/', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
    Result := False;
  end;
end;
