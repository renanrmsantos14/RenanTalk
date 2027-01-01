# Teste de fumaça no runner do CI: alimenta o stdin, confere a saída, a janela e a CPU escondida.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class U {
  public delegate bool Cb(IntPtr h, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L, T, Rr, B; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(Cb cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll", EntryPoint="GetWindowLongPtrW")] public static extern IntPtr Estilo(IntPtr h, int i);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
"@
$prova = Join-Path $env:GITHUB_WORKSPACE 'prova'
New-Item -ItemType Directory -Force $prova | Out-Null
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
$p.StandardInput.Write("estado`trec`t0`t0`tazul`tmedia`tembaixo`tMicrofone Realtek`t`n")
for ($i = 0; $i -lt 60; $i++) {
    $v = 0.02 + 0.3 * [Math]::Abs([Math]::Sin($i / 4.0))
    $p.StandardInput.Write("volume`t$($v.ToString([Globalization.CultureInfo]::InvariantCulture))`n"); $p.StandardInput.Flush(); Start-Sleep -Milliseconds 50
}
$achadas = [System.Collections.Generic.List[IntPtr]]::new()
[U]::EnumWindows({ param($h, $l) $id = 0; [void][U]::GetWindowThreadProcessId($h, [ref]$id); if ($id -eq $p.Id -and [U]::IsWindowVisible($h)) { $achadas.Add($h) }; $true }, [IntPtr]::Zero) | Out-Null
$tela = [System.Windows.Forms.Screen]::PrimaryScreen
"tela: $($tela.Bounds) trabalho: $($tela.WorkingArea)"
foreach ($h in $achadas) {
    $r = New-Object U+R; [void][U]::GetWindowRect($h, [ref]$r)
    "janela: $($r.L),$($r.T) $($r.Rr - $r.L)x$($r.B - $r.T) exstyle 0x$('{0:X8}' -f [int64][U]::Estilo($h, -20)) em foco: $($h -eq [U]::GetForegroundWindow())"
    $bmp = [System.Drawing.Bitmap]::new($r.Rr - $r.L, $r.B - $r.T)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
    $bmp.Save((Join-Path $prova 'barra.png'))
    $g.Dispose(); $bmp.Dispose()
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
