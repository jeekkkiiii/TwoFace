@echo off
REM Double-click to start TwoFace on Windows. It sets things up the first time, puts a TwoFace icon
REM on your desktop and opens the control panel in its own window. Use the desktop icon after that.
REM   start.bat --console   runs TwoFace in this window instead (also --demo, --list-mics, ...)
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
)

REM Install what TwoFace needs: the first time, and again whenever an update needs something new.
fc /b requirements.txt ".venv\requirements.txt" >nul 2>nul
if errorlevel 1 (
    echo Installing what TwoFace needs. This takes a few minutes...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Installing failed: see the messages above. Check your internet connection and run this again.
        pause
        exit /b 1
    )
    copy /y requirements.txt ".venv\requirements.txt" >nul
)

if "%~1"=="" (
    ".venv\Scripts\python.exe" -m twoface --make-shortcut
    start "" ".venv\Scripts\pythonw.exe" -m twoface --app
    exit /b 0
)

".venv\Scripts\python.exe" -m twoface %*
pause
