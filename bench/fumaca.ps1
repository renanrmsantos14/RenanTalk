# Teste de fumaça no runner do CI: alimenta o stdin, confere a saída, a janela e a CPU escondida.
$ErrorActionPreference = 'Stop'
$exe = Join-Path $env:GITHUB_WORKSPACE 'saida\barra.exe'
$psi = [System.Diagnostics.ProcessStartInfo]::new($exe)
$psi.UseShellExecute = $false
$psi.RedirectStandardInput = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$p = [System.Diagnostics.Process]::Start($psi)
$out = $p.StandardOutput.ReadToEndAsync()
$err = $p.StandardError.ReadToEndAsync()
Start-Sleep -Milliseconds 1000
$p.StandardInput.Write("estado`trec`t0`t0`tazul`tmedia`tembaixo`tRealtek`t`n")
for ($i = 0; $i -lt 60; $i++) {
    $p.StandardInput.Write("volume`t0.25`n"); $p.StandardInput.Flush(); Start-Sleep -Milliseconds 50
}
$p.StandardInput.Write("some`n"); $p.StandardInput.Flush()
Start-Sleep -Milliseconds 1000
$p.Refresh(); $a = $p.TotalProcessorTime
Start-Sleep -Seconds 5
$p.Refresh(); $b = $p.TotalProcessorTime
"CPU escondida em 5 s: $(($b - $a).TotalMilliseconds) ms"
$p.StandardInput.Close()
if (-not $p.WaitForExit(10000)) { $p.Kill(); "NAO encerrou no EOF" }
"codigo: $($p.ExitCode)"
"stdout:"; $out.Result
"stderr:"; $err.Result
$bytes = [IO.File]::ReadAllBytes($exe)
$pe = [BitConverter]::ToInt32($bytes, 0x3C)
"subsistema PE: $([BitConverter]::ToUInt16($bytes, $pe + 24 + 68)) (2 = sem console)"
if ($p.ExitCode -ne 0 -or $out.Result -notmatch 'pronto' -or $out.Result -notmatch 'medida:') { exit 1 }
