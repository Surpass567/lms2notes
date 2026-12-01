# Capture the GUI window into docs/screenshot.png
# Uses PrintWindow so DPI scaling / window z-order cannot shift the result.
# ASCII-only on purpose: Windows PowerShell 5.1 mis-parses UTF-8 without BOM.
$ErrorActionPreference = 'Stop'
$py = 'D:\soft\python3.13.9\python3.13.exe'
$root = 'D:\work\open-source\lms2notes'
$out = Join-Path $root 'docs\screenshot.png'
$env:PYTHONPATH = Join-Path $root 'src'
$env:PYTHONIOENCODING = 'utf-8'

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int cmd);
  [DllImport("shcore.dll")] public static extern int SetProcessDpiAwareness(int value);
}
"@
try { [void][Win]::SetProcessDpiAwareness(2) } catch { }

$proc = Start-Process -FilePath $py -ArgumentList @('-m', 'lms2notes', 'gui') -PassThru -WorkingDirectory $root
Start-Sleep -Seconds 6

$h = [IntPtr]::Zero
for ($i = 0; $i -lt 24; $i++) {
  $p = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
  if ($p -and $p.MainWindowHandle -ne 0) { $h = $p.MainWindowHandle; break }
  Start-Sleep -Milliseconds 500
}
if ($h -eq [IntPtr]::Zero) {
  Get-Process -Name 'python*' -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowTitle -like '*lms2notes*' } |
    ForEach-Object { $h = $_.MainWindowHandle }
}
if ($h -eq [IntPtr]::Zero) {
  Write-Host 'NO_WINDOW'
  Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  exit 1
}

[void][Win]::ShowWindow($h, 9)
[void][Win]::SetForegroundWindow($h)
Start-Sleep -Milliseconds 1200

$r = New-Object Win+RECT
[void][Win]::GetWindowRect($h, [ref]$r)
$w = $r.Right - $r.Left
$ht = $r.Bottom - $r.Top
Write-Host ("WINDOW {0}x{1} at {2},{3}" -f $w, $ht, $r.Left, $r.Top)

$bmp = New-Object System.Drawing.Bitmap $w, $ht
$g = [System.Drawing.Graphics]::FromImage($bmp)
$hdc = $g.GetHdc()
$ok = [Win]::PrintWindow($h, $hdc, 2)
$g.ReleaseHdc($hdc)
if (-not $ok) {
  Write-Host 'PrintWindow failed, falling back to screen copy'
  $g.CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
}
$g.Dispose()
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Host ("SAVED {0} {1} bytes" -f $out, (Get-Item $out).Length)

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Get-Process -Name 'python*' -ErrorAction SilentlyContinue |
  Where-Object { $_.MainWindowTitle -like '*lms2notes*' } |
  ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
