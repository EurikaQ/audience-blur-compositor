#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ -f ".venv/bin/python" ]; then
    exec ".venv/bin/python" run.py
else
    exec python3 run.py
fi
