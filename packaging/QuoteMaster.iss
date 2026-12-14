; Inno Setup 6.3+ script - QuoteMaster 2.6.0 (per-user install, no administrator rights needed)
; Compile:  iscc packaging\QuoteMaster.iss      (expects dist\QuoteMaster\ from PyInstaller)
#define AppName "QuoteMaster"
#define AppVer  "2.6.0"
#define DataSub "MILAB\QuoteMaster"

[Setup]
AppId={{46128C61-163F-40BF-A8D8-5105BB106987}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=MILAB Scientific & Laboratory Equipment Trading L.L.C.
VersionInfoVersion={#AppVer}
DefaultDirName={autopf}\MILAB\QuoteMaster
DefaultGroupName=MILAB QuoteMaster
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=QuoteMaster_Setup_{#AppVer}_x64
SetupIconFile=quotemaster.ico
UninstallDisplayIcon={app}\QuoteMaster.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes
; Same AppId => installing a newer version upgrades in place. User data is NOT in {app}.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Dirs]
; The business-data folder is created but never removed by the uninstaller.
Name: "{localappdata}\{#DataSub}"; Flags: uninsneveruninstall

[Files]
Source: "..\dist\QuoteMaster\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs

[Icons]
Name: "{autoprograms}\MILAB QuoteMaster\QuoteMaster"; Filename: "{app}\QuoteMaster.exe"
Name: "{autoprograms}\MILAB QuoteMaster\QuoteMaster data folder (backups, reports)"; Filename: "{localappdata}\{#DataSub}"
Name: "{autoprograms}\MILAB QuoteMaster\Activate MILAB private data"; Filename: "{app}\QuoteMaster.exe"; Parameters: "--activate-wizard"
Name: "{autoprograms}\MILAB QuoteMaster\Uninstall QuoteMaster"; Filename: "{uninstallexe}"
Name: "{autodesktop}\QuoteMaster"; Filename: "{app}\QuoteMaster.exe"; Tasks: desktopicon

[Run]
; V2.4.0: prepare the data folder and load the MILAB customer list (never overwrites anything that is already there; backs up first on an upgrade)
Filename: "{app}\QuoteMasterCLI.exe"; Parameters: "--init-data"; Flags: runhidden waituntilterminated; StatusMsg: "Preparing your customer list..."
Filename: "{app}\QuoteMaster.exe"; Parameters: "--activate-wizard"; Description: "Activate the MILAB private data package now (needs the .qmdata file)"; Flags: nowait postinstall skipifsilent unchecked
Filename: "{app}\QuoteMaster.exe"; Description: "Start QuoteMaster now"; Flags: nowait postinstall skipifsilent

[Code]
function DataDir(): String;
begin
  Result := ExpandConstant('{localappdata}\{#DataSub}');
end;

// Upgrade safety: copy any existing database aside BEFORE new files are installed (the app also backs up before migrating).
procedure CurStepChanged(CurStep: TSetupStep);
var Db, Dest, Pack: String; Code: Integer;
begin
  if CurStep = ssInstall then
  begin
    Db := DataDir() + '\quotemaster.db';
    if FileExists(Db) then
    begin
      ForceDirectories(DataDir() + '\backups');
      Dest := DataDir() + '\backups\quotemaster-' + GetDateTimeString('yyyymmdd-hhnnss', '-', ':') + '-pre-upgrade.db';
      if not FileCopy(Db, Dest, False) then
        Log('Could not copy database before upgrade: ' + Db);
    end;
  end;
  if CurStep = ssPostInstall then
  begin
    Pack := ExpandConstant('{src}\MILAB-QuoteMaster-Data.zip');
    if FileExists(Pack) then
    begin
      WizardForm.StatusLabel.Caption := 'Loading your MILAB customers and dated stock...';
      if (not Exec(ExpandConstant('{app}\QuoteMasterCLI.exe'),
                   '--install-milab-pack ' + AddQuotes(Pack), '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
      begin
        Log('MILAB Data Pack import failed');
        RaiseException('QuoteMaster files were installed, but the MILAB data pack could not be fully loaded. Keep your existing database and contact support.');
      end;
    end;
  end;
end;

// Uninstall NEVER deletes business records silently. Interactive: default is KEEP; deleting needs two explicit confirmations.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) and DirExists(DataDir()) then
  begin
    if MsgBox('QuoteMaster has been removed.' + #13#10#13#10 +
              'Your quotation database, stock and price history, backups and reports are stored in:' + #13#10 + DataDir() + #13#10#13#10 +
              'They have been KEPT. Do you also want to permanently delete this data?' + #13#10 +
              '(Choose No unless you are certain. Deleted business records cannot be recovered.)',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      if MsgBox('Final confirmation: permanently delete ALL QuoteMaster business data in' + #13#10 + DataDir() + ' ?',
                mbError, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir(), True, True, True);
    end;
  end;
end;
