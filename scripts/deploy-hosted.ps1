# Deploys Raid Review to production (https://raid-review-ten.vercel.app), carefully.
# Run it from anywhere, after building the watcher with "ng build" in web/. Prints no secret and no
# database address. It stops when something is importing or being analysed on the site, or when the upload
# list holds anything but the application, the migrations, the build files and the built watcher (AGENTS.md).
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)      # the project root, wherever it is
$env:PATH = "C:\Program Files\nodejs;" + $env:PATH
$vercel = (Get-Command vercel.cmd -ErrorAction SilentlyContinue).Source
if (-not $vercel) { $vercel = Join-Path $env:APPDATA 'npm\vercel.cmd' }
$uv = (Get-Command uv.exe -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\uv.exe' }
$dir = Join-Path $env:LOCALAPPDATA 'Temp\opencode'
$log = Join-Path $dir 'rr-deploy-log.txt'
$tmp = Join-Path $dir 'rr-env-pull.txt'

# 1. Nothing may be importing or analysing: a deploy cuts the request doing it.
Remove-Item $tmp -Force -ErrorAction SilentlyContinue
& $vercel env pull $tmp --environment production --yes 2>$null | Out-Null
$line = Get-Content $tmp -ErrorAction SilentlyContinue | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1
Remove-Item $tmp -Force -ErrorAction SilentlyContinue
$url = ($line -replace '^DATABASE_URL=', '').Trim().Trim([char]34)
$secret = ((($url -split '://', 2)[1] -split '@')[0] -split ':', 2)[-1]
$hostpart = (($url -split '@', 2)[1] -split '[/?]', 2)[0]
if (-not $secret -or -not $hostpart) { 'could not read the database address: not deploying'; exit 1 }
$env:RR_DB = $url
$env:PYTHONPATH = (Get-Location).Path
$state = @(& $uv run python (Join-Path $PSScriptRoot 'dev\site_busy.py') 2>&1 | ForEach-Object { "$_".Replace($secret, '<secret>').Replace($hostpart, '<host>') })
Remove-Item Env:\RR_DB, Env:\PYTHONPATH -ErrorAction SilentlyContinue
$busy = ((@($state | Where-Object { $_ -match '^BUSY ' }) | Select-Object -First 1) -replace 'BUSY ', '')
$analysing = ((@($state | Where-Object { $_ -match '^PULLS ' }) | Select-Object -First 1) -replace 'PULLS ', '')
"imports waiting or running: $busy | analyses running: $analysing"
if ($busy -ne '0' -or $analysing -ne '0') { 'something is running on the site: not deploying now'; exit 1 }

# 2. What would be uploaded: only the application, the migrations, the build files and the built watcher.
#    Bytecode folders left by test runs and builds go first: they have no place in a deployment or here.
Get-ChildItem app, migrations, tests -Recurse -Directory -Filter __pycache__ | ForEach-Object { Remove-Item $_.FullName -Recurse -Force }
& $vercel deploy --prod --yes --dry *> $log
$j = Get-Content $log -Raw
$s = $j.IndexOf('{')
$obj = ($j.Substring($s) | ConvertFrom-Json)
$paths = @($obj.files | ForEach-Object { $_.path })
$outside = @($paths | Where-Object { $_ -notmatch '^(app|migrations)[\\/]' -and $_ -notmatch '^web[\\/]dist[\\/]raid-review-web[\\/]browser([\\/]|$)' -and $_ -notmatch '^(\.python-version|alembic\.ini|pyproject\.toml|uv\.lock|vercel\.json)$' })
$stray = @($paths | Where-Object { $_ -match '^-c$|^zz-|^rr-|\.env|\.pyc$|__pycache__' })
"upload: $($paths.Count) entries | watcher built: $(@($paths | Where-Object { $_ -match '^web[\\/]dist' }).Count) files | outside the allowlist: $($outside.Count) | stray: $($stray.Count)"
$outside | Select-Object -First 5 | ForEach-Object { "   outside: $_" }
$stray | Select-Object -First 5 | ForEach-Object { "   stray: $_" }
if ($outside.Count -or $stray.Count -or @($paths | Where-Object { $_ -match '^web[\\/]dist' }).Count -eq 0) { 'upload list not as it should be: not deploying'; Remove-Item $log -Force; exit 1 }

# 3. Deploy.
& $vercel deploy --prod --yes *> $log
$deployExit = $LASTEXITCODE
$summary = @(Get-Content $log | Where-Object { $_ -match 'Aliased|"readyState"|rror' } | Select-Object -Last 4)
Remove-Item $log -Force
$stale = @(Get-ChildItem app, migrations, tests -Recurse -Directory -Filter __pycache__)
$stale | ForEach-Object { Remove-Item $_.FullName -Recurse -Force }
"deploy exit code: $deployExit (bytecode folders left by the build, removed: $($stale.Count))"
$summary | ForEach-Object { '   ' + $_.Trim() }
if ($deployExit -ne 0) { exit 1 }

# 4. The live site answers.
$known = @{}
Get-Content "$env:USERPROFILE\.config\raid-review\secrets.txt" | ForEach-Object {
  if ($_ -match '^\s*#') { return }
  if ($_ -match '^\s*([A-Z][A-Z0-9_]+)\s*[=:]\s*(.+?)\s*$') { $known[$Matches[1]] = $Matches[2].Trim([char]34).Trim([char]39) }
}
$b = Join-Path $dir 'rr-health.txt'
$code = & curl.exe -s -g -o $b -w '%{http_code}' --max-time 200 -H "Authorization: Bearer $($known['CRON_SECRET'])" 'https://raid-review-ten.vercel.app/api/system/db-check'
$body = [string](Get-Content $b -Raw -ErrorAction SilentlyContinue)
Remove-Item $b -Force -ErrorAction SilentlyContinue
$needs = [regex]::Match($body, '"guildsNeedingMigration":\[[^\]]*\]').Value
"health: HTTP $code | $needs"
exit 0
