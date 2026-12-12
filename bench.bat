@echo off
REM Double-click to compare speech-to-text models on your own voice and PC (see README: "Which speech-to-text
REM model suits my PC?"). Records you for a minute the first time; reuses that recording after.
REM   bench.bat --record              record a new minute
REM   bench.bat --models small,cohere compare only these (Whisper model names, cohere, fluid, qwen3, phonon)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo TwoFace isn't set up yet: double-click start.bat once first, then run this again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m twoface.bench %*
pause
