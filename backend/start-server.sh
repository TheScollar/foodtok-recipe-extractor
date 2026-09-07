#!/usr/bin/env bash
# macOS equivalent of start-server.bat.
set -e
cd "$(dirname "$0")"

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "WARNING: ffmpeg was not found on PATH. Video downloads will fail."
    echo "If you just installed it (e.g. via 'brew install ffmpeg'), open a fresh terminal."
    echo
fi

if [ ! -f ".venv/bin/activate" ]; then
    echo "ERROR: .venv not found. Run this first:"
    echo "  python3 -m venv .venv"
    echo "  source .venv/bin/activate"
    echo "  pip install -r requirements.txt"
    exit 1
fi

source .venv/bin/activate

python -m app.first_run_setup

echo "Starting FoodTok Recipe Extractor backend on http://127.0.0.1:5000"
echo "Press Ctrl+C to stop, or run stop-server.sh from another terminal."
echo

uvicorn app.main:app --host 127.0.0.1 --port 5000
