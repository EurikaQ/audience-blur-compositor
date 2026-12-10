#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ -f ".venv/bin/python" ]; then
    exec ".venv/bin/python" run.py
fi

echo "============================================================"
echo "  Virtual environment (.venv) not found!"
echo "  Please run ./install_mac.sh first to set up the app."
echo "============================================================"
exit 1
