"""Safe system inspect tools (read-only):

- get_time
- get_volume
- get_brightness
- get_windows
- get_workspaces
"""

import datetime
import json
from typing import Any, Dict, List, Optional
from arviine.core.config import Config
from arviine.core.runner import run_command_safe
from arviine.tools.base import BaseTool


class GetTimeTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="get_time",
            description="Dapatkan waktu dan tanggal sistem saat ini.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )

    async def execute(self, **kwargs: Any) -> Dict[str, Any]:
        now = datetime.datetime.now()
        return {
            "datetime": now.strftime("%Y-%m-%d %H:%M:%S"),
            "iso": now.isoformat(),
            "weekday": now.strftime("%A"),
        }


class GetVolumeTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="get_volume",
            description="Periksa volume audio speaker/sink default saat ini serta status mute.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )

    async def execute(self, **kwargs: Any) -> Dict[str, Any]:
        res = await run_command_safe(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal mengambil volume dari wpctl: {res.stderr.strip() or res.stdout.strip()}")

        # Contoh output: "Volume: 0.40" atau "Volume: 0.40 [MUTED]"
        line = res.stdout.strip()
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "Volume:":
            try:
                vol_float = float(parts[1])
                percent = int(round(vol_float * 100))
                muted = "[MUTED]" in line
                return {
                    "volume_percent": percent,
                    "muted": muted,
                    "raw": line,
                }
            except ValueError:
                pass
        return {"volume_percent": 0, "muted": False, "raw": line}


class GetBrightnessTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="get_brightness",
            description="Periksa persentase kecerahan layar monitor saat ini.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )

    async def execute(self, **kwargs: Any) -> Dict[str, Any]:
        # Gunakan format machine-readable brightnessctl -m
        res = await run_command_safe(["brightnessctl", "-m"], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal memeriksa kecerahan: {res.stderr.strip() or res.stdout.strip()}")

        # Format: device,class,current,percentage,max
        # Contoh: intel_backlight,backlight,2400,10%,24000
        line = res.stdout.strip().split("\n")[0]
        fields = line.split(",")
        if len(fields) >= 5:
            try:
                device = fields[0]
                curr = int(fields[2])
                pct_str = fields[3].replace("%", "").strip()
                percent = int(pct_str)
                max_val = int(fields[4])
                return {
                    "device": device,
                    "current": curr,
                    "max": max_val,
                    "percent": percent,
                }
            except ValueError:
                pass

        return {"percent": 0, "raw": line}


class GetWindowsTool(BaseTool):
    def __init__(self, config: Config):
        super().__init__(
            name="get_windows",
            description="Dapatkan daftar seluruh window aplikasi yang sedang terbuka di sesi Niri beserta window yang sedang aktif fokus.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )
        self.config = config

    async def execute(self, **kwargs: Any) -> List[Dict[str, Any]]:
        res = await run_command_safe(["niri", "msg", "--json", "windows"], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal mengambil daftar window dari Niri: {res.stderr.strip()}")

        try:
            raw_windows = json.loads(res.stdout)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Format JSON window dari Niri tidak valid: {e}")

        clean_windows = []
        max_chars = self.config.raw.get("privacy", {}).get("window_title_max_chars", 80)
        include_titles = self.config.raw.get("privacy", {}).get("include_window_titles", True)

        for w in raw_windows:
            title = w.get("title") or ""
            if not include_titles:
                title = "[Redacted]"
            elif len(title) > max_chars:
                title = title[:max_chars] + "..."

            clean_windows.append({
                "id": w.get("id"),
                "title": title,
                "app_id": w.get("app_id") or "unknown",
                "workspace_id": w.get("workspace_id"),
                "is_focused": bool(w.get("is_focused")),
            })

        return clean_windows


class GetWorkspacesTool(BaseTool):
    def __init__(self):
        super().__init__(
            name="get_workspaces",
            description="Dapatkan daftar seluruh workspace Niri dan status aktifnya.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )

    async def execute(self, **kwargs: Any) -> List[Dict[str, Any]]:
        res = await run_command_safe(["niri", "msg", "--json", "workspaces"], timeout_s=self.timeout_s)
        if not res.ok:
            raise RuntimeError(f"Gagal mengambil data workspaces dari Niri: {res.stderr.strip()}")

        try:
            raw_workspaces = json.loads(res.stdout)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Format JSON workspaces dari Niri tidak valid: {e}")

        workspaces = []
        for ws in raw_workspaces:
            workspaces.append({
                "id": ws.get("id"),
                "idx": ws.get("idx"),
                "name": ws.get("name"),
                "is_active": bool(ws.get("is_active")),
                "is_focused": bool(ws.get("is_focused")),
                "active_window_id": ws.get("active_window_id"),
            })

        return workspaces
