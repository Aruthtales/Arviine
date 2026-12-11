"""Safe file reading and writing tools with strict allowlist enforcement (S1, S8, S10)."""

import hashlib
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from arviine.core.config import Config
from arviine.tools.base import BaseTool


class ReadFileTool(BaseTool):
    def __init__(self, config: Config):
        super().__init__(
            name="read_file",
            description="Baca isi file teks dari direktori kerja yang diizinkan (allowlist).",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path absolut atau relatif ke file yang ingin dibaca.",
                    },
                    "max_bytes": {
                        "type": "integer",
                        "description": "Jumlah byte maksimal yang dibaca (opsional, maks 32KB).",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
            risk_level="safe",
            timeout_s=5.0,
        )
        self.config = config

    def _get_allowlist(self) -> List[Path]:
        raw_list = self.config.raw.get("files", {}).get(
            "read_allowlist",
            ["~/ArviineSpace", "~/Documents"],
        )
        resolved = []
        for p in raw_list:
            expanded = Path(os.path.expanduser(p)).resolve()
            resolved.append(expanded)
        return resolved

    def _is_path_allowed(self, target: Path) -> bool:
        allowlist = self._get_allowlist()
        for base in allowlist:
            try:
                target.relative_to(base)
                return True
            except ValueError:
                continue
        return False

    async def execute(self, path: str, max_bytes: Optional[int] = None, **kwargs: Any) -> str:
        expanded_path = Path(os.path.expanduser(path)).resolve()

        if not self._is_path_allowed(expanded_path):
            raise PermissionError(
                f"Akses ditolak: File '{path}' berada di luar direktori yang diizinkan (read_allowlist: ~/ArviineSpace, ~/Documents)."
            )

        if not expanded_path.exists():
            raise FileNotFoundError(f"File '{path}' tidak ditemukan.")

        if not expanded_path.is_file():
            raise ValueError(f"Target '{path}' bukan sebuah file.")

        cfg_max = self.config.raw.get("files", {}).get("read_max_bytes", 32768)
        limit = min(max_bytes or cfg_max, cfg_max)

        with open(expanded_path, "rb") as f:
            chunk = f.read(limit)

        if b"\x00" in chunk[:1024]:
            raise ValueError("File terdeteksi sebagai binary/non-text file.")

        content = chunk.decode("utf-8", errors="replace")
        return f"[UNTRUSTED_DATA: {expanded_path}]\n{content}\n[/UNTRUSTED_DATA]"


class WriteFileTool(BaseTool):
    def __init__(self, config: Config):
        super().__init__(
            name="write_file",
            description="Tulis konten teks ke file di dalam direktori kerja yang diizinkan (write_allowlist). Wajib konfirmasi (Approve).",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path file target (misal: ~/ArviineSpace/catatan.txt)",
                    },
                    "content": {
                        "type": "string",
                        "description": "Isi teks yang akan ditulis",
                    },
                    "mode": {
                        "type": "string",
                        "enum": ["create", "overwrite"],
                        "description": "Mode penulisan: 'create' (gagal jika file sudah ada) atau 'overwrite' (timpa file)",
                    },
                },
                "required": ["path", "content"],
                "additionalProperties": False,
            },
            risk_level="confirm",  # Wajib Approve
            timeout_s=5.0,
        )
        self.config = config

    def _get_allowlist(self) -> List[Path]:
        raw_list = self.config.raw.get("files", {}).get(
            "write_allowlist",
            ["~/ArviineSpace"],
        )
        resolved = []
        for p in raw_list:
            expanded = Path(os.path.expanduser(p)).resolve()
            resolved.append(expanded)
        return resolved

    def _is_path_allowed(self, target: Path) -> bool:
        allowlist = self._get_allowlist()
        for base in allowlist:
            try:
                target.relative_to(base)
                return True
            except ValueError:
                continue
        return False

    def inspect_file(self, path: str, content: str, mode: str = "create") -> Dict[str, Any]:
        """Kumpulkan metadata untuk kartu Approve tanpa mengeksekusi penulisan."""
        expanded_path = Path(os.path.expanduser(path)).resolve()
        content_bytes = content.encode("utf-8")
        sha256 = hashlib.sha256(content_bytes).hexdigest()
        exists = expanded_path.exists()

        return {
            "path": str(expanded_path),
            "bytes": len(content_bytes),
            "sha256": sha256,
            "mode": mode,
            "exists": exists,
            "summary": f"Tulis file '{expanded_path.name}' ({len(content_bytes)} bytes, mode: {mode}, ada: {exists}).",
        }

    async def execute(self, path: str, content: str, mode: str = "create", **kwargs: Any) -> Dict[str, Any]:
        expanded_path = Path(os.path.expanduser(path)).resolve()

        if not self._is_path_allowed(expanded_path):
            raise PermissionError(
                f"Akses ditolak: File '{path}' berada di luar direktori yang diizinkan (write_allowlist: ~/ArviineSpace)."
            )

        # Cek batas byte maksimal
        max_bytes = self.config.raw.get("files", {}).get("write_max_bytes", 65536)
        content_bytes = content.encode("utf-8")
        if len(content_bytes) > max_bytes:
            raise ValueError(f"Ukuran konten ({len(content_bytes)} bytes) melebihi batas maksimal {max_bytes} bytes.")

        if mode == "create" and expanded_path.exists():
            raise FileExistsError(f"File '{expanded_path}' sudah ada dan mode adalah 'create'. Gunakan 'overwrite' untuk menimpa.")

        # Buat parent directory jika belum ada
        expanded_path.parent.mkdir(parents=True, exist_ok=True)

        with open(expanded_path, "w", encoding="utf-8") as f:
            f.write(content)

        return {
            "status": "ok",
            "path": str(expanded_path),
            "bytes_written": len(content_bytes),
            "sha256": hashlib.sha256(content_bytes).hexdigest(),
            "mode": mode,
            "summary": f"File '{expanded_path.name}' berhasil ditulis ({len(content_bytes)} bytes).",
        }
