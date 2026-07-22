#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$APP_DIR/.neon-harbor.pid"
LOG_FILE="$APP_DIR/neon-harbor.log"
PORT="${PORT:-8787}"
URL="http://127.0.0.1:$PORT"

stop_existing() {
  if [[ ! -f "$PID_FILE" ]]; then
    return
  fi

  local old_pid
  old_pid="$(<"$PID_FILE")"
  if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
    local command_line
    command_line="$(ps -p "$old_pid" -o args= 2>/dev/null || true)"
    if [[ "$command_line" == *"server.py"* ]]; then
      echo "Stopping existing Neon Harbor server (PID $old_pid)..."
      kill "$old_pid"
      for _ in {1..30}; do
        kill -0 "$old_pid" 2>/dev/null || break
        sleep 0.1
      done
    fi
  fi
  rm -f -- "$PID_FILE"
}

open_browser() {
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 &
  elif command -v gio >/dev/null 2>&1; then
    gio open "$URL" >/dev/null 2>&1 &
  else
    echo "Open $URL in your browser."
  fi
}

stop_existing

echo "Starting Neon Harbor on $URL..."
cd "$APP_DIR"
PORT="$PORT" nohup python3 server.py >>"$LOG_FILE" 2>&1 &
server_pid=$!
echo "$server_pid" >"$PID_FILE"

for _ in {1..40}; do
  if curl --silent --fail --output /dev/null "$URL/"; then
    echo "Neon Harbor is running (PID $server_pid)."
    echo "Log: $LOG_FILE"
    open_browser
    exit 0
  fi
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo "Server failed to start. Check $LOG_FILE" >&2
    rm -f -- "$PID_FILE"
    exit 1
  fi
  sleep 0.25
done

echo "Server did not become ready. Check $LOG_FILE" >&2
kill "$server_pid" 2>/dev/null || true
rm -f -- "$PID_FILE"
exit 1
