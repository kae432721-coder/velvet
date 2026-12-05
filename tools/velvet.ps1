<#
  velvet: start, stop and manage Velvet from any terminal.

    velvet              run Velvet in this terminal (live log, Ctrl+C stops it) and open the app
    velvet phone        same, in phone mode (phones on your Wi-Fi can log in)
    velvet start        run Velvet in the background instead (minimised window, log in velvet.log)
    velvet stop         stop the server
    velvet restart      stop, then start again (add "phone" for phone mode)
    velvet status       is it running, in which mode, and how fast are lookups
    velvet logs         show the end of velvet.log  (velvet logs -f to keep watching)
    velvet open         open the app window only
    velvet update       get the latest code, update packages, restart if running
    velvet test         run the test suite
    velvet help         show this list

  Installed by tools\install-velvet-command.ps1 (which puts bin\velvet.cmd on your PATH).
#>
param(
  [Parameter(Position = 0)] [string] $Command = "run",
  [Parameter(Position = 1, ValueFromRemainingArguments = $true)] [string[]] $Rest = @()
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root "venv\Scripts\python.exe"
$Log = Join-Path $Root "velvet.log"
$Port = 8000
$Url = "http://127.0.0.1:$Port"

function Write-Info($msg) { Write-Host $msg -ForegroundColor Gray }
function Write-Ok($msg)   { Write-Host $msg -ForegroundColor Green }
function Write-Warn2($msg) { Write-Host $msg -ForegroundColor Yellow }
function Write-Bad($msg)  { Write-Host $msg -ForegroundColor Red }

function Get-Health {
  try { return Invoke-RestMethod -Uri "$Url/api/health" -TimeoutSec 2 } catch { return $null }
}

function Get-ServerProcess {
  try {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
    if ($conn) { return Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue }
  } catch { }
  return $null
}

function Test-Setup {
  if (-not (Test-Path $Py)) {
    Write-Bad "Velvet's Python environment isn't set up (no $Py)."
    Write-Info "Set it up once, from $Root :"
    Write-Info "    python -m venv venv"
    Write-Info "    .\venv\Scripts\pip install -r requirements.txt"
    exit 1
  }
}

function Open-App {
  # Edge is registered with Windows ("App Paths"), so Start-Process finds it even though it isn't on PATH
  try { Start-Process msedge "--app=$Url" -ErrorAction Stop }
  catch { Start-Process $Url }   # no Edge: use the default browser
}

function Start-Velvet([bool] $phone) {
  Test-Setup
  if (Get-Health) {
    if ($phone) {
      Write-Warn2 "Velvet is already running. To switch to phone mode run:  velvet restart phone"
    } else {
      Write-Ok "Velvet is already running."
    }
    Open-App
    return
  }
  if (Get-ServerProcess) {
    Write-Bad "Something else is using port $Port, so Velvet can't start. Run 'velvet stop' to close it."
    exit 1
  }
  # tools\run-server.cmd reads these; the started window inherits them
  if ($phone) { $env:VELVET_HOST = "0.0.0.0"; $env:VELVET_LAN = "1" }
  else        { $env:VELVET_HOST = "127.0.0.1"; Remove-Item Env:VELVET_LAN -ErrorAction SilentlyContinue }
  $runner = Join-Path $PSScriptRoot "run-server.cmd"
  Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$runner`"" -WindowStyle Minimized | Out-Null
  Write-Host -NoNewline "Starting Velvet"
  for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    Write-Host -NoNewline "."
    if (Get-Health) {
      Write-Host ""
      Write-Ok ("Velvet is running" + $(if ($phone) { " in phone mode" } else { "" }) + " at $Url")
      if ($phone) { Show-PhoneInfo }
      Open-App
      return
    }
  }
  Write-Host ""
  Write-Bad "Velvet didn't start within 30 seconds. The end of velvet.log:"
  if (Test-Path $Log) { Get-Content $Log -Tail 25 }
  exit 1
}

# Like a hand-made "velvet" command: the server runs right here with its log on screen,
# the app window opens as soon as it answers, and Ctrl+C stops everything.
function Invoke-Foreground([bool] $phone) {
  Test-Setup
  if (Get-Health) {
    Write-Ok "Velvet is already running, opening the app. (Stop it with: velvet stop)"
    Open-App
    return
  }
  if (Get-ServerProcess) {
    Write-Bad "Something else is using port $Port, so Velvet can't start. Run 'velvet stop' to close it."
    exit 1
  }
  $bind = if ($phone) { "0.0.0.0" } else { "127.0.0.1" }
  if ($phone) {
    $env:VELVET_LAN = "1"
    Write-Warn2 "Phone mode: devices on your Wi-Fi can open Velvet after logging in with your password."
    Write-Info "If Windows asks whether Python may use private networks, choose Allow."
  } else {
    Remove-Item Env:VELVET_LAN -ErrorAction SilentlyContinue
  }
  # A small hidden helper waits until the server answers, then opens the app window
  $opener = @"
for (`$i = 0; `$i -lt 40; `$i++) {
  Start-Sleep -Milliseconds 750
  try { Invoke-WebRequest -UseBasicParsing '$Url/api/health' -TimeoutSec 2 | Out-Null } catch { continue }
  try { Start-Process msedge '--app=$Url' -ErrorAction Stop } catch { Start-Process '$Url' }
  break
}
"@
  # Sent base64-encoded so quotes and line breaks in the helper survive being passed to a new PowerShell
  $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($opener))
  Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoProfile", "-EncodedCommand", $encoded | Out-Null
  Write-Info "Velvet is starting. Press Ctrl+C to stop it."
  Push-Location $Root
  try { & $Py -m uvicorn backend.main:app --host $bind --port $Port }
  finally { Pop-Location }
}

function Stop-Velvet {
  $proc = Get-ServerProcess
  if (-not $proc) { Write-Info "Velvet isn't running."; return }
  Stop-Process -Id $proc.Id -Force
  for ($i = 0; $i -lt 10 -and (Get-ServerProcess); $i++) { Start-Sleep -Milliseconds 300 }
  Write-Ok "Velvet stopped."
}

function Show-PhoneInfo {
  try { $lan = Invoke-RestMethod -Uri "$Url/api/lan" -TimeoutSec 2 } catch { return }
  if (-not $lan.enabled) { return }
  if ($lan.addresses) { Write-Info ("On your phone (same Wi-Fi), open: " + ($lan.addresses -join "  or  ")) }
  if (-not $lan.has_password) { Write-Warn2 "Set a phone password first: Velvet > Settings > Use Velvet on your phone." }
}

function Show-Status {
  $h = Get-Health
  if (-not $h) {
    if (Get-ServerProcess) { Write-Warn2 "Port $Port is in use, but Velvet isn't answering. Try: velvet restart" }
    else { Write-Info "Velvet isn't running. Start it with: velvet" }
    return
  }
  Write-Ok "Velvet is running at $Url"
  try { $lan = Invoke-RestMethod -Uri "$Url/api/lan" -TimeoutSec 2 } catch { $lan = $null }
  if ($lan -and $lan.enabled) { Write-Info "Mode: phone mode"; Show-PhoneInfo } else { Write-Info "Mode: this computer only" }
  Write-Info ("Downloads folder: " + $h.music_dir)
  $s = $h.stream_lookups
  if ($s) {
    $avg = if ($s.avg_ms) { "{0:N1} s" -f ($s.avg_ms / 1000) } else { "none yet" }
    Write-Info ("Song lookups: {0} done, average {1}; {2} songs ready to play instantly" -f $s.done, $avg, $s.cached_urls)
    if ($s.warmups_paused_s -gt 0) { Write-Warn2 ("The music service asked Velvet to slow down; background prep resumes in {0} min" -f [math]::Ceiling($s.warmups_paused_s / 60)) }
  }
  try {
    $dl = Invoke-RestMethod -Uri "$Url/api/auto-download" -TimeoutSec 2
    if ($dl.enabled) {
      $now = if ($dl.current) { "downloading '$($dl.current)', " } else { "" }
      Write-Info ("Auto-download of liked songs: on ({0}{1} waiting)" -f $now, $dl.queued)
    }
  } catch { }
}

function Show-Logs([string[]] $opts) {
  if (-not (Test-Path $Log)) { Write-Info "No velvet.log yet. It's created when Velvet starts from 'velvet' or Start-Velvet.bat."; return }
  if ($opts -contains "-f" -or $opts -contains "follow") { Get-Content $Log -Tail 30 -Wait }
  else { Get-Content $Log -Tail 40 }
}

function Update-Velvet {
  Test-Setup
  $wasRunning = [bool](Get-Health)
  if (-not (Test-Path (Join-Path $Root ".git"))) {
    Write-Warn2 "This copy wasn't downloaded with git, so it can't update itself."
    Write-Info "Download the latest Velvet zip, unpack it over this folder, and run Install-Velvet.bat."
    Write-Info "Your library is stored separately, so nothing is lost."
    return
  }
  Push-Location $Root
  try {
    Write-Info "Getting the latest code..."
    git pull
    if ($LASTEXITCODE -ne 0) { Write-Bad "git pull failed (see above). Nothing else was changed."; exit 1 }
    Write-Info "Updating packages..."
    & $Py -m pip install -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Bad "Updating packages failed (see above)."; exit 1 }
  } finally { Pop-Location }
  if ($wasRunning) {
    Write-Info "Restarting so the new version loads..."
    Stop-Velvet
    Start-Velvet $false
  } else {
    Write-Ok "Velvet is up to date. Start it with: velvet"
  }
}

function Invoke-Tests {
  Test-Setup
  Push-Location $Root
  try {
    & $Py -m pip install -q -r requirements-dev.txt
    & $Py -m pytest -q @Rest
    exit $LASTEXITCODE
  } finally { Pop-Location }
}

function Show-Help {
  Write-Host ""
  Write-Host "velvet" -ForegroundColor Yellow -NoNewline; Write-Host "              run Velvet here with its live log, open the app (Ctrl+C stops)"
  Write-Host "velvet phone" -ForegroundColor Yellow -NoNewline; Write-Host "        same, in phone mode (phones on your Wi-Fi log in)"
  Write-Host "velvet start" -ForegroundColor Yellow -NoNewline; Write-Host "        run in the background instead (velvet start phone for phone mode)"
  Write-Host "velvet stop" -ForegroundColor Yellow -NoNewline; Write-Host "         stop the server"
  Write-Host "velvet restart" -ForegroundColor Yellow -NoNewline; Write-Host "      stop and start again (velvet restart phone for phone mode)"
  Write-Host "velvet status" -ForegroundColor Yellow -NoNewline; Write-Host "       running? which mode? how fast?"
  Write-Host "velvet logs" -ForegroundColor Yellow -NoNewline; Write-Host "         end of velvet.log (velvet logs -f keeps watching)"
  Write-Host "velvet open" -ForegroundColor Yellow -NoNewline; Write-Host "         open the app window"
  Write-Host "velvet update" -ForegroundColor Yellow -NoNewline; Write-Host "       latest code + packages, restart if running"
  Write-Host "velvet test" -ForegroundColor Yellow -NoNewline; Write-Host "         run the tests"
  Write-Host ""
}

switch ($Command.ToLower()) {
  "run"     { Invoke-Foreground ($Rest -contains "phone") }
  "phone"   { Invoke-Foreground $true }
  "start"   { Start-Velvet ($Rest -contains "phone") }
  "stop"    { Stop-Velvet }
  "restart" { Stop-Velvet; Start-Velvet ($Rest -contains "phone") }   # restarts in the background
  "status"  { Show-Status }
  "logs"    { Show-Logs $Rest }
  "log"     { Show-Logs $Rest }
  "open"    { if (Get-Health) { Open-App } else { Write-Info "Velvet isn't running. Start it with: velvet" } }
  "update"  { Update-Velvet }
  "test"    { Invoke-Tests }
  { $_ -in "help", "-h", "--help", "/?" } { Show-Help }
  default   { Write-Bad "Unknown command '$Command'."; Show-Help; exit 1 }
}
