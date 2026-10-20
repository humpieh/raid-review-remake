# Creates a "Raid Review" Start-menu shortcut that opens the desktop app.
# Re-run any time (e.g. after moving the repo). Requires `uv sync` to have been run.
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$repo = Split-Path $PSScriptRoot -Parent
$pythonw = Join-Path $repo ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Missing $pythonw - run 'uv sync' in $repo first." }

# Build app.ico from the guild logo (256px PNG embedded in an ICO container).
$png = Join-Path $repo "app\static\MyGuild_v2.png"
$ico = Join-Path $repo "app\static\app.ico"
$src = [System.Drawing.Image]::FromFile($png)
$bmp = New-Object System.Drawing.Bitmap 256, 256
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$scale = [Math]::Min(256 / $src.Width, 256 / $src.Height)
$w = [int]($src.Width * $scale); $h = [int]($src.Height * $scale)
$g.DrawImage($src, [int]((256 - $w) / 2), [int]((256 - $h) / 2), $w, $h)
$ms = New-Object System.IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose(); $src.Dispose()
$pngBytes = $ms.ToArray()
$fs = [System.IO.File]::Create($ico)
$bw = New-Object System.IO.BinaryWriter $fs
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]1)          # ICONDIR
$bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0)  # 256x256, no palette
$bw.Write([uint16]1); $bw.Write([uint16]32)
$bw.Write([uint32]$pngBytes.Length); $bw.Write([uint32]22)
$bw.Write($pngBytes)
$bw.Close()

$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Raid Review.lnk"
$sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sc.TargetPath = $pythonw
$sc.Arguments = "-m app.desktop"
$sc.WorkingDirectory = $repo
$sc.IconLocation = $ico
$sc.Description = "Raid Review (local)"
$sc.Save()
Write-Output "Shortcut created: $lnk"
