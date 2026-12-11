#!/usr/bin/env bash
# Launcher Arviine untuk desktop entry: memastikan Core hidup lalu menjalankan UI.
set -euo pipefail

PROJECT_DIR="/home/aruthtale/Projects/ARPROJECT/Arviine"
RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/arviine"
SOCKET_PATH="$RUNTIME_DIR/core.sock"
MODE="${1:-main}"

# Cek apakah socket Core bisa dihubungi.
# Return 0 bila hidup, 1 bila belum/basi.
core_is_alive() {
    python3 -c 'import socket, sys; s=socket.socket(socket.AF_UNIX); s.settimeout(0.5); s.connect(sys.argv[1]); s.close()' "$SOCKET_PATH" 2>/dev/null
}

# Pastikan Core berjalan; mulai proses baru bila socket tidak aktif.
ensure_core() {
    if core_is_alive; then
        return
    fi
    mkdir -p "$RUNTIME_DIR"
    chmod 700 "$RUNTIME_DIR"
    nohup "$PROJECT_DIR/.venv/bin/python" -m arviine.core \
        > /tmp/opencode/arviine-core.log 2>&1 &
    for _ in $(seq 1 30); do
        if core_is_alive; then
            return
        fi
        sleep 0.2
    done
    echo "Gagal menjalankan Arviine Core; lihat /tmp/opencode/arviine-core.log" >&2
    exit 1
}

ensure_core

case "$MODE" in
    main)
        # `pnpm tauri build` menimpa target/release/app dengan binary production.
        # Guard: binary harus lebih baru dari marker bundle terakhir.
        BUNDLE_MARKER="$PROJECT_DIR/app/src-tauri/target/release/bundle/deb/Arviine_0.1.0_amd64.deb"
        APP_BIN="$PROJECT_DIR/app/src-tauri/target/release/app"
        if [ -x "$APP_BIN" ] && [ -f "$BUNDLE_MARKER" ] &&
           [ "$APP_BIN" -nt "$BUNDLE_MARKER" ]; then
            exec "$APP_BIN"
        fi
        cd "$PROJECT_DIR/app"
        exec pnpm tauri dev
        ;;
    floating)
        exec /usr/bin/qs -p "$PROJECT_DIR/ui"
        ;;
    *)
        echo "Mode tidak dikenal: $MODE (pilih main atau floating)" >&2
        exit 1
        ;;
esac
