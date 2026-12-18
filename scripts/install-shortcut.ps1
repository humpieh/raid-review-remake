# Creates a "Raid Review" Start-menu shortcut that opens the desktop app.
# Re-run any time (e.g. after moving the repo). Requires `uv sync` to have been run.
$ErrorActionPreference = "Stop"

$repo = Split-Path $PSScriptRoot -Parent
$pythonw = Join-Path $repo ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Missing $pythonw - run 'uv sync' in $repo first." }

& (Join-Path $PSScriptRoot "make-icon.ps1")
$ico = Join-Path $repo "app\static\app.ico"

$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Raid Review.lnk"
$sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sc.TargetPath = $pythonw
$sc.Arguments = "-m app.desktop"
$sc.WorkingDirectory = $repo
$sc.IconLocation = $ico
$sc.Description = "Raid Review (local)"
$sc.Save()
Write-Output "Shortcut created: $lnk"
