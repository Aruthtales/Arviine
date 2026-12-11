"""Audit logger for Arviine, writes to ~/.local/state/arviine/actions.log with size rotation and 0600 permissions."""

import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


class AuditLogger:
    def __init__(
        self,
        log_path: Optional[Path] = None,
        max_bytes: int = 5 * 1024 * 1024,  # 5 MB
        backup_count: int = 3,
    ):
        if log_path is None:
            state_dir = Path(os.environ.get("HOME", "/home/aruthtale")) / ".local" / "state" / "arviine"
            state_dir.mkdir(parents=True, exist_ok=True)
            self.log_path = state_dir / "actions.log"
        else:
            self.log_path = Path(log_path)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self._ensure_permissions()

    def _ensure_permissions(self) -> None:
        """Pastikan file log dibuat dengan permission 0600 (Sesuai 8.7)."""
        if self.log_path.exists():
            try:
                os.chmod(self.log_path, 0o600)
            except Exception:
                pass

    def _rotate_if_needed(self) -> None:
        """Rotasi file log jika melebihi max_bytes."""
        if not self.log_path.exists():
            return

        try:
            if self.log_path.stat().st_size < self.max_bytes:
                return

            # Geser file lama: actions.log.2 -> actions.log.3, actions.log.1 -> actions.log.2
            for i in range(self.backup_count - 1, 0, -1):
                sfn = Path(f"{self.log_path}.{i}")
                dfn = Path(f"{self.log_path}.{i + 1}")
                if sfn.exists():
                    if dfn.exists():
                        dfn.unlink()
                    sfn.rename(dfn)

            # Geser file utama: actions.log -> actions.log.1
            dfn = Path(f"{self.log_path}.1")
            if dfn.exists():
                dfn.unlink()
            self.log_path.rename(dfn)
        except Exception as e:
            print(f"[Audit] Gagal rotasi log: {e}")

    def log(self, event_type: str, data: Dict[str, Any]) -> None:
        """Tulis satu baris NDJSON ke actions.log dan flush segera."""
        self._rotate_if_needed()

        record = {
            "timestamp": datetime.datetime.now().isoformat(),
            "event": event_type,
            **data,
        }
        try:
            # Buka dengan mode append; jika baru dibuat pastikan 0600
            file_exists = self.log_path.exists()
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()

            if not file_exists:
                self._ensure_permissions()
        except Exception as e:
            print(f"[Audit] Gagal menulis log: {e}")
