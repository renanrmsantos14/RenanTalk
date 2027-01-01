# Teste do RenanTalk-Instalador.exe num Windows descartável do CI: instala do zero, depois atualiza com o app aberto.
# Apaga o lançador do Python e mexe em %LOCALAPPDATA%\RenanTalk: fora do CI, não roda.
param([string]$Pasta)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Só no GitHub Actions: este teste apaga o Python e o RenanTalk da máquina.' }
$exe = (Resolve-Path (Join-Path $Pasta 'RenanTalk-Instalador.exe')).Path
$zip = (Resolve-Path (Join-Path $Pasta 'RenanTalk.zip')).Path
$app = Join-Path $env:LOCALAPPDATA 'RenanTalk\app'
$dados = Join-Path $env:APPDATA 'RenanTalk'
$registro = Join-Path $env:LOCALAPPDATA 'RenanTalk\instalar.log'
$programas = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'

function Confirm-Que($condicao, [string]$texto) {
    if (-not $condicao) { throw "FALHOU: $texto" }
    Write-Host "ok  $texto"
}
function Install-Agora {
    $p = Start-Process $exe -ArgumentList "/S /PACOTE=$zip" -PassThru
    if (-not $p.WaitForExit(420000)) { throw 'FALHOU: o instalador passou de 7 min' }
    Confirm-Que ($p.ExitCode -eq 0) "instalador terminou com $($p.ExitCode)"
}
# O RenanTalk que gravou o PID e continua vivo 5 s depois; não olha o sinal, que o popup apaga ao ver
function Get-Aberto([int]$antes = 0) {
    for ($i = 0; $i -lt 60; $i++) {
        $numero = [int](Get-Content (Join-Path $dados 'ditado.pid') -ErrorAction SilentlyContinue)
        $p = if ($numero -and $numero -ne $antes) { Get-Process -Id $numero -ErrorAction SilentlyContinue }
        if ($p) {
            Start-Sleep 5
            if (-not $p.HasExited) { return $p }
        }
        Start-Sleep 1
    }
}

try {
    Remove-Item "$env:WINDIR\py.exe", "$env:WINDIR\pyw.exe" -ErrorAction SilentlyContinue
    Confirm-Que (-not (Get-Command py -ErrorAction SilentlyContinue)) 'máquina sem o lançador do Python'

    Write-Host '== instalação do zero'
    Install-Agora
    foreach ($nome in 'ditado.pyw', 'VERSION', 'requirements.txt', 'renantalk-config.exe', 'renantalk-barra.exe', 'ui\index.html') {
        Confirm-Que (Test-Path (Join-Path $app $nome)) "instalou $nome"
    }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($atalho in 'RenanTalk.lnk', 'Startup\RenanTalk.lnk') {
        Confirm-Que (Test-Path ($shell.CreateShortcut((Join-Path $programas $atalho)).TargetPath)) "atalho $atalho abre um programa que existe"
    }
    $primeiro = Get-Aberto
    Confirm-Que $primeiro 'RenanTalk aberto e pronto'

    Write-Host '== atualização com o app aberto'
    Set-Content (Join-Path $app 'VERSION') '0.0.1'
    Set-Content (Join-Path $dados 'vocabulario.txt') 'Dataverse'
    Remove-Item (Join-Path $programas 'Startup\RenanTalk.lnk')  # a pessoa desligou "iniciar com o Windows"
    Install-Agora
    Confirm-Que ((Get-Content (Join-Path $app 'VERSION')) -ne '0.0.1') 'versão trocada'
    Confirm-Que ((Get-Content (Join-Path $dados 'vocabulario.txt')) -eq 'Dataverse') 'vocabulário preservado'
    Confirm-Que (-not (Test-Path (Join-Path $programas 'Startup\RenanTalk.lnk'))) 'início com o Windows continua desligado'
    Confirm-Que $primeiro.HasExited 'RenanTalk antigo fechado'
    Confirm-Que (Select-String -Path $registro -Pattern 'fechou a pedido' -Quiet) 'fechou a pedido, sem ser encerrado'
    $segundo = Get-Aberto $primeiro.Id
    Confirm-Que $segundo 'RenanTalk novo aberto'

    Write-Host '== pacote quebrado não derruba o que está instalado'
    Set-Content "$env:TEMP\quebrado.zip" 'x'
    $p = Start-Process $exe -ArgumentList "/S /PACOTE=$env:TEMP\quebrado.zip" -PassThru -Wait
    Confirm-Que ($p.ExitCode -eq 1) 'instalador avisa a falha'
    Confirm-Que (-not $segundo.HasExited) 'RenanTalk segue aberto'
} finally {
    Write-Host '== instalar.log'
    if (Test-Path $registro) { Get-Content $registro -Encoding UTF8 }
    if (Test-Path (Join-Path $dados 'ditado.log')) { Write-Host '== ditado.log'; Get-Content (Join-Path $dados 'ditado.log') -Encoding UTF8 -Tail 30 }
}
