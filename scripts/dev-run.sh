#!/usr/bin/env bash
set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$PROJECT_DIR/src:${PYTHONPATH}"

RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/arviine"
mkdir -p "$RUNTIME_DIR"
chmod 700 "$RUNTIME_DIR"
SOCKET_PATH="$RUNTIME_DIR/core.sock"

cleanup() {
    echo ""
    echo "[dev-run] Mematikan Arviine Core dan Quickshell..."
    if [ -n "$CORE_PID" ] && kill -0 "$CORE_PID" 2>/dev/null; then
        kill "$CORE_PID" 2>/dev/null || true
    fi
    if [ -n "$QS_PID" ] && kill -0 "$QS_PID" 2>/dev/null; then
        kill "$QS_PID" 2>/dev/null || true
    fi
    wait 2>/dev/null || true
    echo "[dev-run] Selesai."
}

trap cleanup EXIT INT TERM

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

echo "[dev-run] 1. Menjalankan Arviine Core..."
"$PYTHON_BIN" -m arviine.core &
CORE_PID=$!

echo "[dev-run] Menunggu socket Core siap di $SOCKET_PATH..."
for i in {1..30}; do
    if [ -S "$SOCKET_PATH" ]; then
        break
    fi
    sleep 0.1
done

if [ ! -S "$SOCKET_PATH" ]; then
    echo "[dev-run] Error: Socket Core tidak terbentuk dalam 3 detik."
    exit 1
fi
echo "[dev-run] Socket Core siap."

echo "[dev-run] 2. Menjalankan Quickshell UI..."
qs -p "$PROJECT_DIR/ui" &
QS_PID=$!

# Tunggu salah satu proses selesai
wait -n "$CORE_PID" "$QS_PID"
