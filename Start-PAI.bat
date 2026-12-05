@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Creating the P.A.I. Python environment...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv "%~dp0.venv"
  ) else (
    where python >nul 2>nul
    if errorlevel 1 (
      echo Python 3.10 or newer is required. Install Python and run this file again.
      pause
      exit /b 1
    )
    python -m venv "%~dp0.venv"
  )
  if errorlevel 1 goto :failed
)

echo Preparing P.A.I. dependencies...
"%PYTHON%" -m pip install --quiet -r "%~dp0requirements.txt"
if errorlevel 1 goto :failed

if not defined PAI_PORT for /f "delims=" %%P in ('powershell -NoProfile -Command "$preferred=55323; if(-not (Get-NetTCPConnection -LocalPort $preferred -State Listen -ErrorAction SilentlyContinue)){$preferred} else {$l=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0); try{$l.Start(); $l.LocalEndpoint.Port} finally{$l.Stop()}}"') do set "PAI_PORT=%%P"
if not defined PAI_PORT set "PAI_PORT=55323"

set "PAI_MODE_FILE=%TEMP%\pai-payment-mode-%RANDOM%.txt"
"%PYTHON%" -c "from dotenv import dotenv_values; d=dotenv_values(r'%~dp0.env'); k=(d.get('STRIPE_SECRET_KEY') or ''); mode=(d.get('PAI_PAYMENT_MODE') or d.get('TRUSTPAY_PAYMENT_MODE') or '').lower(); print('stripe' if mode == 'stripe' and k.startswith('sk_test_') and 'replace_me' not in k.lower() else 'demo')" > "%PAI_MODE_FILE%"
if exist "%PAI_MODE_FILE%" set /p PAI_PAYMENT_MODE=<"%PAI_MODE_FILE%"
if exist "%PAI_MODE_FILE%" del "%PAI_MODE_FILE%"
if not defined PAI_PAYMENT_MODE set "PAI_PAYMENT_MODE=demo"

set "SERVER_LOG=%~dp0pai-server.log"
set "SERVER_ERROR_LOG=%~dp0pai-server-error.log"
echo Starting P.A.I. in %PAI_PAYMENT_MODE% mode on port %PAI_PORT%...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Start-Process -FilePath '%PYTHON%' -ArgumentList @('-m','uvicorn','main:app','--host','127.0.0.1','--port','%PAI_PORT%') -WorkingDirectory '%~dp0' -WindowStyle Hidden -PassThru -RedirectStandardOutput '%SERVER_LOG%' -RedirectStandardError '%SERVER_ERROR_LOG%'; Set-Content -LiteralPath '%~dp0pai-server.pid' -Value $p.Id"
if errorlevel 1 goto :failed

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ready=$false; for($i=0;$i -lt 40;$i++){try{$h=Invoke-RestMethod -Uri 'http://127.0.0.1:%PAI_PORT%/health' -TimeoutSec 1; if($h.status -eq 'ok'){$ready=$true;break}}catch{}; Start-Sleep -Milliseconds 400}; if(-not $ready){exit 1}"
if errorlevel 1 (
  echo P.A.I. did not start. See pai-server-error.log for details.
  if exist "%SERVER_ERROR_LOG%" type "%SERVER_ERROR_LOG%"
  pause
  exit /b 1
)

echo P.A.I. is running at http://127.0.0.1:%PAI_PORT%/
if not defined PAI_NO_BROWSER start "" "http://127.0.0.1:%PAI_PORT%/"
echo Keep this window open for the local demo. The server process is running in the background.
echo To stop it, close P.A.I. with Stop-PAI.bat.
pause
exit /b 0

:failed
echo P.A.I. could not start. Check the message above and your Python installation.
pause
exit /b 1
