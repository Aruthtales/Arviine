"""SQLite Long-Term Memory Manager with FTS5 search for Arviine (Fase 5)."""

import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


class MemoryManager:
    """Manages persistent long-term memories with SQLite and FTS5 full-text indexing."""

    def __init__(self, db_path: Optional[Path] = None):
        if db_path is None:
            state_dir = Path(os.environ.get("HOME", "/home/aruthtale")) / ".local" / "state" / "arviine"
            state_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = state_dir / "arviine.db"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL CHECK(kind IN ('preference', 'fact')),
                    text TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    text,
                    kind,
                    content='memories',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
                    INSERT INTO memories_fts(rowid, text, kind) VALUES (new.id, new.text, new.kind);
                END;

                CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, text, kind) VALUES('delete', old.id, old.text, old.kind);
                END;

                CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, text, kind) VALUES('delete', old.id, old.text, old.kind);
                    INSERT INTO memories_fts(rowid, text, kind) VALUES (new.id, new.text, new.kind);
                END;
            """)

    def remember(self, text: str, kind: str = "fact") -> Dict[str, Any]:
        """Simpan fakta atau preferensi ke memori jangka panjang."""
        cleaned_text = text.strip()
        if not cleaned_text:
            raise ValueError("Teks memori tidak boleh kosong.")

        if kind not in ("preference", "fact"):
            kind = "fact"

        now = time.time()
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO memories (kind, text, created_at) VALUES (?, ?, ?);",
                (kind, cleaned_text, now),
            )
            memory_id = cur.lastrowid
            conn.commit()

        return {
            "id": memory_id,
            "kind": kind,
            "text": cleaned_text,
            "created_at": now,
        }

    def forget(self, memory_id: int) -> bool:
        """Hapus butir memori berdasarkan ID."""
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM memories WHERE id = ?;", (memory_id,))
            conn.commit()
            return cur.rowcount > 0

    def recall(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Cari butir memori yang relevan menggunakan FTS5 BM25 ranking dengan fallback LIKE."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return self.list_memories(limit=limit)

        # Sanitasi kata untuk query FTS5: ambil kata-kata alfanumerik
        words = re.findall(r"\b[\w-]+\b", cleaned_query)
        results: List[Dict[str, Any]] = []

        if words:
            # Bangun query FTS5 dengan operator OR dan prefix search '*'
            fts_query = " OR ".join(f'"{w}"*' for w in words)
            try:
                with self._get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        """
                        SELECT m.id, m.kind, m.text, m.created_at, bm25(memories_fts) as rank
                        FROM memories_fts f
                        JOIN memories m ON f.rowid = m.id
                        WHERE memories_fts MATCH ?
                        ORDER BY rank
                        LIMIT ?;
                        """,
                        (fts_query, limit),
                    )
                    rows = cur.fetchall()
                    for r in rows:
                        results.append({
                            "id": r["id"],
                            "kind": r["kind"],
                            "text": r["text"],
                            "created_at": r["created_at"],
                        })
            except Exception as e:
                # Jika FTS5 gagal karena sintaks query tidak valid, log dan fallback
                print(f"[MemoryManager] FTS5 query error ({e}), fallback ke LIKE.")

        # Fallback bila FTS5 tidak menemukan hasil atau terjadi pengecualian
        if not results:
            like_pattern = f"%{cleaned_query}%"
            with self._get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT id, kind, text, created_at
                    FROM memories
                    WHERE text LIKE ?
                    ORDER BY id DESC
                    LIMIT ?;
                    """,
                    (like_pattern, limit),
                )
                for r in cur.fetchall():
                    results.append({
                        "id": r["id"],
                        "kind": r["kind"],
                        "text": r["text"],
                        "created_at": r["created_at"],
                    })

        return results

    def list_memories(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Daftar semua memori terbaru."""
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, kind, text, created_at FROM memories ORDER BY id DESC LIMIT ?;",
                (limit,),
            )
            return [
                {
                    "id": r["id"],
                    "kind": r["kind"],
                    "text": r["text"],
                    "created_at": r["created_at"],
                }
                for r in cur.fetchall()
            ]

    def clear_all(self) -> None:
        """Hapus seluruh isi memori (untuk keperluan testing atau reset total)."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM memories;")
            conn.commit()
