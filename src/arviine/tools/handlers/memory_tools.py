"""Tool handlers for long-term memory: recall, remember, forget (Fase 5)."""

from typing import Any, Dict, List, Optional
from arviine.core.memory import MemoryManager
from arviine.tools.base import BaseTool


class RecallTool(BaseTool):
    """Tool safe untuk mencari catatan atau preferensi dari memori jangka panjang SQLite FTS5."""

    def __init__(self, memory_manager: MemoryManager, timeout_s: float = 5.0):
        super().__init__(
            name="recall",
            description=(
                "Mencari informasi, preferensi, atau fakta yang pernah disimpan sebelumnya di memori "
                "jangka panjang menggunakan kata kunci pencarian."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Kata kunci pencarian memori (misal: 'warna favorit', 'browser', dsb).",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maksimal butir memori yang dikembalikan (default 5).",
                        "minimum": 1,
                        "maximum": 20,
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=timeout_s,
        )
        self.memory = memory_manager

    async def execute(self, query: str, limit: int = 5, **kwargs: Any) -> Dict[str, Any]:
        results = self.memory.recall(query=query, limit=limit)
        return {
            "query": query,
            "count": len(results),
            "memories": results,
        }


class RememberTool(BaseTool):
    """Tool confirm untuk menyimpan preferensi atau fakta ke memori jangka panjang."""

    def __init__(self, memory_manager: MemoryManager, timeout_s: float = 5.0):
        super().__init__(
            name="remember",
            description=(
                "Menyimpan fakta atau preferensi pengguna ke memori jangka panjang persisten. "
                "Memerlukan persetujuan (Approve) pengguna sebelum disimpan."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Informasi atau preferensi yang ingin disimpan.",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["preference", "fact"],
                        "description": "Kategori memori: 'preference' untuk preferensi user, 'fact' untuk fakta umum.",
                    },
                },
                "required": ["text"],
                "additionalProperties": False,
            },
            risk_level="confirm",
            timeout_s=timeout_s,
        )
        self.memory = memory_manager

    async def execute(self, text: str, kind: str = "fact", **kwargs: Any) -> Dict[str, Any]:
        item = self.memory.remember(text=text, kind=kind)
        return {
            "ok": True,
            "message": f"Berhasil menyimpan memori #{item['id']} ({kind}).",
            "memory": item,
        }


class ForgetTool(BaseTool):
    """Tool confirm untuk menghapus butir memori berdasarkan ID."""

    def __init__(self, memory_manager: MemoryManager, timeout_s: float = 5.0):
        super().__init__(
            name="forget",
            description=(
                "Menghapus butir memori jangka panjang berdasarkan ID memori. "
                "Memerlukan persetujuan (Approve) pengguna sebelum dihapus."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "memory_id": {
                        "type": "integer",
                        "description": "ID memori yang akan dihapus.",
                    },
                },
                "required": ["memory_id"],
                "additionalProperties": False,
            },
            risk_level="confirm",
            timeout_s=timeout_s,
        )
        self.memory = memory_manager

    async def execute(self, memory_id: int, **kwargs: Any) -> Dict[str, Any]:
        ok = self.memory.forget(memory_id=memory_id)
        if ok:
            return {
                "ok": True,
                "message": f"Butir memori #{memory_id} berhasil dihapus.",
            }
        return {
            "ok": False,
            "error": f"Butir memori #{memory_id} tidak ditemukan.",
        }
