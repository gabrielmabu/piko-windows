; Instalador do Piko. Não pede senha de administrador: instala só para a pessoa.
; Uso: iscc instalador\piko.iss, depois de montar dist\Piko
#define Versao GetEnv("VERSAO")
[Setup]
AppId={{6E0A5C0B-4B0E-4B7C-9C55-3F1D2F6B7A21}
AppName=Piko
AppVersion={#Versao}
AppVerName=Piko {#Versao}
AppPublisher=Gabriel Burgo
AppPublisherURL=https://github.com/gabrielmabu/piko-windows
DefaultDirName={localappdata}\Programs\Piko
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputDir=..
OutputBaseFilename=Piko-instalador
SetupIconFile=piko.ico
UninstallDisplayIcon={app}\Piko.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "mesa"; Description: "Criar um atalho na área de trabalho"
Name: "inicio"; Description: "Abrir junto com o Windows"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Piko\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Piko"; Filename: "{app}\Piko.exe"
Name: "{autodesktop}\Piko"; Filename: "{app}\Piko.exe"; Tasks: mesa

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Piko"; ValueData: """{app}\Piko.exe"""; Tasks: inicio
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Piko"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\Piko.exe"; Description: "Abrir o Piko"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\piko-terminal.exe"; Parameters: "conector --desligar"; Flags: runhidden; RunOnceId: "claude"

[Code]
procedure Fechar;
var
  Codigo: Integer;
begin
  // O mascote não tem janela comum, então o Windows não consegue pedir que ele feche.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Piko.exe', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM piko-terminal.exe', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
end;

function PrepareToInstall(var Reiniciar: Boolean): String;
begin
  Fechar;
  Result := '';
end;

procedure CurUninstallStepChanged(Passo: TUninstallStep);
begin
  if Passo = usPostUninstall then
  begin
    if (not UninstallSilent) and (MsgBox('Apagar também os ajustes, as anotações e a voz baixada?', mbConfirmation, MB_YESNO) = IDYES) then
    begin
      DelTree(ExpandConstant('{userappdata}\piko'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\piko'), True, True, True);
    end;
  end;
end;

function InitializeUninstall: Boolean;
begin
  Fechar;
  Result := True;
end;
