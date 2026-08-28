@echo off
REM Starts the Quiz App and opens it in your browser.
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
  python server.py %*
  goto :eof
)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 server.py %*
  goto :eof
)
echo Python 3.8 or newer is required.
echo Download it from https://www.python.org/downloads/ and tick "Add Python to PATH".
pause
