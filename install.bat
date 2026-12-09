@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   Audience Blur Compositor - One-Click Installer
echo ============================================================
echo.

:: 1. Check Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found!
    echo Please install Python 3.11 or 3.12 from https://www.python.org/downloads/
    echo (Make sure to check "Add python.exe to PATH" during installation)
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [OK] Found %%v

:: 2. Create virtual environment
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [1/4] Creating virtual environment (.venv)...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Using existing .venv
)

echo.
echo [2/4] Upgrading pip and installing UI + AI packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e ".[ai]"
if errorlevel 1 (
    echo [ERROR] Failed to install core packages.
    pause
    exit /b 1
)

:: 3. Detect NVIDIA GPU and install appropriate PyTorch build
echo.
echo [3/4] Checking GPU for PyTorch installation...
where nvidia-smi >nul 2>&1
if %errorlevel%==0 (
    for /f "tokens=*" %%g in ('nvidia-smi --query-gpu=name --format=csv,noheader 2^>nul') do echo [OK] NVIDIA GPU detected: %%g
    echo Installing PyTorch with CUDA 12.6 acceleration (approx. 2.6 GB)...
    ".venv\Scripts\python.exe" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
) else (
    echo [INFO] No NVIDIA GPU detected. Installing CPU version of PyTorch...
    ".venv\Scripts\python.exe" -m pip install torch torchvision
)

if errorlevel 1 (
    echo [ERROR] Failed to install PyTorch.
    pause
    exit /b 1
)

:: 4. Check FFmpeg
echo.
echo [4/4] Checking FFmpeg...
if exist "bin\ffmpeg.exe" (
    echo [OK] Found bundled bin\ffmpeg.exe
) else (
    where ffmpeg >nul 2>&1
    if !errorlevel!==0 (
        echo [OK] Found FFmpeg in system PATH.
    ) else (
        echo [WARN] FFmpeg not found in bin\ or system PATH.
        echo Attempting to install FFmpeg via winget...
        where winget >nul 2>&1
        if !errorlevel!==0 (
            winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
        ) else (
            echo Please download FFmpeg and place ffmpeg.exe + ffprobe.exe into the "bin" folder.
        )
    )
)

echo.
echo ============================================================
echo   Installation Complete!
echo   Double-click "start.bat" to launch Audience Blur Compositor.
echo ============================================================
echo.
pause
