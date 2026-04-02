#!/bin/bash
# Start the Task Dashboard server on http://localhost:7777
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$SCRIPT_DIR/server.pid"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Dashboard already running (PID $(cat "$PID_FILE")) → http://localhost:7777"
  exit 0
fi

nohup python3 "$SCRIPT_DIR/server.py" > "$SCRIPT_DIR/server.stdout.log" 2>&1 &
echo $! > "$PID_FILE"
echo "Task Dashboard started → http://localhost:7777  (PID $!)"
