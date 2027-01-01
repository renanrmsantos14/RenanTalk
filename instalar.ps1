# Instala ou atualiza o RenanTalk com o último release do GitHub. É o que o RenanTalk-Instalador.exe roda por dentro.
# Uso sem o .exe (PowerShell):  irm https://raw.githubusercontent.com/renanrmsantos14/RenanTalk/main/instalar.ps1 | iex
# -Popup: renantalk-config.exe que mostra o andamento. -Pacote: RenanTalk.zip local (teste do CI), em vez de baixar.
param([string]$Popup = '', [string]$Pacote = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

# Sem a API do GitHub, que limita a 60 consultas por hora por rede: este endereço leva ao último release e não tem cota
$url = 'https://github.com/renanrmsantos14/RenanTalk/releases/latest/download/RenanTalk.zip'
$versaoPython = '3.13.12'
$raiz = Join-Path $env:LOCALAPPDATA 'RenanTalk'
$app = Join-Path $raiz 'app'
$dados = Join-Path $env:APPDATA 'RenanTalk'
$sinal = Join-Path $dados 'atualizado.sinal'
$programas = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
$registro = Join-Path $raiz 'instalar.log'
$tmp = Join-Path $raiz "instalar-$PID"  # no mesmo disco do app: a troca só renomeia arquivos
$script:janela = $null

function Write-Registro([string]$texto) {
    try { Add-Content $registro ((Get-Date -Format 'dd/MM/yyyy HH:mm:ss ') + $texto) -Encoding UTF8 } catch { }
}

# Roda uma cópia ".old": o .exe do app fica livre para ser trocado, e o app apaga os .old ao iniciar
function Open-Popup([string]$exe, [string]$versao) {
    if ($script:janela -or -not $exe -or -not (Test-Path $exe)) { return }
    try {
        $copia = Join-Path $app "popup-$PID.exe.old"
        Copy-Item $exe $copia -Force
        $info = New-Object System.Diagnostics.ProcessStartInfo $copia
        $info.Arguments = "--atualizando `"$versao`" `"$sinal`" --instalar"
        $info.WorkingDirectory = $app  # na pasta temporária do .exe, o popup impediria que ela fosse apagada
        $info.UseShellExecute = $false
        $info.RedirectStandardInput = $true
        $script:janela = [System.Diagnostics.Process]::Start($info)
    } catch { Write-Registro "popup não abriu: $_" }
}

function Set-Fase([string]$fase, $fracao = $null) {
    if (-not $script:janela) { return }
    $f = if ($null -eq $fracao) { 'null' } else { ([double]$fracao).ToString('0.###', [Globalization.CultureInfo]::InvariantCulture) }
    try {
        $script:janela.StandardInput.WriteLine("{`"fase`": `"$fase`", `"fracao`": $f}")
        $script:janela.StandardInput.Flush()
    } catch { }
}

function Save-Arquivo([string]$origem, [string]$destino, [bool]$andamento) {
    $pedido = [Net.HttpWebRequest]::Create($origem)
    $pedido.UserAgent = 'renantalk-instalar'
    $pedido.Timeout = 30000
    $resposta = $pedido.GetResponse()
    try {
        $entrada = $resposta.GetResponseStream()
        $saida = [IO.File]::Create($destino)
        try {
            $bloco = New-Object byte[] 262144
            $lido = 0
            while (($n = $entrada.Read($bloco, 0, $bloco.Length)) -gt 0) {
                $saida.Write($bloco, 0, $n)
                $lido += $n
                if ($andamento -and $resposta.ContentLength -gt 0) { Set-Fase 'baixando' ($lido / $resposta.ContentLength) }
            }
        } finally { $saida.Close() }
        if ($resposta.ContentLength -gt 0 -and $lido -ne $resposta.ContentLength) { throw 'O download foi interrompido.' }
    } finally { $resposta.Close() }
}

# Saída do programa vai para o registro. No PowerShell 5.1, texto na saída de erro com 'Stop' viraria exceção
function Invoke-Programa([string]$exe, [string[]]$argumentos) {
    $ErrorActionPreference = 'Continue'
    & $exe @argumentos 2>&1 | ForEach-Object { Write-Registro "  $_" }
}

# Python 3.10+ de 64 bits com pythonw (roda sem janela); '' se não houver
function Find-Python {
    $ErrorActionPreference = 'Continue'
    $candidatos = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        # em base64 porque o acento da pasta do usuário se perde entre o Python e o PowerShell
        $base64 = & py -3 -c 'import sys, base64; print(base64.b64encode(sys.executable.encode()).decode())' 2>$null
        if ($base64) { $candidatos += [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($base64)) }
    }
    $candidatos += Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
    foreach ($p in $candidatos) {
        if (-not $p -or -not (Test-Path $p) -or -not (Test-Path (Join-Path (Split-Path $p) 'pythonw.exe'))) { continue }
        & $p -c 'import sys; sys.exit(sys.version_info < (3, 10) or sys.maxsize < 2**32)' 2>$null
        if ($LASTEXITCODE -eq 0) { return $p }
    }
    return ''
}

function Install-Python {
    $instalador = Join-Path $tmp 'python.exe'
    Write-Registro "Python não encontrado: instalando o $versaoPython"
    Save-Arquivo "https://www.python.org/ftp/python/$versaoPython/python-$versaoPython-amd64.exe" $instalador $false
    $assinatura = Get-AuthenticodeSignature $instalador
    if ($assinatura.Status -ne 'Valid' -or $assinatura.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
        throw 'O instalador do Python veio sem a assinatura oficial.'
    }
    # só para este usuário: não pede senha de administrador
    $p = Start-Process $instalador -ArgumentList '/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 Include_test=0 Shortcuts=0' -Wait -PassThru
    Write-Registro "instalador do Python terminou com $($p.ExitCode)"
    $python = Find-Python
    if (-not $python) { throw "O Python não pôde ser instalado (código $($p.ExitCode))." }
    return $python
}

# O RenanTalk aberto, pelo PID que ele mesmo grava ao iniciar; $null se não está aberto. Processo que não é Python ou que
# nasceu depois do arquivo só reaproveitou o número (mesma conferência de app/atualizar_cli.py).
function Get-Ditado {
    $arquivo = Join-Path $dados 'ditado.pid'
    if (-not (Test-Path $arquivo)) { return $null }
    $numero = 0
    if (-not [int]::TryParse([IO.File]::ReadAllText($arquivo).Trim(), [ref]$numero) -or $numero -le 0) { return $null }
    $p = Get-Process -Id $numero -ErrorAction SilentlyContinue
    if (-not $p -or $p.ProcessName -notin 'pythonw', 'python') { return $null }
    if ($p.StartTime -gt (Get-Item $arquivo).LastWriteTime.AddSeconds(1)) { return $null }
    return $p
}

# Mesmo pedido de app/atualizar_cli.py: o RenanTalk termina o ditado em andamento antes de sair. Só é encerrado à força se
# em 5 s não atender ao pedido (versão antiga ou travada) ou se não sair em 15 min.
function Close-Ditado($ditado) {
    if ($ditado) {
        $pedido = Join-Path $dados 'reiniciar.pedido'
        [IO.File]::WriteAllText($pedido, [string]$ditado.Id)
        $limite = (Get-Date).AddSeconds(5)
        while ((Test-Path $pedido) -and -not $ditado.HasExited -and (Get-Date) -lt $limite) { Start-Sleep -Milliseconds 200 }
        if (Test-Path $pedido) {
            Remove-Item $pedido -ErrorAction SilentlyContinue
        } else {
            [void]$ditado.WaitForExit(900000)
        }
        if ($ditado.HasExited) {
            Write-Registro 'o RenanTalk fechou a pedido'
        } else {
            Write-Registro 'o RenanTalk não atendeu ao pedido de fechar: encerrado'
            $ditado.Kill()
            [void]$ditado.WaitForExit(5000)
        }
    }
    # versão sem o arquivo de PID (até a 0.0.32): a trava dela impediria a nova de abrir
    $trava = $null
    if ([Threading.Mutex]::TryOpenExisting('RenanTalk', [ref]$trava)) {
        $trava.Dispose()
        throw 'Há um RenanTalk antigo aberto. Clique em Sair no ícone perto do relógio e abra o instalador de novo.'
    }
    # janela de configurações da versão antiga: só pede para fechar; com algo por salvar, ela fica
    Get-Process renantalk-config -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq (Join-Path $app 'renantalk-config.exe') } | ForEach-Object { [void]$_.CloseMainWindow() }
}

# Tudo menos o VERSION, que entra por último: parou no meio, a próxima checagem do app refaz
function Move-App([string]$novos) {
    foreach ($exe in Get-ChildItem $novos -Filter *.exe) {
        $atual = Join-Path $app $exe.Name
        if (Test-Path $atual) { Move-Item $atual "$atual.$PID.old" -Force }
    }
    foreach ($arquivo in Get-ChildItem $novos -Recurse -File) {
        $relativo = $arquivo.FullName.Substring($novos.Length + 1)
        if ($relativo -eq 'VERSION') { continue }
        $destino = Join-Path $app $relativo
        New-Item -ItemType Directory -Force (Split-Path $destino) | Out-Null
        Move-Item $arquivo.FullName $destino -Force
    }
}

function New-Atalho([string]$caminho, [string]$pythonw) {
    New-Item -ItemType Directory -Force (Split-Path $caminho) | Out-Null
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($caminho)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = '"' + (Join-Path $app 'ditado.pyw') + '"'
    $lnk.WorkingDirectory = $app
    $lnk.IconLocation = Join-Path $app 'icones\renantalk.ico'
    $lnk.Description = 'RenanTalk - ditado por voz (Ctrl+Win)'
    $lnk.Save()
}

function Start-Ditado([string]$pythonw) {
    Start-Process $pythonw -ArgumentList ('"' + (Join-Path $app 'ditado.pyw') + '" --atualizado') -WorkingDirectory $app
}

New-Item -ItemType Directory -Force $app, $dados, $tmp | Out-Null
$primeira = -not (Test-Path (Join-Path $app 'VERSION'))
$aberto = $null
try {
    Write-Registro 'instalação iniciada'
    Remove-Item $sinal -ErrorAction SilentlyContinue  # sobra de outra vez fecharia o popup antes da hora
    Open-Popup $Popup ''

    if (-not $Pacote) {
        $Pacote = Join-Path $tmp 'RenanTalk.zip'
        Set-Fase 'baixando' 0
        Save-Arquivo $url $Pacote $true
    }
    $novos = Join-Path $tmp 'app'
    Expand-Archive $Pacote -DestinationPath $novos -Force
    foreach ($nome in 'ditado.pyw', 'VERSION', 'requirements.txt') {
        if (-not (Test-Path (Join-Path $novos $nome))) { throw "O pacote veio sem $nome." }
    }
    $versao = (Get-Content (Join-Path $novos 'VERSION') -Encoding UTF8 -TotalCount 1).Split(' ')[0]
    Write-Registro "versão $versao"
    Open-Popup (Join-Path $novos 'renantalk-config.exe') $versao

    # Python e dependências antes do código: se falhar, a versão instalada segue inteira e aberta
    Set-Fase 'dependencias'
    $python = Find-Python
    if (-not $python) { $python = Install-Python }
    $pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
    Invoke-Programa $python @('-m', 'pip', 'install', '--user', '-q', '--disable-pip-version-check', '-r', (Join-Path $novos 'requirements.txt'))
    if ($LASTEXITCODE -ne 0) { throw "As dependências não foram instaladas (pip terminou com $LASTEXITCODE)." }

    Set-Fase 'instalando'
    $aberto = Get-Ditado
    Close-Ditado $aberto
    Move-App $novos

    # Inicia com o Windows. Ao atualizar, quem desligou essa opção continua com ela desligada
    $inicio = Join-Path $programas 'Startup\RenanTalk.lnk'
    if ($primeira -or (Test-Path $inicio)) { New-Atalho $inicio $pythonw }
    New-Atalho (Join-Path $programas 'RenanTalk.lnk') $pythonw  # a busca do Iniciar não indexa a pasta Startup
    Remove-Item (Join-Path $programas 'Startup\Ditado Groq.lnk') -ErrorAction SilentlyContinue  # nome antigo do app

    Move-Item (Join-Path $novos 'VERSION') (Join-Path $app 'VERSION') -Force

    Set-Fase 'reiniciando'
    Start-Ditado $pythonw
    Write-Registro "RenanTalk $versao instalado"
    Write-Host "RenanTalk $versao instalado em $app. Segure Ctrl+Win para ditar."
} catch {
    Write-Registro "ERRO: $($_.Exception.Message) (linha $($_.InvocationInfo.ScriptLineNumber))"
    Set-Fase 'erro'
    if ($aberto -and $aberto.HasExited) { Start-Ditado $pythonw }  # não deixa a pessoa sem o ditado
    throw
} finally {
    if ($script:janela) { try { $script:janela.StandardInput.Close() } catch { } }  # o popup espera o app avisar que abriu
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
