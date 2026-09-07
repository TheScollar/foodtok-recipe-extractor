#!/usr/bin/env bash
# macOS equivalent of stop-server.bat.
echo "Stopping FoodTok Recipe Extractor backend (port 5000)..."

PID=$(lsof -ti tcp:5000)

if [ -n "$PID" ]; then
    kill -9 $PID
    echo "Stopped."
else
    echo "Nothing was listening on port 5000 - backend was not running."
fi
