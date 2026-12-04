@echo off
REM Double-click to start Fake Chat on Windows. It sets things up the first time, puts a Fake Chat icon
REM on your desktop and opens the control panel in its own window. Use the desktop icon after that.
REM   start.bat --console   runs Fake Chat in this window instead (also --demo, --list-mics, ...)
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist ".venv\Scripts\python.exe" (
    echo First run: setting things up. This takes a few minutes...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo.
        echo Couldn't find Python 3.11 or newer. Install it from https://www.python.org/downloads/
        echo and tick "Add python.exe to PATH" in the installer, then run this again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

if "%~1"=="" (
    ".venv\Scripts\python.exe" -m fakechat --make-shortcut
    start "" ".venv\Scripts\pythonw.exe" -m fakechat --app
    exit /b 0
)

".venv\Scripts\python.exe" -m fakechat %*
pause
