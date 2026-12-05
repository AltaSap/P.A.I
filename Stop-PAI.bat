@echo off
setlocal
cd /d "%~dp0"
if not exist "pai-server.pid" (
  echo No P.A.I. server pid file was found.
  pause
  exit /b 0
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$id=Get-Content -LiteralPath '%~dp0pai-server.pid' -ErrorAction SilentlyContinue; $p=Get-CimInstance Win32_Process -Filter ('ProcessId = ' + $id) -ErrorAction SilentlyContinue; if($p -and $p.CommandLine -like '*uvicorn*main:app*' -and $p.ExecutablePath -like '%~dp0.venv*'){Stop-Process -Id ([int]$id) -Force; Write-Output 'P.A.I. server stopped.'} else {Write-Output 'The saved P.A.I. server process is not running.'}; Remove-Item -LiteralPath '%~dp0pai-server.pid' -Force -ErrorAction SilentlyContinue"
pause
