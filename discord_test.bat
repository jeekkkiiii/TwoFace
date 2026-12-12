@echo off
REM Discord call test: joins your voice channel as a bot and shows who's talking and what they said.
REM Keep this file in the TwoFace folder, next to start.bat. See discord_test.py for how to make the bot.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Can't find TwoFace's Python in this folder:
    echo   %CD%
    echo Put discord_test.bat and discord_test.py in your TwoFace folder, next to start.bat, and run it from there.
    pause
    exit /b 1
)
if not exist "discord_test.py" (
    echo discord_test.py is missing: save it next to this file, in %CD%
    pause
    exit /b 1
)
".venv\Scripts\python.exe" discord_test.py %*
pause
