"""SQLite Session and History persistence for Arviine."""

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


class SessionManager:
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
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    model TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT,
                    tool_calls TEXT,
                    tool_call_id TEXT,
                    tool_name TEXT,
                    card_data TEXT,
                    created_at REAL NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at DESC);

                CREATE TABLE IF NOT EXISTS session_summaries (
                    session_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    covered_until_id INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
            """)

    def get_or_create_default_session(self, default_model: str = "Z") -> Dict[str, Any]:
        """Ambil sesi yang terakhir aktif, atau buat sesi default jika belum ada."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            if row:
                return dict(row)

        return self.create_session(title="Percakapan Utama", model=default_model)

    def create_session(self, title: Optional[str] = None, model: str = "Z") -> Dict[str, Any]:
        now = time.time()
        sess_id = f"sess_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
        if not title:
            title = f"Sesi {time.strftime('%d %b %H:%M')}"

        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, title, model, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (sess_id, title, model, now, now),
            )
        return {
            "id": sess_id,
            "title": title,
            "model": model,
            "created_at": now,
            "updated_at": now,
        }

    def list_sessions(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT s.id, s.title, s.model, s.created_at, s.updated_at,
                       COUNT(m.id) as message_count
                FROM sessions s
                LEFT JOIN messages m ON s.id = m.session_id
                GROUP BY s.id
                ORDER BY s.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT s.id, s.title, s.model, s.created_at, s.updated_at,
                       COUNT(m.id) as message_count
                FROM sessions s
                LEFT JOIN messages m ON s.id = m.session_id
                WHERE s.id = ?
                GROUP BY s.id
                """,
                (session_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_ui_messages(self, session_id: str) -> List[Dict[str, Any]]:
        """Ambil riwayat pesan format UI untuk dikirim ke Quickshell."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()

        ui_messages = []
        for r in rows:
            sender = r["sender"]
            card_raw = r["card_data"]
            card = json.loads(card_raw) if card_raw else {}

            if sender in ("notice_card", "confirm_card"):
                ui_messages.append({
                    "sender": sender,
                    "text": r["content"] or "",
                    "callId": card.get("call_id", ""),
                    "tool": card.get("tool", ""),
                    "summary": card.get("summary", ""),
                    "resume": card.get("resume", ""),
                    "graceSeconds": card.get("grace_s", 0),
                    "undoSeconds": card.get("undo_s", 0),
                    "remainingGrace": 0,
                    "remainingUndo": 0,
                    "status": card.get("status", "ok"),
                    "statusSummary": card.get("status_summary", ""),
                    "risk": card.get("risk", "notify"),
                    "expiresAt": card.get("expires_at", 0),
                    "isError": False,
                })
            else:
                ui_messages.append({
                    "sender": sender,
                    "text": r["content"] or "",
                    "callId": "",
                    "tool": "",
                    "summary": "",
                    "resume": "",
                    "graceSeconds": 0,
                    "undoSeconds": 0,
                    "remainingGrace": 0,
                    "remainingUndo": 0,
                    "status": "",
                    "statusSummary": "",
                    "risk": "",
                    "expiresAt": 0,
                    "isError": (sender == "error"),
                })
        return ui_messages

    def get_summary(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Ambil ringkasan kompaksi terakhir sesi, atau None jika belum pernah di-compact."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM session_summaries WHERE session_id = ?", (session_id,)
            ).fetchone()
            return dict(row) if row else None

    def save_summary(self, session_id: str, summary: str, covered_until_id: int) -> None:
        """Simpan/perbarui ringkasan rolling; covered_until_id = id pesan terakhir yang terangkum."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO session_summaries (session_id, summary, covered_until_id, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    summary = excluded.summary,
                    covered_until_id = excluded.covered_until_id,
                    created_at = excluded.created_at
                """,
                (session_id, summary, covered_until_id, time.time()),
            )

    @staticmethod
    def _row_to_planner_msg(r: sqlite3.Row) -> Dict[str, Any]:
        """Konversi satu baris messages ke format OpenAI-compatible."""
        m: Dict[str, Any] = {
            "role": r["role"],
            "content": r["content"],
        }
        if r["tool_calls"]:
            try:
                m["tool_calls"] = json.loads(r["tool_calls"])
            except Exception:
                pass
        if r["tool_call_id"]:
            m["tool_call_id"] = r["tool_call_id"]
        if r["tool_name"]:
            m["name"] = r["tool_name"]
        return m

    def get_planner_messages_after(self, session_id: str, after_id: int = 0) -> List[Dict[str, Any]]:
        """Pesan planner mentah beserta id DB, hanya yang id-nya > after_id, urut naik."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE session_id = ? AND role IN ('user', 'assistant', 'tool', 'system') AND id > ?
                ORDER BY id ASC
                """,
                (session_id, after_id),
            ).fetchall()
        return [{"id": r["id"], **self._row_to_planner_msg(r)} for r in rows]

    def get_planner_messages(self, session_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Ambil riwayat untuk LLM: ringkasan kompaksi (bila ada) + pesan terbaru.

        Pesan yang sudah terangkum tidak dikirim ulang; pesan asli tetap utuh di DB.
        """
        summary_row = self.get_summary(session_id)
        after_id = summary_row["covered_until_id"] if summary_row else 0
        msgs = [
            {k: v for k, v in m.items() if k != "id"}
            for m in self.get_planner_messages_after(session_id, after_id)
        ]

        if len(msgs) > limit:
            msgs = msgs[-limit:]
            # Buang pesan yatim di kepala agar pasangan tool_call/tool tidak terpotong
            while msgs and msgs[0]["role"] != "user":
                msgs.pop(0)

        if summary_row:
            msgs.insert(0, {
                "role": "system",
                "content": "[Ringkasan percakapan sebelumnya]\n" + summary_row["summary"],
            })
        return msgs

    def add_message(
        self,
        session_id: str,
        sender: str,
        role: str,
        content: Optional[str] = None,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        tool_call_id: Optional[str] = None,
        tool_name: Optional[str] = None,
        card_data: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = time.time()
        tc_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
        cd_json = json.dumps(card_data, ensure_ascii=False) if card_data else None

        with self._get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (
                    session_id, sender, role, content, tool_calls,
                    tool_call_id, tool_name, card_data, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    sender,
                    role,
                    content or "",
                    tc_json,
                    tool_call_id,
                    tool_name,
                    cd_json,
                    now,
                ),
            )
            msg_id = cur.lastrowid or 0

            # Update sessions updated_at
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )

            # Jika ini pesan user pertama dan judul masih default, update judul otomatis
            if sender == "user" and content:
                sess = conn.execute(
                    "SELECT title FROM sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if sess and (sess["title"].startswith("Sesi ") or sess["title"] == "Percakapan Utama"):
                    clean_title = content.strip().replace("\n", " ")
                    if len(clean_title) > 36:
                        clean_title = clean_title[:33] + "..."
                    conn.execute(
                        "UPDATE sessions SET title = ? WHERE id = ?",
                        (clean_title, session_id),
                    )

            return msg_id

    def update_card_status(
        self,
        session_id: str,
        call_id: str,
        status: str,
        summary: Optional[str] = None,
    ) -> None:
        """Update card_data status (misal ok, vetoed, undone, rejected)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, card_data FROM messages WHERE session_id = ? AND card_data IS NOT NULL ORDER BY id DESC",
                (session_id,),
            ).fetchall()

            for r in rows:
                try:
                    cdata = json.loads(r["card_data"])
                    if cdata.get("call_id") == call_id:
                        cdata["status"] = status
                        if summary:
                            cdata["status_summary"] = summary
                        conn.execute(
                            "UPDATE messages SET card_data = ? WHERE id = ?",
                            (json.dumps(cdata, ensure_ascii=False), r["id"]),
                        )
                        break
                except Exception:
                    continue

    def clear_session(self, session_id: str) -> None:
        """Hapus seluruh pesan dan ringkasan kompaksi dalam sesi tertentu."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM session_summaries WHERE session_id = ?", (session_id,))
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (time.time(), session_id),
            )

    def delete_session(self, session_id: str) -> None:
        """Hapus sesi dan pesan-pesannya."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
