@echo off
rem Puts a "Help Me AI" shortcut, with the app's icon, on your desktop.
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\Help Me AI.lnk');" ^
  "$s.TargetPath = '%~dp0Start Help Me AI.bat';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.IconLocation = '%~dp0src\helpmeai\assets\icon.ico';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Save()"
if errorlevel 1 (
    echo Couldn't create the shortcut.
) else (
    echo Done: "Help Me AI" is on your desktop.
)
pause
endlocal
