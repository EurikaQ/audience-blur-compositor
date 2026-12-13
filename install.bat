@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   Audience Blur Compositor - One-Click Installer
echo ============================================================
echo.

REM 1. Find a real Python 3.10 - 3.13 executable (avoid WindowsApps stub and unsupported 3.14+)
set "PY_CMD="
call :try_py py -3.12
call :try_py py -3.11
call :try_py py -3.13
call :try_py python
call :try_py py -3

if "!PY_CMD!"=="" (
    echo [ERROR] Python 3.10 - 3.13 not found!
    echo Please install Python 3.12 from https://www.python.org/downloads/
    echo Make sure to check "Add python.exe to PATH" during installation.
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('!PY_CMD! --version 2^>^&1') do echo [OK] Found %%v

REM 2. Create virtual environment
if exist ".venv\Scripts\python.exe" (
    echo [1/4] Using existing .venv
    goto :venv_ready
)

echo.
echo [1/4] Creating virtual environment .venv...
!PY_CMD! -m venv .venv
if !errorlevel! neq 0 (
    echo [ERROR] Failed to create .venv.
    pause
    exit /b 1
)

:venv_ready
echo.
echo [2/4] Upgrading pip and installing PyTorch...
".venv\Scripts\python.exe" -m pip install --upgrade pip

where nvidia-smi >nul 2>&1
if !errorlevel!==0 goto :install_cuda_torch

echo [INFO] No NVIDIA GPU detected. Installing CPU version of PyTorch...
".venv\Scripts\python.exe" -m pip install --upgrade torch torchvision
goto :check_torch_err

:install_cuda_torch
for /f "tokens=*" %%g in ('nvidia-smi --query-gpu=name --format=csv^,noheader 2^>nul') do echo [OK] NVIDIA GPU detected: %%g
echo Installing PyTorch with CUDA 12.6 acceleration...
".venv\Scripts\python.exe" -m pip install --upgrade torch torchvision --index-url https://download.pytorch.org/whl/cu126

:check_torch_err
if !errorlevel! neq 0 (
    echo [ERROR] Failed to install PyTorch.
    pause
    exit /b 1
)

REM 3. Install UI and SAM 2.1 AI packages
echo.
echo [3/4] Installing PySide6 UI and SAM 2.1 packages...
".venv\Scripts\python.exe" -m pip install -e ".[ai]"
if !errorlevel! neq 0 (
    echo [ERROR] Failed to install core packages.
    pause
    exit /b 1
)

REM 4. Check FFmpeg
echo.
echo [4/4] Checking FFmpeg...
if exist "bin\ffmpeg.exe" (
    echo [OK] Found bundled bin\ffmpeg.exe
    goto :done
)
if exist "ffmpeg.exe" (
    echo [OK] Found local ffmpeg.exe in project folder
    goto :done
)
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe" (
    echo [OK] Found WinGet FFmpeg.
    goto :done
)
where ffmpeg >nul 2>&1
if !errorlevel!==0 (
    echo [OK] Found FFmpeg in system PATH.
    goto :done
)

echo [WARN] FFmpeg not found in bin\ or system PATH.
where winget >nul 2>&1
if !errorlevel!==0 (
    echo Installing FFmpeg 7.1.1 via winget for widest NVIDIA driver compatibility...
    winget install --id Gyan.FFmpeg --version 7.1.1 -e --accept-source-agreements --accept-package-agreements
    if !errorlevel! neq 0 (
        echo Falling back to latest Gyan.FFmpeg...
        winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    )
) else (
    echo Please download FFmpeg 7.1.1 and place ffmpeg.exe and ffprobe.exe into the "bin" folder.
)

:done
echo.
echo ============================================================
echo   Installation Complete!
echo   Double-click "start.bat" to launch Audience Blur Compositor.
echo ============================================================
echo.
pause
exit /b 0

:try_py
if not "!PY_CMD!"=="" exit /b 0
%* -c "import sys; v=sys.version_info; raise SystemExit(0 if (3,10) <= v[:2] <= (3,13) else 1)" >nul 2>&1
if !errorlevel!==0 set "PY_CMD=%*"
exit /b 0
