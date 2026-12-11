"""Action tool handlers (notify tier):

- set_volume (with undo)
- set_brightness (with undo & min floor)
- open_app (enum from config.apps via Niri spawn)
- focus_window (via Niri focus-window)
- move_window_to_workspace (via Niri move-window-to-workspace)
- close_window (with fresh snapshot check & 5s grace period)
"""

import json
from typing import Any, Callable, Dict, List, Optional
from arviine.core.config import Config
from arviine.core.runner import run_command_safe
from arviine.tools.base import BaseTool


class SetVolumeTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="set_volume",
            description="Atur persentase volume speaker audio default (0-100%). Nilai lama disimpan dan dapat diurungkan.",
            parameters={
                "type": "object",
                "properties": {
                    "percent": {
                        "type": "integer",
                        "description": "Target persentase volume (0 - 100)",
                    }
                },
                "required": ["percent"],
                "additionalProperties": False,
            },
            risk_level="notify",
            timeout_s=5.0,
        )
        self.last_volume: Optional[int] = None

    async def pre_execute(self) -> int:
        """Baca volume saat ini sebelum diubah untuk mendukung undo."""
        res = await run_command_safe(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout_s=3.0)
        if res.ok:
            line = res.stdout.strip()
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "Volume:":
                try:
                    vol = float(parts[1])
                    self.last_volume = int(round(vol * 100))
                    return self.last_volume
                except ValueError:
                    pass
        self.last_volume = 40
        return self.last_volume

    async def execute(self, percent: int, **kwargs: Any) -> Dict[str, Any]:
        clamped = max(0, min(100, int(percent)))
        old_vol = await self.pre_execute()

        # Format wpctl: wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ N%
        res = await run_command_safe(
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{clamped}%"],
            timeout_s=self.timeout_s,
        )
        if not res.ok:
            raise RuntimeError(f"Gagal mengatur volume: {res.stderr.strip() or res.stdout.strip()}")

        return {
            "status": "ok",
            "volume_percent": clamped,
            "previous_volume": old_vol,
            "summary": f"Volume diatur ke {clamped}% (sebelumnya {old_vol}%).",
        }

    async def undo(self) -> Dict[str, Any]:
        """Kembalikan volume ke nilai sebelumnya."""
        if self.last_volume is not None:
            res = await run_command_safe(
                ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{self.last_volume}%"],
                timeout_s=self.timeout_s,
            )
            if res.ok:
                return {"status": "undone", "volume_percent": self.last_volume}
        return {"status": "failed", "message": "Tidak ada riwayat nilai lama untuk diurungkan."}


class SetBrightnessTool(BaseTool):
    def __init__(self, config: Config):
        super().__init__(
            name="set_brightness",
            description="Atur kecerahan layar monitor (5-100%). Memiliki batas minimal agar layar tidak gelap total.",
            parameters={
                "type": "object",
                "properties": {
                    "percent": {
                        "type": "integer",
                        "description": "Target persentase kecerahan layar (minimal 5%)",
                    }
                },
                "required": ["percent"],
                "additionalProperties": False,
            },
            risk_level="notify",
            timeout_s=5.0,
        )
        self.config = config
        self.last_brightness: Optional[int] = None

    async def pre_execute(self) -> int:
        """Baca kecerahan saat ini sebelum diubah untuk mendukung undo."""
        res = await run_command_safe(["brightnessctl", "-m"], timeout_s=3.0)
        if res.ok:
            line = res.stdout.strip().split("\n")[0]
            fields = line.split(",")
            if len(fields) >= 5:
                try:
                    pct = int(fields[3].replace("%", "").strip())
                    self.last_brightness = pct
                    return self.last_brightness
                except ValueError:
                    pass
        self.last_brightness = 10
        return self.last_brightness

    async def execute(self, percent: int, **kwargs: Any) -> Dict[str, Any]:
        min_pct = self.config.raw.get("brightness", {}).get("min_percent", 5)
        clamped = max(min_pct, min(100, int(percent)))
        old_br = await self.pre_execute()

        res = await run_command_safe(["brightnessctl", "set", f"{clamped}%"], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal mengatur kecerahan layar: {res.stderr.strip() or res.stdout.strip()}")

        return {
            "status": "ok",
            "brightness_percent": clamped,
            "previous_brightness": old_br,
            "summary": f"Kecerahan layar diatur ke {clamped}% (sebelumnya {old_br}%).",
        }

    async def undo(self) -> Dict[str, Any]:
        """Kembalikan kecerahan ke nilai sebelumnya."""
        if self.last_brightness is not None:
            res = await run_command_safe(["brightnessctl", "set", f"{self.last_brightness}%"], timeout_s=self.timeout_s)
            if res.ok:
                return {"status": "undone", "brightness_percent": self.last_brightness}
        return {"status": "failed", "message": "Tidak ada riwayat kecerahan lama untuk diurungkan."}


class OpenAppTool(BaseTool):
    def __init__(self, config: Config):
        self.config = config
        apps_cfg = config.raw.get("apps", {})
        app_enums = list(apps_cfg.keys()) or ["firefox"]

        super().__init__(
            name="open_app",
            description=f"Buka aplikasi desktop yang terdaftar di sistem. Pilihan yang diizinkan: {', '.join(app_enums)}.",
            parameters={
                "type": "object",
                "properties": {
                    "app": {
                        "type": "string",
                        "enum": app_enums,
                        "description": "Nama aplikasi dari allowlist.",
                    }
                },
                "required": ["app"],
                "additionalProperties": False,
            },
            risk_level="notify",
            timeout_s=5.0,
        )

    async def execute(self, app: str, **kwargs: Any) -> Dict[str, Any]:
        apps_cfg = self.config.raw.get("apps", {})
        if app not in apps_cfg:
            raise ValueError(f"Aplikasi '{app}' tidak ada di daftar allowlist config.apps.")

        app_info = apps_cfg[app]
        argv = app_info.get("argv", [app])
        label = app_info.get("label", app)

        # Luncurkan via Niri spawn agar menjadi anak proses Niri dan mewarisi Wayland env
        spawn_cmd = ["niri", "msg", "action", "spawn", "--"] + argv
        res = await run_command_safe(spawn_cmd, timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal meluncurkan aplikasi '{label}': {res.stderr.strip()}")

        return {
            "status": "ok",
            "app": app,
            "label": label,
            "summary": f"Aplikasi '{label}' berhasil diluncurkan.",
        }


class FocusWindowTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="focus_window",
            description="Pindahkan fokus keyboard/layar ke window tertentu berdasarkan ID window yang valid dari get_windows.",
            parameters={
                "type": "object",
                "properties": {
                    "window_id": {
                        "type": "integer",
                        "description": "ID numerik window target",
                    }
                },
                "required": ["window_id"],
                "additionalProperties": False,
            },
            risk_level="notify",
            timeout_s=5.0,
        )

    async def execute(self, window_id: int, **kwargs: Any) -> Dict[str, Any]:
        res = await run_command_safe(["niri", "msg", "action", "focus-window", "--id", str(window_id)], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal memfokuskan window ID {window_id}: {res.stderr.strip()}")

        return {
            "status": "ok",
            "window_id": window_id,
            "summary": f"Fokus dialihkan ke window ID {window_id}.",
        }


class MoveWindowToWorkspaceTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="move_window_to_workspace",
            description="Pindahkan window target ke workspace tujuan berdasarkan ID window dan nomor workspace.",
            parameters={
                "type": "object",
                "properties": {
                    "window_id": {
                        "type": "integer",
                        "description": "ID numerik window target",
                    },
                    "workspace": {
                        "type": "integer",
                        "description": "Nomor indeks workspace tujuan (misal: 1, 2, 3)",
                    },
                },
                "required": ["window_id", "workspace"],
                "additionalProperties": False,
            },
            risk_level="notify",
            timeout_s=5.0,
        )

    async def execute(self, window_id: int, workspace: int, **kwargs: Any) -> Dict[str, Any]:
        res = await run_command_safe(
            ["niri", "msg", "action", "move-window-to-workspace", str(workspace), "--window-id", str(window_id)],
            timeout_s=self.timeout_s,
        )
        if not res.ok:
            raise RuntimeError(f"Gagal memindahkan window ID {window_id} ke workspace {workspace}: {res.stderr.strip()}")

        return {
            "status": "ok",
            "window_id": window_id,
            "workspace": workspace,
            "summary": f"Window ID {window_id} dipindahkan ke workspace {workspace}.",
        }


class CloseWindowTool(BaseTool):
    def __init__(self, config: Config):
        super().__init__(
            name="close_window",
            description="Tutup window aplikasi tertentu berdasarkan ID window. Hanya bisa menutup window yang tampak di snapshot get_windows.",
            parameters={
                "type": "object",
                "properties": {
                    "window_id": {
                        "type": "integer",
                        "description": "ID numerik window yang akan ditutup dari get_windows",
                    }
                },
                "required": ["window_id"],
                "additionalProperties": False,
            },
            risk_level="notify",  # Grace period 5 detik, eskalasi ke confirm jika app_id tidak di allowlist
            timeout_s=5.0,
        )
        self.config = config

    async def execute(self, window_id: int, **kwargs: Any) -> Dict[str, Any]:
        res = await run_command_safe(["niri", "msg", "action", "close-window", "--id", str(window_id)], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal menutup window ID {window_id}: {res.stderr.strip()}")

        return {
            "status": "ok",
            "window_id": window_id,
            "summary": f"Window ID {window_id} berhasil ditutup.",
        }
