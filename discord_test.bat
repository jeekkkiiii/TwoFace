@echo off
REM Discord call test: joins your voice channel as a bot and shows who's talking and what they said.
REM Run start.bat at least once first (it sets up TwoFace's Python). See discord_test.py for how to make the bot.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run start.bat once first: it sets up the Python this test uses.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" discord_test.py %*
pause
