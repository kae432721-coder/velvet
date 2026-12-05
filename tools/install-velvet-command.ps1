<#
  One-time setup for the "velvet" command. Run from the Velvet folder:

      powershell -ExecutionPolicy Bypass -File tools\install-velvet-command.ps1

  It adds Velvet's bin folder to your user PATH, so "velvet" works in any new PowerShell or
  Command Prompt window. If your PowerShell profile already defines its own "velvet"
  (which would take priority), it shows you and offers to turn that one off, after making a backup.
  Undo with:  powershell -ExecutionPolicy Bypass -File tools\install-velvet-command.ps1 -Uninstall
#>
param([switch] $Uninstall)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Bin = Join-Path $Root "bin"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$parts = @($userPath -split ";" | Where-Object { $_ -and $_.Trim() })
$already = $parts | Where-Object { $_.TrimEnd("\") -ieq $Bin.TrimEnd("\") }

if ($Uninstall) {
  $kept = $parts | Where-Object { $_.TrimEnd("\") -ine $Bin.TrimEnd("\") }
  [Environment]::SetEnvironmentVariable("Path", ($kept -join ";"), "User")
  Write-Host "Removed $Bin from your PATH. Open a new terminal for it to take effect." -ForegroundColor Green
  exit 0
}

if ($already) {
  Write-Host "Velvet's bin folder is already on your PATH." -ForegroundColor Green
} else {
  [Environment]::SetEnvironmentVariable("Path", (($parts + $Bin) -join ";"), "User")
  Write-Host "Added $Bin to your PATH." -ForegroundColor Green
}

# A "velvet" function or alias in the PowerShell profile wins over velvet.cmd, so look for one.
$profiles = @($PROFILE.CurrentUserAllHosts, $PROFILE.CurrentUserCurrentHost) | Select-Object -Unique | Where-Object { Test-Path $_ }
foreach ($prof in $profiles) {
  $lines = Get-Content $prof
  $hits = @()
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^\s*(function\s+velvet\b|Set-Alias\s+(-Name\s+)?velvet\b|New-Alias\s+(-Name\s+)?velvet\b)') { $hits += $i }
  }
  if (-not $hits) { continue }
  Write-Host ""
  Write-Host "Your PowerShell profile already has its own 'velvet' command:" -ForegroundColor Yellow
  Write-Host "  $prof"
  foreach ($i in $hits) { Write-Host ("  line {0}: {1}" -f ($i + 1), $lines[$i].Trim()) }
  Write-Host "In PowerShell it would run instead of the new one."
  $answer = Read-Host "Turn the old one off so the new 'velvet' is used? A backup of your profile is made first. (y/n)"
  if ($answer -notmatch '^(y|yes)$') {
    Write-Host "Left your profile unchanged. The new command still works in Command Prompt, or in PowerShell as 'velvet.cmd'."
    continue
  }
  $backup = "$prof.before-velvet-$(Get-Date -Format yyyyMMdd-HHmmss).bak"
  Copy-Item $prof $backup
  # Rename the old definitions instead of deleting them: "velvet-old" keeps working if you still want it
  $new = for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($hits -contains $i) { $lines[$i] -replace '\bvelvet\b', 'velvet-old' } else { $lines[$i] }
  }
  Set-Content -Path $prof -Value $new -Encoding UTF8
  Write-Host "Done. Your old command is now called 'velvet-old'. Backup: $backup" -ForegroundColor Green
}

# Another velvet.bat / velvet.cmd / velvet.exe earlier on PATH would also win
$others = @(Get-Command velvet -All -CommandType Application -ErrorAction SilentlyContinue |
  Where-Object { (Split-Path -Parent $_.Source).TrimEnd("\") -ine $Bin.TrimEnd("\") })
if ($others) {
  Write-Host ""
  Write-Host "Other 'velvet' programs were found on your PATH:" -ForegroundColor Yellow
  $others | ForEach-Object { Write-Host "  $($_.Source)" }
  Write-Host "Rename or remove them if 'velvet' should run the one in this folder."
}

Write-Host ""
Write-Host "Open a NEW terminal window, then type:  velvet help" -ForegroundColor Cyan
