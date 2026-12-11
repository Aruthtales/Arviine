"""Policy Gate for Arviine tool execution (S15, S16)."""

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from arviine.core.config import Config
from arviine.tools.base import BaseTool


@dataclass
class PolicyDecision:
    decision: str  # "auto" | "notice" | "require_approval" | "denied"
    final_risk: str  # "safe" | "notify" | "confirm"
    reason: str
    grace_s: float = 0.0
    undo_window_s: float = 0.0
    is_escalated: bool = False
    target_window_info: Optional[Dict[str, Any]] = None


class PolicyGate:
    def __init__(self, config: Config):
        self.config = config
        self._notify_timestamps: List[float] = []
        self._run_notify_counts: Dict[str, int] = {}

    def reset_run(self, run_id: str) -> None:
        if run_id in self._run_notify_counts:
            del self._run_notify_counts[run_id]

    def _cleanup_old_timestamps(self, now: float) -> None:
        cutoff = now - 60.0
        self._notify_timestamps = [t for t in self._notify_timestamps if t > cutoff]

    def evaluate(
        self,
        tool: BaseTool,
        args: Dict[str, Any],
        origin: str = "local",
        run_id: str = "",
        fresh_windows_snapshot: Optional[List[Dict[str, Any]]] = None,
        snapshot_time: Optional[float] = None,
    ) -> PolicyDecision:
        """Evaluasi izin eksekusi tool berdasarkan level risiko dan kendala S15 & S16."""
        now = time.time()
        self._cleanup_old_timestamps(now)

        # 1. Kendala keamanan: Di MVP hanya origin 'local' yang diizinkan
        if origin != "local":
            return PolicyDecision(
                decision="denied",
                final_risk=tool.risk_level,
                reason=f"Origin '{origin}' tidak diizinkan. Hanya 'local' yang diperbolehkan.",
            )

        # 2. Cek apakah ada tier_override di config (hanya boleh memperketat, notify -> confirm)
        risk = tool.risk_level
        override = self.config.policy.tier_override.get(tool.name)
        if override:
            if risk == "notify" and override == "confirm":
                risk = "confirm"

        if risk == "safe":
            return PolicyDecision(
                decision="auto",
                final_risk="safe",
                reason="Tool read-only aman diizinkan secara otomatis.",
            )

        # 3. Penanganan Tool Confirm Langsung (misal: write_file)
        if risk == "confirm":
            return PolicyDecision(
                decision="require_approval",
                final_risk="confirm",
                reason="Tool memerlukan persetujuan eksplisit (Approve) dari pengguna.",
            )

        # 4. Penanganan Tool Notify dengan Pagar (S15) & Eskalasi Otomatis (S16)
        if risk == "notify":
            # (a) Cek Batas Laju (S15.d)
            run_count = self._run_notify_counts.get(run_id, 0)
            max_per_run = self.config.policy.notify_max_per_run
            max_per_minute = self.config.policy.notify_max_per_minute

            if run_count >= max_per_run:
                return PolicyDecision(
                    decision="require_approval",
                    final_risk="confirm",
                    reason=f"Eskalasi ke confirm: batas panggilan notify per run ({max_per_run}) terlampaui.",
                    is_escalated=True,
                )

            if len(self._notify_timestamps) >= max_per_minute:
                return PolicyDecision(
                    decision="require_approval",
                    final_risk="confirm",
                    reason=f"Eskalasi ke confirm: batas panggilan notify per menit ({max_per_minute}) terlampaui.",
                    is_escalated=True,
                )

            # (b) Eskalasi Khusus close_window (S16)
            if tool.name == "close_window":
                target_id = args.get("window_id")
                max_age = self.config.policy.snapshot_max_age_s
                snapshot_fresh = (
                    snapshot_time is not None
                    and (now - snapshot_time) <= max_age
                    and fresh_windows_snapshot is not None
                )

                if not snapshot_fresh:
                    return PolicyDecision(
                        decision="require_approval",
                        final_risk="confirm",
                        reason="Eskalasi ke confirm: tidak didahului snapshot get_windows yang segar dalam run ini.",
                        is_escalated=True,
                    )

                # Cari target window di snapshot
                target_win = next((w for w in (fresh_windows_snapshot or []) if w.get("id") == target_id), None)
                if not target_win:
                    return PolicyDecision(
                        decision="require_approval",
                        final_risk="confirm",
                        reason=f"Eskalasi ke confirm: window ID {target_id} tidak ditemukan di snapshot sistem.",
                        is_escalated=True,
                    )

                app_id = target_win.get("app_id", "")
                auto_close_list = self.config.policy.auto_close_app_ids

                # Jika app_id tidak ada di allowlist (misal: terminal, editor kode, ide), eskalasi ke confirm!
                if app_id not in auto_close_list:
                    return PolicyDecision(
                        decision="require_approval",
                        final_risk="confirm",
                        reason=f"Eskalasi ke confirm: aplikasi '{app_id}' tidak ada di allowlist auto_close_app_ids.",
                        is_escalated=True,
                        target_window_info=target_win,
                    )

                # Jika ada di allowlist dan snapshot segar: tetap notify dengan grace 5s
                grace = self.config.policy.grace_s.get(tool.name, 5.0)
                return PolicyDecision(
                    decision="notice",
                    final_risk="notify",
                    reason=f"Penutupan window '{target_win.get('title')}' ({app_id}) dengan jeda batal {grace}s.",
                    grace_s=grace,
                    target_window_info=target_win,
                )

            # Tool notify standar (set_volume, set_brightness, open_app, focus_window, move_window)
            grace = self.config.policy.grace_s.get(tool.name, 0.0)
            undo = self.config.policy.undo_window_s if tool.name in ("set_volume", "set_brightness") else 0.0

            # Catat penggunaan notify
            self._notify_timestamps.append(now)
            self._run_notify_counts[run_id] = run_count + 1

            return PolicyDecision(
                decision="notice",
                final_risk="notify",
                reason=f"Aksi {tool.name} diumumkan sebelum dijalankan.",
                grace_s=grace,
                undo_window_s=undo,
            )

        return PolicyDecision(
            decision="require_approval",
            final_risk="confirm",
            reason="Kebijakan default meminta persetujuan.",
        )
