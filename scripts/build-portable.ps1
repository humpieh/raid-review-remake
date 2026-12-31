# Builds dist\RaidReview-<version>.zip, the portable app: the Angular app (web\dist), the icon, the PyInstaller bundle
# (dist\RaidReview), then a zip holding one "Raid Review" folder (Raid Review.exe + _internal). The desktop app is
# the same app as the hosted site, so the bundle carries the Angular build. Needs uv and Node.js (npm); with
# -SkipWebBuild it uses the build already in web\dist. The version comes from pyproject.toml.
param([switch]$SkipWebBuild)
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

# The Angular app, built fresh from the source in the zip. Node.js comes from its default install folder when it
# isn't on PATH yet (as scripts\deploy-hosted.ps1 does).
$web = Join-Path $repo "web"
$built = Join-Path $web "dist\raid-review-web\browser\index.html"
if (-not $SkipWebBuild) {
    $node = "C:\Program Files\nodejs"
    if (Test-Path $node) { $env:PATH = "$node;" + $env:PATH }
    $npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
    if (-not $npm) {
        if (Test-Path $built) {
            Write-Warning "npm not found: building with the Angular app already in web\dist. Install Node.js (nodejs.org, LTS) to build it fresh."
        } else {
            throw "npm not found and web\dist holds no Angular app: install Node.js (nodejs.org, LTS) first, or run ng build in web\ yourself."
        }
    } else {
        function Invoke-Npm {   # npm and ng write their progress to stderr, which must not stop this script
            $saved = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            try {
                & $npm --prefix $web @args
                if ($LASTEXITCODE) { throw "npm $($args -join ' ') failed (exit code $LASTEXITCODE)." }
            } finally { $ErrorActionPreference = $saved }
        }
        if (-not (Test-Path (Join-Path $web "node_modules"))) { Invoke-Npm install --no-audit --no-fund }
        Invoke-Npm run build
    }
}
if (-not (Test-Path $built)) { throw "web\dist holds no Angular app: build it first (cd web; ng build)." }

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
