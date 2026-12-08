@echo off
rem ---------------------------------------------------------------------------
rem  Start Help Me AI.
rem  Double-click this file. The first time, it sets everything up (a few
rem  minutes); after that the app opens in a couple of seconds, with no
rem  console window. If something goes wrong, see %APPDATA%\HelpMeAI\logs.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo First run: setting up Help Me AI. This takes a few minutes...
    where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo Could not create the Python environment. Install Python 3.11 or newer
        echo from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -e .
    if errorlevel 1 (
        echo.
        echo Installing Help Me AI failed. See the messages above.
        pause
        exit /b 1
    )
    echo.
    echo Setup done. Next time this window won't appear.
    echo To use Ask and task suggestions, run "Sign in to Claude.bat" once.
    timeout /t 5 >nul
)

start "" ".venv\Scripts\pythonw.exe" -m helpmeai
endlocal
