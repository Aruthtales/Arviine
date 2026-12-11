"""Tool Registry and Execution Manager for Arviine."""

import asyncio
import json
import time
from typing import Any, Dict, List, Optional, Tuple
from arviine.core.audit import AuditLogger
from arviine.core.config import Config
from arviine.tools.base import BaseTool
from arviine.tools.handlers.action import (
    CloseWindowTool,
    FocusWindowTool,
    MoveWindowToWorkspaceTool,
    OpenAppTool,
    SetBrightnessTool,
    SetVolumeTool,
)
from arviine.tools.handlers.files import ReadFileTool, WriteFileTool
from arviine.tools.handlers.memory_tools import ForgetTool, RecallTool, RememberTool
from arviine.tools.handlers.system import (
    GetBrightnessTool,
    GetTimeTool,
    GetVolumeTool,
    GetWindowsTool,
    GetWorkspacesTool,
)
from arviine.tools.policy import PolicyDecision, PolicyGate


class ToolRegistry:
    def __init__(self, config: Config, audit: Optional[AuditLogger] = None):
        self.config = config
        self.audit = audit or AuditLogger()
        self.policy_gate = PolicyGate(config)
        self._tools: Dict[str, BaseTool] = {}
        # Penyimpanan aksi yang bisa diurungkan: call_id -> (tool, expires_at)
        self._undo_store: Dict[str, Tuple[BaseTool, float]] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[BaseTool]:
        return self._tools.get(name)

    def is_enabled(self, name: str) -> bool:
        enabled_list = self.config.raw.get("tools", {}).get("enabled", [])
        if not enabled_list:
            return True
        return name in enabled_list

    def get_schemas(self, enabled_only: bool = True) -> List[Dict[str, Any]]:
        schemas = []
        for name, tool in self._tools.items():
            if enabled_only and not self.is_enabled(name):
                continue
            schemas.append(tool.to_openai_schema())
        return schemas

    def validate_args(self, tool: BaseTool, args: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        params = tool.parameters
        props = params.get("properties", {})
        required = params.get("required", [])

        PROXY_METADATA_KEYS = {"reason", "thought", "explanation"}

        if not params.get("additionalProperties", True):
            for k in args:
                if k not in props and k not in PROXY_METADATA_KEYS:
                    return False, f"Field '{k}' tidak diizinkan untuk tool '{tool.name}' (additionalProperties: False)."

        for req_field in required:
            if req_field not in args:
                return False, f"Field '{req_field}' wajib diisi untuk tool '{tool.name}'."

        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "object": dict,
            "array": list,
        }

        for k, v in args.items():
            if k in props:
                prop_info = props[k]
                expected_type = prop_info.get("type")
                if expected_type in type_map:
                    py_type = type_map[expected_type]
                    if expected_type == "integer" and isinstance(v, bool):
                        return False, f"Field '{k}' harus bertipe integer, bukan boolean."
                    if not isinstance(v, py_type):
                        return False, f"Field '{k}' harus bertipe {expected_type}, diterima {type(v).__name__}."

                # Cek enum jika ada
                if "enum" in prop_info and v not in prop_info["enum"]:
                    return False, f"Nilai '{v}' tidak ada di pilihan enum yang diizinkan: {prop_info['enum']}."

                # Cek range angka jika ada
                if "minimum" in prop_info and v < prop_info["minimum"]:
                    return False, f"Nilai '{k}' ({v}) kurang dari batas minimum ({prop_info['minimum']})."
                if "maximum" in prop_info and v > prop_info["maximum"]:
                    return False, f"Nilai '{k}' ({v}) melebihi batas maksimum ({prop_info['maximum']})."

        return True, None

    def make_summary(self, tool_name: str, args: Dict[str, Any], policy: PolicyDecision) -> str:
        """Buat ringkasan aksi manusiawi buatan Core (S6)."""
        if tool_name == "set_volume":
            tool = self.get("set_volume")
            prev = getattr(tool, "last_volume", None)
            target = args.get("percent")
            if prev is not None:
                return f"Volume output: {prev}% → {target}%."
            return f"Mengatur volume audio ke {target}%."
        elif tool_name == "set_brightness":
            tool = self.get("set_brightness")
            prev = getattr(tool, "last_brightness", None)
            target = args.get("percent")
            if prev is not None:
                return f"Kecerahan layar: {prev}% → {target}%."
            return f"Mengatur kecerahan layar ke {target}%."
        elif tool_name == "open_app":
            return f"Membuka aplikasi '{args.get('app')}'."
        elif tool_name == "focus_window":
            return f"Memfokuskan window ID {args.get('window_id')}."
        elif tool_name == "move_window_to_workspace":
            return f"Memindahkan window ID {args.get('window_id')} ke workspace {args.get('workspace')}."
        elif tool_name == "close_window":
            win_info = policy.target_window_info
            prefix = "Menutup window"
            if policy.is_escalated:
                prefix = "⚠️ [ESKALASI KE APPROVE] Menutup window"
            if win_info:
                return f"{prefix} '{win_info.get('title')}' ({win_info.get('app_id')}, ID {args.get('window_id')})."
            return f"{prefix} ID {args.get('window_id')}."
        elif tool_name == "write_file":
            tool = self.get("write_file")
            if isinstance(tool, WriteFileTool):
                info = tool.inspect_file(args.get("path", ""), args.get("content", ""), args.get("mode", "create"))
                return info["summary"]
            return f"Menulis file '{args.get('path')}'."
        elif tool_name == "remember":
            kind = args.get("kind", "fact")
            text = args.get("text", "")
            return f"Menyimpan ke memori ({kind}): \"{text}\"."
        elif tool_name == "forget":
            mem_id = args.get("memory_id")
            return f"Menghapus butir memori #{mem_id}."
        elif tool_name == "recall":
            return f"Mencari memori: '{args.get('query')}'."
        return f"Eksekusi tool {tool_name}."

    def register_undo(self, call_id: str, tool: BaseTool, undo_window_s: float) -> None:
        if hasattr(tool, "undo"):
            expires_at = time.time() + undo_window_s
            self._undo_store[call_id] = (tool, expires_at)

    async def execute_undo(self, call_id: str) -> Dict[str, Any]:
        """Eksekusi pembatalan aksi (undo) jika masih dalam jangka waktu undo_window_s."""
        now = time.time()
        if call_id not in self._undo_store:
            return {"ok": False, "error": "Aksi tidak ditemukan atau tidak mendukung undo."}

        tool, expires_at = self._undo_store[call_id]
        if now > expires_at:
            del self._undo_store[call_id]
            return {"ok": False, "error": "Waktu untuk mengurungkan aksi (undo window) telah habis."}

        try:
            undo_res = await getattr(tool, "undo")()
            del self._undo_store[call_id]
            self.audit.log("tool_undo", {"call_id": call_id, "tool": tool.name, "result": undo_res})
            return {"ok": True, "result": undo_res}
        except Exception as e:
            return {"ok": False, "error": f"Gagal mengurungkan aksi: {e}"}

    async def execute(
        self,
        tool_name: str,
        args: Dict[str, Any],
        origin: str = "local",
        call_id: str = "",
        run_id: str = "",
        pre_evaluated_policy: Optional[PolicyDecision] = None,
        fresh_windows_snapshot: Optional[List[Dict[str, Any]]] = None,
        snapshot_time: Optional[float] = None,
    ) -> Dict[str, Any]:
        start_time = time.time()
        tool = self.get(tool_name)

        if not tool or not self.is_enabled(tool_name):
            duration_ms = int((time.time() - start_time) * 1000)
            err_msg = f"Tool '{tool_name}' tidak terdaftar atau dinonaktifkan."
            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": "unknown",
                    "args": args,
                    "decision": "invalid",
                    "ok": False,
                    "duration_ms": duration_ms,
                    "output_summary": err_msg[:200],
                    "error_code": "tool_invalid_args",
                },
            )
            return {
                "ok": False,
                "error": err_msg,
                "error_code": "tool_invalid_args",
                "summary": err_msg,
            }

        valid, val_err = self.validate_args(tool, args)
        if not valid:
            duration_ms = int((time.time() - start_time) * 1000)
            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": tool.risk_level,
                    "args": args,
                    "decision": "invalid",
                    "ok": False,
                    "duration_ms": duration_ms,
                    "output_summary": (val_err or "")[:200],
                    "error_code": "tool_invalid_args",
                },
            )
            return {
                "ok": False,
                "error": f"Argumen tidak valid: {val_err}",
                "error_code": "tool_invalid_args",
                "summary": val_err,
            }

        policy = pre_evaluated_policy or self.policy_gate.evaluate(
            tool,
            args,
            origin=origin,
            run_id=run_id,
            fresh_windows_snapshot=fresh_windows_snapshot,
            snapshot_time=snapshot_time,
        )

        if policy.decision == "denied":
            duration_ms = int((time.time() - start_time) * 1000)
            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": policy.final_risk,
                    "args": args,
                    "decision": "denied",
                    "ok": False,
                    "duration_ms": duration_ms,
                    "output_summary": policy.reason[:200],
                    "error_code": "policy_denied",
                },
            )
            return {
                "ok": False,
                "error": policy.reason,
                "error_code": "policy_denied",
                "summary": policy.reason,
            }

        # Hanya teruskan parameter resmi skema ke handler
        props = tool.parameters.get("properties", {})
        exec_args = {k: v for k, v in args.items() if k in props}

        try:
            raw_result = await asyncio.wait_for(
                tool.execute(**exec_args),
                timeout=tool.timeout_s,
            )

            duration_ms = int((time.time() - start_time) * 1000)

            # Daftarkan undo jika didukung dan memiliki jendela undo
            if policy.undo_window_s > 0 and hasattr(tool, "undo"):
                self.register_undo(call_id, tool, policy.undo_window_s)

            limit_chars = self.config.raw.get("tools", {}).get("output_limit_chars", 4000)
            result_str = json.dumps(raw_result, ensure_ascii=False) if not isinstance(raw_result, str) else raw_result
            if len(result_str) > limit_chars:
                result_str = result_str[:limit_chars] + f"\n... [dipotong ke batas {limit_chars} karakter]"

            summary = self.make_summary(tool_name, args, policy)

            # Redaksi args di log (untuk write_file: jangan catat isi file, catat path + panjang + sha256)
            logged_args = dict(args)
            if tool_name == "write_file" and "content" in logged_args:
                content_val = str(logged_args.pop("content"))
                logged_args["content_bytes"] = len(content_val.encode("utf-8"))

            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": policy.final_risk,
                    "args": logged_args,
                    "decision": "escalated" if policy.is_escalated else policy.decision,
                    "ok": True,
                    "duration_ms": duration_ms,
                    "output_summary": summary[:200],
                },
            )

            return {
                "ok": True,
                "result": result_str,
                "structured": raw_result,
                "summary": summary,
            }

        except asyncio.TimeoutError:
            duration_ms = int((time.time() - start_time) * 1000)
            err_msg = f"Eksekusi tool '{tool_name}' timed out setelah {tool.timeout_s}s."
            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": policy.final_risk,
                    "args": args,
                    "decision": policy.decision,
                    "ok": False,
                    "duration_ms": duration_ms,
                    "output_summary": err_msg[:200],
                    "error_code": "tool_timeout",
                },
            )
            return {
                "ok": False,
                "error": err_msg,
                "error_code": "tool_timeout",
                "summary": err_msg,
            }
        except Exception as e:
            duration_ms = int((time.time() - start_time) * 1000)
            err_msg = f"Error saat menjalankan tool '{tool_name}': {e}"
            self.audit.log(
                "tool_execution",
                {
                    "run_id": run_id,
                    "call_id": call_id,
                    "origin": origin,
                    "tool": tool_name,
                    "risk": policy.final_risk,
                    "args": args,
                    "decision": policy.decision,
                    "ok": False,
                    "duration_ms": duration_ms,
                    "output_summary": err_msg[:200],
                    "error_code": "tool_failed",
                },
            )
            return {
                "ok": False,
                "error": err_msg,
                "error_code": "tool_failed",
                "summary": err_msg,
            }


def create_default_registry(
    config: Config,
    audit: Optional[AuditLogger] = None,
    memory_manager: Optional[Any] = None,
) -> ToolRegistry:
    """Buat registry dan daftarkan seluruh tools resmi Arviine Fase 3, 4, & 5."""
    reg = ToolRegistry(config, audit=audit)
    # Safe read-only tools
    reg.register(GetTimeTool())
    reg.register(GetVolumeTool())
    reg.register(GetBrightnessTool())
    reg.register(GetWindowsTool(config))
    reg.register(GetWorkspacesTool())
    reg.register(ReadFileTool(config))
    # Notify action tools
    reg.register(SetVolumeTool())
    reg.register(SetBrightnessTool(config))
    reg.register(OpenAppTool(config))
    reg.register(FocusWindowTool())
    reg.register(MoveWindowToWorkspaceTool())
    reg.register(CloseWindowTool(config))
    # Confirm action tools
    reg.register(WriteFileTool(config))
    # Memory tools (Fase 5)
    if memory_manager is not None:
        reg.register(RecallTool(memory_manager))
        reg.register(RememberTool(memory_manager))
        reg.register(ForgetTool(memory_manager))
    return reg
