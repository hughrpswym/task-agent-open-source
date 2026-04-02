#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$SCRIPT_DIR/server.pid"

if [ -f "$PID_FILE" ]; then
  PID=$(cat "$PID_FILE")
  if kill -0 "$PID" 2>/dev/null; then
    kill "$PID" && echo "Task Dashboard stopped (PID $PID)."
  else
    echo "No running process found for PID $PID."
  fi
  rm -f "$PID_FILE"
else
  echo "No PID file found — server may not be running."
fi
