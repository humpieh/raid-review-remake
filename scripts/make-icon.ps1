# Copies the Skitsamma app icon (app\static\favicon.ico) to app\static\app.ico for the desktop
# shortcut and the portable build. Used by install-shortcut.ps1 and build-portable.ps1.
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$src = Join-Path $repo "app\static\favicon.ico"
$ico = Join-Path $repo "app\static\app.ico"
if (-not (Test-Path $src)) { throw "Missing $src" }
Copy-Item $src $ico -Force
