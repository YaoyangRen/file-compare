@echo off
cd /d "%~dp0"
if exist "dist\FileCompare-1.3.1.exe" (
  start "" "dist\FileCompare-1.3.1.exe"
) else if exist "dist\FileCompare-1.3.0.exe" (
  start "" "dist\FileCompare-1.3.0.exe"
) else if exist "dist\FileCompare-1.2.1.exe" (
  start "" "dist\FileCompare-1.2.1.exe"
) else if exist "dist\FileCompare-1.2.0.exe" (
  start "" "dist\FileCompare-1.2.0.exe"
) else if exist "dist\FileCompare-1.1.1.exe" (
  start "" "dist\FileCompare-1.1.1.exe"
) else if exist "dist\FileCompare-1.1.0.exe" (
  start "" "dist\FileCompare-1.1.0.exe"
) else if exist "dist\FileCompare.exe" (
  start "" "dist\FileCompare.exe"
) else if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "main.py"
) else (
  python main.py
  pause
)
