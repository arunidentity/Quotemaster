@echo off
setlocal
set "QMPY="
for /f "usebackq delims=" %%P in (`powershell.exe -NoProfile -NonInteractive -Command "$p=Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1; if ($p) { $exe=Join-Path $p.InstallLocation 'dependencies\python\python.exe'; if (Test-Path -LiteralPath $exe) { $exe } }"`) do set "QMPY=%%P"
if defined QMPY (
  "%QMPY%" "%~dp0quotemaster.py" %*
) else (
  py -3 "%~dp0quotemaster.py" %*
)
if errorlevel 1 (
  echo QuoteMaster could not start. Install Python 3.10 or later for Windows with Tcl/Tk, then retry.
  if "%~1"=="" pause
  exit /b 1
)


