#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "============================================================"
echo "  Audience Blur Compositor - macOS Installer"
echo "============================================================"
echo ""

# 1. Check Python 3
PYTHON_BIN=""
for cand in python3.12 python3.11 python3.13 python3; do
    if command -v "$cand" >/dev/null 2>&1; then
        PYTHON_BIN="$cand"
        break
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "[ERROR] Python 3 not found!"
    echo "Install via Homebrew: brew install python@3.12"
    exit 1
fi
echo "[OK] Found $($PYTHON_BIN --version)"

# 2. Check FFmpeg (install via Homebrew if missing)
if [ -f "bin/ffmpeg" ]; then
    echo "[OK] Found bundled bin/ffmpeg"
elif command -v ffmpeg >/dev/null 2>&1 || [ -f "/opt/homebrew/bin/ffmpeg" ] || [ -f "/usr/local/bin/ffmpeg" ]; then
    echo "[OK] Found FFmpeg"
else
    echo "[INFO] FFmpeg not found. Attempting to install via Homebrew..."
    if command -v brew >/dev/null 2>&1; then
        brew install ffmpeg
    else
        echo "[WARN] Homebrew not found. Please install FFmpeg: https://brew.sh -> brew install ffmpeg"
    fi
fi

# 3. Create virtual environment
if [ ! -f ".venv/bin/python" ]; then
    echo ""
    echo "[1/3] Creating virtual environment (.venv)..."
    "$PYTHON_BIN" -m venv .venv
else
    echo "[1/3] Using existing .venv"
fi

echo ""
echo "[2/3] Installing UI + SAM 2.1 AI packages..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[ai]"

echo ""
echo "[3/3] Installing PyTorch (with Apple Metal MPS acceleration on Apple Silicon)..."
.venv/bin/python -m pip install torch torchvision

chmod +x start_mac.sh

echo ""
echo "============================================================"
echo "  Installation Complete!"
echo "  Run ./start_mac.sh to launch Audience Blur Compositor."
echo "============================================================"
