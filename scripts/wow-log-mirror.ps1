# Mirrors new WoW combat-log bytes into a real folder Chrome/Edge will open.
#
# Chrome and Edge refuse to open folders under Program Files (and resolve junctions back into it), while
# WoW keeps its combat log there. Start this once before raiding and leave the window open (minimised is
# fine): it copies everything WoW appends to WoWCombatLog.txt into Documents\RaidReviewWoWLogs, which the
# combat-log watcher at /live/#/watcher can read. Only the new bytes are copied, so starting it with a
# large old log costs nothing.
param(
    [string]$Source = "C:\Program Files (x86)\World of Warcraft\_retail_\Logs\WoWCombatLog.txt",
    [string]$Folder = "$env:USERPROFILE\Documents\RaidReviewWoWLogs"
)
$ErrorActionPreference = "Stop"
$dest = Join-Path $Folder "WoWCombatLog.txt"

New-Item -ItemType Directory -Force $Folder | Out-Null
if (Test-Path $dest) { Remove-Item -Force $dest }
[System.IO.File]::WriteAllBytes($dest, [byte[]]@())

# Start at the current end of the log: the watcher only cares about pulls that end after it starts.
$pos = if (Test-Path $Source) { [long](Get-Item $Source).Length } else { [long]0 }

Write-Output "Copying new WoW combat-log lines to $dest"
Write-Output "In Raid Review's combat-log watcher, choose this folder: $Folder"
Write-Output "Leave this window open while raiding. Press Ctrl+C to stop."

while ($true) {
    try {
        if (Test-Path $Source) {
            $len = [long](Get-Item $Source).Length
            if ($len -lt $pos) { $pos = [long]0 }                 # WoW started a new log file
            if ($len -gt $pos) {
                $in = [System.IO.File]::Open($Source, 'Open', 'Read', 'ReadWrite')
                try {
                    $in.Seek($pos, 'Begin') | Out-Null
                    $buf = New-Object byte[] ([int][Math]::Min($len - $pos, 1048576))
                    $read = $in.Read($buf, 0, $buf.Length)
                    $pos += $read
                } finally { $in.Close() }
                if ($read -gt 0) {
                    $out = [System.IO.File]::Open($dest, 'Append', 'Write', 'ReadWrite')
                    try { $out.Write($buf, 0, $read) } finally { $out.Close() }
                }
            }
        }
    } catch {
        Start-Sleep -Seconds 1                                      # WoW may be rotating the file: try again
    }
    Start-Sleep -Milliseconds 1000
}
