@echo off
rem ---------------------------------------------------------------------------
rem  Sign in to Claude, once, so Help Me AI can use your Claude subscription.
rem  It opens your browser to sign in with your Claude account. Usage counts
rem  against your Claude plan, like using Claude Code yourself.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Please run "Start Help Me AI.bat" once first, so the app gets installed.
    pause
    exit /b 1
)

for /f "delims=" %%i in ('".venv\Scripts\python.exe" -c "from helpmeai.assistant.subscription import bundled_cli_path; print(bundled_cli_path() or '')"') do set "CLAUDE=%%i"
if "%CLAUDE%"=="" (
    echo Couldn't find Claude Code inside Help Me AI. Run this in this folder and try again:
    echo     .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)

echo Signing in to Claude with your Claude subscription...
echo A browser window will open. Sign in, then come back here.
echo.
"%CLAUDE%" auth login --claudeai
echo.
"%CLAUDE%" auth status --text
echo.
echo If it says you're logged in, you're done. You can close this window.
pause
endlocal
