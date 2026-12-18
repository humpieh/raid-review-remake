# Builds dist\RaidReview-<version>.zip, the portable app: the icon, the PyInstaller bundle (dist\RaidReview), then a
# zip holding one "Raid Review" folder (Raid Review.exe + _internal). Needs uv. The version comes from pyproject.toml.
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
Set-Location $repo

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {   # winget's install location, when its folder isn't on PATH yet
    $uv = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_*\uv.exe" -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $uv) { throw "uv not found - install it first (winget install --id astral-sh.uv -e)." }
$version = (Select-String -Path pyproject.toml -Pattern '^version\s*=\s*"(.+)"').Matches[0].Groups[1].Value

& (Join-Path $PSScriptRoot "make-icon.ps1")
& $uv sync --quiet
& $uv run pyinstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging\raid-review.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$stage = Join-Path $repo "build\portable"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item -Recurse "dist\RaidReview" (Join-Path $stage "Raid Review")
Copy-Item LICENSE (Join-Path $stage "Raid Review\LICENSE.txt")
$zip = "dist\RaidReview-$version.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
& $uv run python -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" ($zip -replace '\.zip$', '') $stage
if ($LASTEXITCODE) { throw "Zipping failed" }
Write-Output "Built $zip"
