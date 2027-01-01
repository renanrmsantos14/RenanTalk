; RenanTalk-Instalador.exe: dois cliques instalam ou atualizam o RenanTalk no Windows.
; Não leva o app dentro: o instalar.ps1 baixa sempre o último release, então o mesmo .exe serve para sempre.
; Leva só o popup animado (renantalk-config.exe), que aparece já no começo. Sem terminal e sem pedir administrador.
;
; Compilar: makensis -DPASTA=<pasta com renantalk-config.exe e instalar.ps1 (UTF-8 com BOM)> -DSAIDA=<arquivo.exe> instalador.nsi
; Opções: /S não mostra mensagens (o código de saída diz se deu certo); /PACOTE=<RenanTalk.zip> usa um pacote local.
Unicode true
!include FileFunc.nsh
!include LogicLib.nsh
!include x64.nsh

Name "RenanTalk"
OutFile "${SAIDA}"
Icon "../config/icons/icon.ico"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "RenanTalk"
VIAddVersionKey "FileDescription" "Instalador do RenanTalk"
VIAddVersionKey "FileVersion" "1.0.0.0"
VIAddVersionKey "LegalCopyright" "RenanTalk"

Var Quieto
Var Pacote

Function .onInit
  StrCpy $Quieto 0
  ${If} ${Silent}
    StrCpy $Quieto 1
  ${EndIf}
  SetSilent silent  ; quem mostra o andamento é o popup do RenanTalk
  ; clique duplo repetido: só um instalador por vez
  System::Call 'kernel32::CreateMutex(p 0, i 0, t "RenanTalk-Instalador") p .r1 ?e'
  Pop $0
  ${If} $0 = 183
    SetErrorLevel 3
    Quit
  ${EndIf}
FunctionEnd

Section
  ; o PowerShell de 64 bits: pelo System32, um programa de 32 bits cai no de 32
  StrCpy $1 "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
  ${If} ${RunningX64}
    StrCpy $1 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
  InitPluginsDir
  SetOutPath $PLUGINSDIR
  File "${PASTA}/renantalk-config.exe"
  File "${PASTA}/instalar.ps1"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/PACOTE=" $Pacote
  StrCpy $2 '"$1" -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\instalar.ps1" -Popup "$PLUGINSDIR\renantalk-config.exe"'
  ${If} $Pacote != ""
    StrCpy $2 '$2 -Pacote "$Pacote"'
  ${EndIf}
  nsExec::Exec '$2'
  Pop $0
  SetOutPath $TEMP  ; solta a pasta temporária, que o NSIS apaga ao sair
  ${If} $0 != 0
    ${If} $Quieto = 0
      MessageBox MB_OK|MB_ICONEXCLAMATION "Não foi possível instalar o RenanTalk agora.$\r$\n$\r$\nConfira a internet, saia do RenanTalk se ele estiver aberto e abra o instalador de novo. O motivo está em:$\r$\n$LOCALAPPDATA\RenanTalk\instalar.log"
    ${EndIf}
    SetErrorLevel 1
  ${EndIf}
SectionEnd
