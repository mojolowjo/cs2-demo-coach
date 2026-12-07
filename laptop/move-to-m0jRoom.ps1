# One-time move: Documents\CS2Room  ->  Documents\m0jRoom\CS2Room, plus a new Documents\m0jRoom\FortniteRoom.
#   Double-click "Move to m0jRoom.cmd" (same folder), or:
#   powershell -ExecutionPolicy Bypass -File "$HOME\Documents\CS2Room\app\laptop\move-to-m0jRoom.ps1"
#
# What it does (everything inside CS2Room stays exactly as it is):
#  1. copies itself to %TEMP% and runs from there, so nothing holds the CS2Room folder open
#  2. stops and pauses every CS2Room task (site, listener, backup check, update, tunnel) and the programs they started
#  3. moves the CS2Room folder into m0jRoom (a rename on the same drive: instant, nothing is copied or deleted)
#  4. creates m0jRoom\FortniteRoom (replays\inbox, replays\archive, data, logs, tools)
#  5. rebuilds CS2Room's Python env (its .exe helpers remember the old path), re-registers every task with the new
#     paths and adds "FortniteRoom check" (setup.ps1), then restarts the tunnel (setup-tunnel.ps1; the saved key is reused)
# If the move itself fails, the tasks are switched back on and nothing has changed.
# A log of the run is saved to m0jRoom\CS2Room\logs\move-to-m0jRoom.log.

param([string]$From)
$ErrorActionPreference = "Stop"

# 1. relaunch from %TEMP%
if (-not $From) {
  $From = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent        # ...\CS2Room
  $copy = Join-Path $env:TEMP "move-to-m0jRoom.ps1"
  Copy-Item $PSCommandPath $copy -Force
  Start-Process powershell.exe -WorkingDirectory $env:TEMP -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$copy`" -From `"$From`""
  exit 0
}
Set-Location $env:TEMP
$tlog = Join-Path $env:TEMP "move-to-m0jRoom.log"
Start-Transcript -Path $tlog -Force | Out-Null
$Host.UI.RawUI.WindowTitle = "Moving CS2Room into m0jRoom"

$Parent = Split-Path $From -Parent
$Top = Join-Path $Parent "m0jRoom"
$New = Join-Path $Top "CS2Room"
$Fn = Join-Path $Top "FortniteRoom"
$Tasks = "CS2Room site", "CS2Room listener", "CS2Room backup check", "CS2Room update", "CS2Room tunnel"

function Done($code) { Stop-Transcript | Out-Null; Write-Host ""; Read-Host "Press Enter to close"; exit $code }

Write-Host "From: $From"
Write-Host "To:   $New"
if ((Split-Path $Parent -Leaf) -eq "m0jRoom") { Write-Host "CS2Room is already inside m0jRoom. Nothing to do." -ForegroundColor Green; Done 0 }
if (-not (Test-Path (Join-Path $From "app\laptop\cs2room.py"))) { Write-Host "That doesn't look like the CS2Room folder. Stopping." -ForegroundColor Red; Done 1 }
if (Test-Path $New) { Write-Host "$New already exists. Stopping so nothing gets overwritten." -ForegroundColor Red; Done 1 }

# 2. stop + pause the tasks (they restart themselves otherwise), then the programs they started
Write-Host "Stopping CS2Room..." -ForegroundColor Cyan
foreach ($t in $Tasks) {
  if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) {
    Disable-ScheduledTask -TaskName $t | Out-Null
    Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
  }
}
Start-Sleep -Seconds 2
$esc = [regex]::Escape($From)
Get-CimInstance Win32_Process | Where-Object { ($_.ExecutablePath -match "^$esc") -or ($_.CommandLine -match $esc) } |
  Where-Object { $_.ProcessId -ne $PID } | ForEach-Object {
    Write-Host "  closing $($_.Name) ($($_.ProcessId))"
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3

# 3. move (rename) with a few retries
New-Item -ItemType Directory -Force -Path $Top | Out-Null
$moved = $false
for ($i = 1; $i -le 6 -and -not $moved; $i++) {
  try { [IO.Directory]::Move($From, $New); $moved = $true }
  catch {
    Write-Host "  try $i/6: the folder is still in use ($($_.Exception.InnerException.Message))" -ForegroundColor Yellow
    Start-Sleep -Seconds 5
  }
}
if (-not $moved) {
  Write-Host ""
  Write-Host "Couldn't move CS2Room: something still has it open." -ForegroundColor Red
  Write-Host "Close File Explorer windows, editors or terminals showing that folder (and the Claude desktop app if it's linked to it), then run this again."
  foreach ($t in $Tasks) { if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) { Enable-ScheduledTask -TaskName $t | Out-Null } }
  foreach ($t in "CS2Room site", "CS2Room listener", "CS2Room tunnel") { Start-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue }
  if ((Get-ChildItem $Top -Force -ErrorAction SilentlyContinue | Measure-Object).Count -eq 0) { Remove-Item $Top -ErrorAction SilentlyContinue }
  Write-Host "CS2Room is back on, unchanged." -ForegroundColor Green
  Done 1
}
Write-Host "Moved." -ForegroundColor Green

# 4. FortniteRoom
foreach ($d in "replays\inbox", "replays\archive", "data\matches", "logs", "tools") { New-Item -ItemType Directory -Force -Path (Join-Path $Fn $d) | Out-Null }
Write-Host "Created $Fn" -ForegroundColor Green

# 5. fresh Python env, tasks with the new paths (+ FortniteRoom), tunnel
$venv = Join-Path $New ".venv"
if (Test-Path $venv) { Rename-Item $venv ".venv-old" }
$ok = $true
try {
  & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $New "app\laptop\setup.ps1")
  if ($LASTEXITCODE -ne 0) { throw "setup.ps1 exited with $LASTEXITCODE" }
  if (Get-ScheduledTask -TaskName "CS2Room tunnel" -ErrorAction SilentlyContinue) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $New "app\laptop\setup-tunnel.ps1")
    if ($LASTEXITCODE -ne 0) { throw "setup-tunnel.ps1 exited with $LASTEXITCODE" }
  }
} catch { $ok = $false; Write-Host "Setup step failed: $($_.Exception.Message)" -ForegroundColor Red }

# anything still pointing at the old place?
$stale = Get-ScheduledTask | Where-Object { $_.TaskName -like "CS2Room*" -or $_.TaskName -like "FortniteRoom*" } | Where-Object {
  ($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments) $($_.WorkingDirectory)" }) -match [regex]::Escape($From + "\")
}
foreach ($t in $Tasks) { if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) { Enable-ScheduledTask -TaskName $t | Out-Null } }

if ($ok -and -not $stale) {
  Remove-Item (Join-Path $New ".venv-old") -Recurse -Force -ErrorAction SilentlyContinue
  Write-Host ""
  Write-Host "All done. m0jRoom\CS2Room and m0jRoom\FortniteRoom are ready." -ForegroundColor Green
  Write-Host "  CS2 site: http://localhost:8080 (the tunnel address updates in about a minute)"
  Write-Host "  Fortnite replays go in: $Fn\replays\inbox"
} else {
  if ($stale) { Write-Host "These tasks still point at the old folder: $($stale.TaskName -join ', ')" -ForegroundColor Red }
  Write-Host "The folder moved, but setup didn't finish. Send Claude the log below; the old Python env is kept as .venv-old." -ForegroundColor Yellow
}
Stop-Transcript | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $New "logs") | Out-Null
Copy-Item $tlog (Join-Path $New "logs\move-to-m0jRoom.log") -Force -ErrorAction SilentlyContinue
Write-Host "Log: $New\logs\move-to-m0jRoom.log"
Read-Host "Press Enter to close"
