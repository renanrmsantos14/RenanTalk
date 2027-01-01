# Baixa a Blood v0.0.30 (release oficial) e o instalador da mesma tag, confere os dois e instala. Só no CI.
$ErrorActionPreference = 'Stop'
$versao = '0.0.30'
$zip = "blood-$versao-windows-x86_64.zip"
$hash = 'cd2afe5aeeb4a63d72cf7800b27bb349a99b069ddbae7592852778dbf9fddbec'
$dir = Join-Path $env:RUNNER_TEMP 'blood-baixado'
New-Item -ItemType Directory -Force $dir | Out-Null
$base = "https://github.com/anomalyco/blood/releases/download/v$versao"
Invoke-WebRequest "$base/$zip" -OutFile "$dir\$zip"
Invoke-WebRequest "$base/SHA256SUMS.txt" -OutFile "$dir\SHA256SUMS.txt"
Invoke-WebRequest "https://raw.githubusercontent.com/anomalyco/blood/v$versao/tools/install/install.ps1" -OutFile "$dir\install.ps1"
$raiz = Join-Path $env:RUNNER_TEMP 'blood'
pwsh -NoProfile -File "$dir\install.ps1" -ArchivePath "$dir\$zip" -ChecksumsPath "$dir\SHA256SUMS.txt" -ExpectedSha256 $hash -InstallRoot $raiz -NoPathUpdate
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Add-Content $env:GITHUB_PATH (Join-Path $raiz 'bin')
