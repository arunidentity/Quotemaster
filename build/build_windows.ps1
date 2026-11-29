# Local Windows build: tests -> PyInstaller -> (optional) Inno Setup -> checksums.  Run from the project root in PowerShell.
# Prereqs: 64-bit Python 3.12 (with tcl/tk), Inno Setup 6.3+ (iscc on PATH) for the installer step.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot; Set-Location $root
$ver = (Get-Content VERSION).Trim()
New-Item -ItemType Directory -Force logs | Out-Null
python -m pip install -r requirements-build.txt 2>&1 | Tee-Object logs\pip.log
python packaging\make_icon.py
python -W ignore -m unittest discover -s tests -t . 2>&1 | Tee-Object logs\unittest.log
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed - not building." }
pyinstaller packaging\quotemaster.spec --noconfirm --clean 2>&1 | Tee-Object logs\pyinstaller.log
$env:QUOTEMASTER_HOME = Join-Path $env:TEMP "qm-smoke-home"
& dist\QuoteMaster\QuoteMasterCLI.exe --smoke logs\smoke_frozen.txt; Get-Content logs\smoke_frozen.txt
if ($LASTEXITCODE -ne 0) { throw "Frozen smoke test failed." }
Start-Process dist\QuoteMaster\QuoteMaster.exe -ArgumentList "--gui-smoke","logs\gui_smoke.txt" -Wait
Get-Content logs\gui_smoke.txt
if (Get-Command iscc -ErrorAction SilentlyContinue) {
  iscc packaging\QuoteMaster.iss 2>&1 | Tee-Object logs\iscc.log
  Get-FileHash "dist-installer\QuoteMaster_Setup_${ver}_x64.exe" -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  QuoteMaster_Setup_${ver}_x64.exe" } | Set-Content dist-installer\SHA256SUMS.txt
} else { Write-Warning "iscc not found: installer NOT built. Install Inno Setup 6.3+." }
