# Builds dist\RaidReview-Setup-<version>.exe: the icon, the PyInstaller bundle (dist\RaidReview), then the installer.
# Needs uv and Inno Setup 6 (winget install --id JRSoftware.InnoSetup -e). The version comes from pyproject.toml.
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
Set-Location $repo

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {   # winget's install location, when its folder isn't on PATH yet
    $uv = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_*\uv.exe" -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $uv) { throw "uv not found - install it first (winget install --id astral-sh.uv -e)." }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found - install it first (winget install --id JRSoftware.InnoSetup -e)." }
$version = (Select-String -Path pyproject.toml -Pattern '^version\s*=\s*"(.+)"').Matches[0].Groups[1].Value

& (Join-Path $PSScriptRoot "make-icon.ps1")
& $uv sync --quiet
& $uv run pyinstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging\raid-review.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }
& $iscc /Q "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }
Write-Output "Built dist\RaidReview-Setup-$version.exe"
