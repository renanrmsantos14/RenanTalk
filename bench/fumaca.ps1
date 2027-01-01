# Só para o CI: manda os pedidos, espera "pronto", confere a janela, fotografa a tela e exige saída 0.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Name U -Namespace W -MemberDefinition @'
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowExW(IntPtr p, IntPtr a, string c, string t);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern long GetWindowLongPtrW(IntPtr h, int i);
'@
$i = [Diagnostics.ProcessStartInfo]::new((Resolve-Path "$PSScriptRoot/target/release/barra-gpui.exe"))
$i.UseShellExecute = $false
$i.RedirectStandardInput = $i.RedirectStandardOutput = $i.RedirectStandardError = $true
$i.StandardOutputEncoding = [Text.Encoding]::UTF8
$p = [Diagnostics.Process]::Start($i)
$erros = $p.StandardError.ReadToEndAsync()
$estado = "estado`trec`t0`t0`tazul`tmedia`tembaixo`tRealtek`t"

function Dizer($l) { $p.StandardInput.Write("$l`n"); $p.StandardInput.Flush() }
function Esperar-Pronto {
  $t = $p.StandardOutput.ReadLineAsync()
  if (-not $t.Wait(30000)) { $p.Kill(); throw "sem 'pronto' em 30 s. stderr: $($erros.Result)" }
  if ($t.Result -ne 'pronto') { throw "esperava 'pronto', veio '$($t.Result)'. stderr: $($erros.Result)" }
  Write-Host 'pronto'
}
function Falar($segundos) {
  $fim = (Get-Date).AddSeconds($segundos)
  $n = 0
  while ((Get-Date) -lt $fim) {
    $n++
    $v = [math]::Abs([math]::Sin($n / 3.0)) * 0.6
    Dizer ("volume`t" + $v.ToString('0.000', [cultureinfo]::InvariantCulture))
    Start-Sleep -Milliseconds 60
  }
}
function Fotografar($nome) {
  $r = [Windows.Forms.Screen]::PrimaryScreen.Bounds
  $b = [Drawing.Bitmap]::new($r.Width, $r.Height)
  $g = [Drawing.Graphics]::FromImage($b)
  $g.CopyFromScreen($r.Location, [Drawing.Point]::Empty, $r.Size)
  $b.Save("$PSScriptRoot/$nome.png")
  $g.Dispose(); $b.Dispose()
}
function Achar-Janela {
  $h = [IntPtr]::Zero
  while (($h = [W.U]::FindWindowExW([IntPtr]::Zero, $h, $null, $null)) -ne [IntPtr]::Zero) {
    $id = [uint32]0; [void][W.U]::GetWindowThreadProcessId($h, [ref]$id)
    if ($id -eq $p.Id -and ([W.U]::GetWindowLongPtrW($h, -20) -band 0x80000)) { return $h }
  }
  throw 'janela não encontrada'
}

Dizer $estado
Esperar-Pronto
Falar 3
$h = Achar-Janela
Write-Host ("visível={0} exstyle=0x{1:X} tem_foco={2}" -f [W.U]::IsWindowVisible($h), [W.U]::GetWindowLongPtrW($h, -20), ([W.U]::GetForegroundWindow() -eq $h))
Fotografar 'tela-gravando'
Dizer 'some'
Start-Sleep -Seconds 1
if ([W.U]::IsWindowVisible($h)) { throw 'não escondeu com some' }
$p.Refresh(); $cpu = $p.TotalProcessorTime.TotalMilliseconds
Start-Sleep -Seconds 5
$p.Refresh(); Write-Host ("CPU escondida: {0:0} ms em 5 s" -f ($p.TotalProcessorTime.TotalMilliseconds - $cpu))
Fotografar 'tela-escondida'
Dizer $estado
Esperar-Pronto
Falar 2
$p.StandardInput.Close()
$resto = $p.StandardOutput.ReadToEndAsync()
if (-not $p.WaitForExit(15000)) { $p.Kill(); throw 'não saiu com EOF' }
Write-Host $resto.Result
Write-Host "stderr: $($erros.Result)"
if ($p.ExitCode -ne 0) { throw "código $($p.ExitCode)" }
