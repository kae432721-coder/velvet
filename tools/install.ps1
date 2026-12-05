<#
  Velvet installer for Windows. Run by double-clicking Install-Velvet.bat.
  Safe to run again: it only adds what's missing, so it also works as a repair.

  Everything stays on this computer. Velvet runs only here, and your library
  (likes, playlists, history) is stored in your user folder, not online.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step($msg) { Write-Host ""; Write-Host "== $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "   $msg" -ForegroundColor Green }
function Note($msg) { Write-Host "   $msg" -ForegroundColor Gray }
function Bad($msg)  { Write-Host "   $msg" -ForegroundColor Red }
function Ask($q)    { return (Read-Host "   $q (y/n)") -match '^(y|yes)$' }

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

function Find-Python {
  # Prefer the py launcher, then python on PATH; accept 3.10 or newer.
  # (Hashtables, because nested arrays like @(@("py","-3"), @("python")) get flattened by PowerShell.)
  $candidates = @(
    @{ Exe = "py";     Args = @("-3") },
    @{ Exe = "python"; Args = @() }
  )
  foreach ($cand in $candidates) {
    if (-not (Get-Command $cand.Exe -ErrorAction SilentlyContinue)) { continue }
    $candArgs = $cand.Args
    try {
      $ver = & $cand.Exe @candArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
      if ($LASTEXITCODE -eq 0 -and $ver -and [version]"$ver".Trim() -ge [version]"3.10") {
        return @{ Exe = $cand.Exe; Args = $candArgs; Version = "$ver".Trim() }
      }
    } catch { }
  }
  return $null
}

Write-Host ""
Write-Host "  velvet." -ForegroundColor Yellow
Write-Host "  Your own private music player. Everything stays on this computer." -ForegroundColor Gray

# 1. Python
Step "Python"
$py = Find-Python
if (-not $py) {
  Bad "Python 3.10 or newer isn't installed."
  if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Install Python 3.12 now with winget?")) {
    winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $py = Find-Python
  }
  if (-not $py) {
    Note "Install Python from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'),"
    Note "then double-click Install-Velvet.bat again."
    exit 1
  }
}
Ok ("Python " + $py.Version)

# 2. ffmpeg (needed for downloads; streaming works without it)
Step "ffmpeg (for downloading songs)"
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
  Ok "ffmpeg found"
} else {
  Note "ffmpeg isn't installed. Velvet plays music without it, but needs it to save downloads."
  if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Install ffmpeg now with winget?")) {
    winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Ok "ffmpeg installed" }
    else { Note "ffmpeg was installed; it will be found after you open a new window." }
  } else {
    Note "Skipped. You can install it later with:  winget install Gyan.FFmpeg"
  }
}

# 3. Velvet's own Python environment and packages
Step "Velvet's packages"
$venvPy = Join-Path $Root "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  Note "Creating a private Python environment in the Velvet folder..."
  $pyArgs = $py.Args
  & $py.Exe @pyArgs -m venv venv
  if ($LASTEXITCODE -ne 0) { Bad "Couldn't create the environment (see above)."; exit 1 }
}
Note "Installing packages (the first time takes a minute or two)..."
& $venvPy -m pip install --upgrade --quiet pip
& $venvPy -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) { Bad "Installing packages failed (see above). Check your internet connection and run the installer again."; exit 1 }
Ok "Packages installed"

# 4. The "velvet" command
Step "The 'velvet' command"
& (Join-Path $PSScriptRoot "install-velvet-command.ps1")

# 5. Shortcuts
Step "Shortcuts"
try {
  $shell = New-Object -ComObject WScript.Shell
  $targets = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Velvet.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Velvet.lnk")
  )
  foreach ($lnkPath in $targets) {
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath = Join-Path $Root "Start-Velvet.bat"
    $lnk.WorkingDirectory = $Root
    $lnk.WindowStyle = 7          # start minimised
    $lnk.Description = "Velvet music player"
    $edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
    if (Test-Path $edge) { $lnk.IconLocation = "$edge,0" }
    $lnk.Save()
  }
  Ok "Added 'Velvet' to your desktop and Start menu"
} catch {
  Note "Couldn't create shortcuts ($($_.Exception.Message)). Start Velvet with Start-Velvet.bat instead."
}

Step "Done"
Ok "Start Velvet from the desktop shortcut, or type 'velvet' in a new terminal window."
Note "Your music library is saved in your user folder, and downloads go to Music\Velvet."
if (Ask "Start Velvet now?") { Start-Process (Join-Path $Root "Start-Velvet.bat") -WindowStyle Minimized }
