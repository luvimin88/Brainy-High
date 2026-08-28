@echo off
REM Publishes the running Quiz App on a public URL using Cloudflare Tunnel.
REM Start the app first with start.bat, then run this in a second window.
cd /d "%~dp0"
set PORT=%1
if "%PORT%"=="" set PORT=8000
where cloudflared >nul 2>nul
if not %errorlevel%==0 (
  echo cloudflared not found. Download the Windows binary from:
  echo   https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
  pause
  goto :eof
)
echo Opening a public tunnel to http://localhost:%PORT% ...
cloudflared tunnel --url http://localhost:%PORT%
