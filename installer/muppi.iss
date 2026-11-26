; Instalador (e desinstalador) do MUppi - Inno Setup 6
; Gerar localmente:  ISCC.exe /DAppVersion=1.0.0 installer\muppi.iss   (depois de gerar dist\MUppi.exe)
; O GitHub Actions (.github/workflows/release.yml) faz tudo isso automaticamente.

#define AppName "MUppi"
#ifndef AppVersion
  #define AppVersion "1.0.1"
#endif

[Setup]
AppId={{B7A1C3E2-5D4F-4C8A-9E21-6F0D3A7B91C4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Filippe Oliveira
AppComments=Criado por Filippe Oliveira com a ajuda do Claude (Anthropic), em modo vibe coding.
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=MUppi-Setup-{#AppVersion}
SetupIconFile=..\assets\muppi.ico
UninstallDisplayIcon={app}\MUppi.exe
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Instala só para o usuário atual, sem pedir senha de administrador.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Iniciar o MUppi junto com o Windows (só o registro e o overlay, sem abrir a janela)"; GroupDescription: "Opções:"

[Files]
Source: "..\dist\MUppi.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\MUppi"; Filename: "{app}\MUppi.exe"
Name: "{group}\Desinstalar o MUppi"; Filename: "{uninstallexe}"
Name: "{autodesktop}\MUppi"; Filename: "{app}\MUppi.exe"; Tasks: desktopicon
Name: "{userstartup}\MUppi"; Filename: "{app}\MUppi.exe"; Parameters: "--sem-janela"; Tasks: startup

[Run]
Filename: "{app}\MUppi.exe"; Description: "Abrir o MUppi agora"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Fecha o MUppi se ele estiver rodando, antes de remover os arquivos.
Filename: "{app}\MUppi.exe"; Parameters: "--encerrar"; Flags: runhidden; RunOnceId: "EncerrarMUppi"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  Codigo: Integer;
begin
  { Em atualizações: encerra a versão que estiver rodando antes de trocar os arquivos. }
  if CurStep = ssInstall then
    if FileExists(ExpandConstant('{app}\MUppi.exe')) then
      Exec(ExpandConstant('{app}\MUppi.exe'), '--encerrar', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { Seus dados (biblioteca, playlists, histórico) ficam em %APPDATA%\MUppi. Pergunta antes de apagar. }
  if CurUninstallStep = usPostUninstall then
    if MsgBox('Deseja apagar também a sua biblioteca, playlists e histórico do MUppi?' + #13#10 + #13#10 +
              'Pasta: ' + ExpandConstant('{userappdata}\MUppi') + #13#10 + #13#10 +
              'Se escolher Não, seus dados continuam salvos para uma futura reinstalação.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{userappdata}\MUppi'), True, True, True);
end;
