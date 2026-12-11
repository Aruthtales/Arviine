#!/usr/bin/env bash
set -euo pipefail

SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=== Memasang Arviine Systemd User Services ==="
mkdir -p "$SYSTEMD_USER_DIR"

cp "$REPO_DIR/systemd/arviine-core.service" "$SYSTEMD_USER_DIR/"
cp "$REPO_DIR/systemd/arviine-ui.service" "$SYSTEMD_USER_DIR/"

systemctl --user daemon-reload

echo "Service arviine-core dan arviine-ui berhasil disalin ke $SYSTEMD_USER_DIR."
echo "Untuk mengaktifkan auto-start saat login grafis Niri:"
echo "  systemctl --user add-wants niri.service arviine-core.service"
echo "  systemctl --user enable --now arviine-core.service"
echo "  systemctl --user enable --now arviine-ui.service"
