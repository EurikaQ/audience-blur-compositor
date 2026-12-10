@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" run.py
    exit /b 0
)

echo ============================================================
echo   Virtual environment (.venv) not found!
echo   Please double-click "install.bat" first to set up the app.
echo ============================================================
echo.
pause
exit /b 1
