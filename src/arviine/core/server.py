"""Unix Domain Socket NDJSON Server for Arviine Core."""

import asyncio
import errno
import json
import os
from pathlib import Path
import signal
import socket
import struct
import uuid
from typing import Any, Dict, Optional, Set
from arviine.core.audit import AuditLogger
from arviine.core.config import (
    Config,
    apply_llm_config,
    get_llm_settings,
    prepare_llm_config,
)
from arviine.core.llm import LLMClient, LLMError
from arviine.core.planner import Planner

CORE_VERSION = "0.1.0"


class CoreServer:
    def __init__(self, config: Config, socket_path: Optional[Path] = None):
        self.config = config
        self.audit = AuditLogger()
        self.planner = Planner(config, self.audit)

        if socket_path is None:
            runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "arviine"
            runtime_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(runtime_dir, 0o700)
            except Exception:
                pass
            self.socket_path = runtime_dir / "core.sock"
        else:
            self.socket_path = socket_path

        self._active_clients: Set[asyncio.StreamWriter] = set()
        self._active_run_id: Optional[str] = None
        self._active_task: Optional[asyncio.Task] = None
        self._server: Optional[asyncio.Server] = None
        self._running = False

    async def _send_json(self, writer: asyncio.StreamWriter, data: Dict[str, Any]) -> None:
        try:
            line = json.dumps(data, ensure_ascii=False) + "\n"
            writer.write(line.encode("utf-8"))
            await writer.drain()
        except Exception as e:
            print(f"[Server] Gagal mengirim pesan ke client: {e}")

    async def _broadcast(self, data: Dict[str, Any]) -> None:
        """Kirim pesan ke semua client UI yang terhubung."""
        for writer in list(self._active_clients):
            await self._send_json(writer, data)

    async def _set_state(self, state_name: str) -> None:
        await self._broadcast({"type": "state", "state": state_name})

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # 1. Verifikasi UID peer menggunakan SO_PEERCRED
        sock: socket.socket = writer.get_extra_info("socket")
        if sock:
            try:
                cred = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                pid, uid, gid = struct.unpack("3i", cred)
                current_uid = os.getuid()
                if uid != current_uid:
                    print(f"[Server Security] Akses ditolak! UID peer ({uid}) != Core UID ({current_uid})")
                    writer.close()
                    await writer.wait_closed()
                    return
            except Exception as e:
                print(f"[Server Security] Gagal memeriksa SO_PEERCRED: {e}")
                writer.close()
                await writer.wait_closed()
                return

        self._active_clients.add(writer)
        print("[Server] Client UI terhubung.")

        try:
            while self._running:
                line_bytes = await reader.readline()
                if not line_bytes:
                    break

                line_str = line_bytes.decode("utf-8", errors="replace").strip()
                if not line_str:
                    continue

                try:
                    msg = json.loads(line_str)
                except json.JSONDecodeError:
                    await self._send_json(
                        writer,
                        {"type": "error", "code": "tool_invalid_args", "message": "Format NDJSON tidak valid."},
                    )
                    continue

                await self._process_message(writer, msg)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[Server] Error pada koneksi client: {e}")
        finally:
            self._active_clients.discard(writer)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            print("[Server] Client UI terputus.")

    async def _process_message(self, writer: asyncio.StreamWriter, msg: Dict[str, Any]) -> None:
        msg_type = msg.get("type")

        # UI -> Core: hello
        if msg_type == "hello":
            print(f"[Server] Handshake diterima dari client: {msg.get('client')}")
            await self._send_json(
                writer,
                {
                    "type": "hello_ok",
                    "v": 1,
                    "core_version": CORE_VERSION,
                    "model": self.config.llm.model,
                },
            )
            await self._send_json(writer, {"type": "state", "state": "idle"})

        # UI -> Core: ping
        elif msg_type == "ping":
            await self._send_json(writer, {"type": "pong"})

        # UI -> Core: cancel (Stop button)
        elif msg_type == "cancel":
            run_id = msg.get("run_id") or self._active_run_id
            print(f"[Server] Menerima permintaan cancel untuk run: {run_id}")
            self.planner.cancel_active_run()
            if self._active_task and not self._active_task.done():
                self._active_task.cancel()
            self._active_run_id = None
            await self._broadcast({"type": "final", "run_id": run_id})
            await self._set_state("idle")

        # UI -> Core: clear_session
        elif msg_type == "clear_session":
            self.planner.clear_history()
            print("[Server] Riwayat sesi percakapan dibersihkan.")
            await self._broadcast({"type": "session_cleared"})

        # UI -> Core: compact_session (manual /compact)
        elif msg_type == "compact_session":
            if self._active_run_id is not None:
                await self._send_json(writer, {
                    "type": "error",
                    "code": "busy",
                    "message": "Tidak bisa compact saat giliran chat sedang berjalan.",
                })
                return
            try:
                res = await self.planner.compact_session()
                print(f"[Server] Compact sesi: {res}")
                await self._broadcast({"type": "session_compacted", **res})
            except LLMError as e:
                await self._send_json(writer, {
                    "type": "error",
                    "code": e.code,
                    "message": f"Gagal compact: {e.message}",
                })

        # UI -> Core: set_model
        elif msg_type == "set_model":
            new_model = msg.get("model", "").strip()
            if new_model:
                self.planner.set_model(new_model)
                print(f"[Server] Model aktif diganti ke: {new_model}")
                await self._broadcast({"type": "model_changed", "model": new_model})

        # UI -> Core: get_models
        elif msg_type == "get_models":
            models = await self.planner.llm.list_models()
            await self._send_json(writer, {"type": "models_list", "models": models})

        # UI -> Core: settings provider (PRD 7.4)
        elif msg_type == "get_settings":
            await self._send_json(writer, {"type": "settings", **get_llm_settings(self.config)})

        elif msg_type == "set_settings":
            try:
                draft = prepare_llm_config(self.config, msg)
            except ValueError as e:
                await self._send_json(writer, {
                    "type": "error", "code": "invalid_settings", "message": str(e),
                })
                return
            try:
                apply_llm_config(self.config, draft)
            except (OSError, ValueError):
                await self._send_json(writer, {
                    "type": "error", "code": "settings_write_failed",
                    "message": "Gagal menyimpan pengaturan ke disk.",
                })
                return
            self.audit.log("llm_settings_changed", {
                "preset": draft.preset, "model": draft.model,
            })
            await self._broadcast({"type": "settings_changed", **get_llm_settings(self.config)})
            await self._send_json(writer, {"type": "command_ok", "command": "set_settings"})

        elif msg_type == "test_connection":
            try:
                draft = prepare_llm_config(self.config, msg)
            except ValueError as e:
                await self._send_json(writer, {
                    "type": "error", "code": "invalid_settings", "message": str(e),
                })
                return
            result = await LLMClient(draft).test_connection()
            if result["ok"]:
                await self._send_json(writer, {
                    "type": "connection_ok", "models": result["models"],
                })
            else:
                await self._send_json(writer, {
                    "type": "connection_failed", "code": result["code"],
                    "message": result["message"],
                })

        # UI -> Core: get_session_info
        elif msg_type == "get_session_info":
            stats = self.planner.get_history_stats()
            await self._send_json(writer, {"type": "session_info", **stats})

        # UI -> Core: list_sessions
        elif msg_type == "list_sessions":
            limit = int(msg.get("limit", 30))
            sessions = self.planner.session_manager.list_sessions(limit=limit)
            await self._send_json(writer, {
                "type": "sessions_list",
                "active_session_id": self.planner.active_session_id,
                "sessions": sessions,
            })

        # UI -> Core: resume_session
        elif msg_type == "resume_session":
            sess_id = msg.get("session_id", "").strip()
            res = self.planner.switch_session(sess_id)
            if res:
                print(f"[Server] Sesi beralih ke: {sess_id} ({res['session']['title']})")
                await self._broadcast({
                    "type": "session_resumed",
                    "session_id": sess_id,
                    "title": res["session"]["title"],
                    "model": res["session"]["model"],
                    "messages": res["messages"],
                })
            else:
                await self._send_json(writer, {
                    "type": "error",
                    "code": "session_not_found",
                    "message": f"Sesi ID '{sess_id}' tidak ditemukan.",
                })

        # UI -> Core: new_session
        elif msg_type == "new_session":
            title = msg.get("title")
            sess = self.planner.create_new_session(title=title)
            print(f"[Server] Sesi baru dibuat: {sess['id']} ({sess['title']})")
            await self._broadcast({
                "type": "session_created",
                "session_id": sess["id"],
                "title": sess["title"],
                "model": sess["model"],
            })

        # UI -> Core: delete_session
        elif msg_type == "delete_session":
            sess_id = msg.get("session_id", "").strip()
            res = self.planner.delete_session(sess_id)
            print(f"[Server] Sesi {sess_id} dihapus.")
            if "session" in res:
                await self._broadcast({
                    "type": "session_resumed",
                    "session_id": res["session"]["id"],
                    "title": res["session"]["title"],
                    "model": res["session"]["model"],
                    "messages": res["messages"],
                })
            await self._broadcast({
                "type": "session_deleted",
                "session_id": sess_id,
            })

        # UI -> Core: get_current_session (ambil seluruh riwayat pesan sesi saat ini)
        elif msg_type == "get_current_session":
            ui_msgs = self.planner.session_manager.get_ui_messages(self.planner.active_session_id)
            sess = self.planner.session_manager.get_session(self.planner.active_session_id)
            title = sess["title"] if sess else "Percakapan"
            await self._send_json(writer, {
                "type": "session_resumed",
                "session_id": self.planner.active_session_id,
                "title": title,
                "model": self.planner.llm.config.model,
                "messages": ui_msgs,
            })

        # UI -> Core: approval (Approve/Reject pada confirm card)
        elif msg_type == "approval":
            call_id = msg.get("call_id", "")
            decision = msg.get("decision", "reject")
            print(f"[Server] Menerima approval untuk {call_id}: {decision}")
            self.planner.handle_approval(call_id, decision)

        # UI -> Core: veto (Batalkan pada grace_s atau Urungkan/undo setelah aksi)
        elif msg_type == "veto":
            call_id = msg.get("call_id", "")
            print(f"[Server] Menerima permintaan veto/undo untuk {call_id}")
            # 1. Coba batalkan selama jeda grace_s jika aksi masih menunggu
            handled = self.planner.handle_veto(call_id)
            if not handled:
                # 2. Jika aksi sudah selesai, coba eksekusi undo
                undo_res = await self.planner.registry.execute_undo(call_id)
                if undo_res.get("ok"):
                    print(f"[Server] Aksi {call_id} berhasil diurungkan.")
                    await self._broadcast({
                        "type": "tool_status",
                        "call_id": call_id,
                        "status": "undone",
                        "summary": "Aksi berhasil diurungkan (Undo).",
                    })
                else:
                    print(f"[Server] Gagal mengurungkan {call_id}: {undo_res.get('error')}")
                    await self._broadcast({
                        "type": "tool_status",
                        "call_id": call_id,
                        "status": "failed",
                        "summary": undo_res.get("error", "Gagal mengurungkan."),
                    })

        # UI -> Core: chat
        elif msg_type == "chat":
            text = msg.get("text", "").strip()
            if not text:
                return

            # Slash command ditangani Core agar semua klien (QML + Tauri) sama.
            if text.startswith("/"):
                await self._handle_slash_command(writer, text)
                return

            if self._active_run_id is not None:
                await self._send_json(
                    writer,
                    {
                        "type": "error",
                        "run_id": msg.get("session_id"),
                        "code": "busy",
                        "message": "Arviine sedang sibuk memproses giliran sebelumnya.",
                    },
                )
                return

            text = msg.get("text", "").strip()
            if not text:
                return

            run_id = f"run_{uuid.uuid4().hex[:8]}"
            self._active_run_id = run_id

            # Jalankan background task untuk run ini
            self._active_task = asyncio.create_task(self._run_chat_task(writer, run_id, text))

        else:
            print(f"[Server] Tipe pesan tidak dikenal: {msg_type}")

    async def _handle_slash_command(self, writer: asyncio.StreamWriter, text: str) -> None:
        """Jalankan slash command untuk klien mana pun (QML/Tauri), bukan lewat LLM."""
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/clear":
            self.planner.clear_history()
            await self._broadcast({"type": "session_cleared"})
            await self._send_json(writer, {"type": "command_ok", "command": cmd})
            return

        if cmd == "/new":
            sess = self.planner.create_new_session(title=arg or None)
            await self._broadcast({
                "type": "session_created",
                "session_id": sess["id"],
                "title": sess["title"],
                "model": sess["model"],
            })
            return

        if cmd == "/session":
            if arg == "new":
                sess = self.planner.create_new_session(title=None)
                await self._broadcast({
                    "type": "session_created", "session_id": sess["id"],
                    "title": sess["title"], "model": sess["model"],
                })
                return
            stats = self.planner.get_history_stats()
            await self._send_json(writer, {"type": "session_info", **stats})
            return

        if cmd == "/sessions":
            await self._send_json(writer, {
                "type": "sessions_list",
                "active_session_id": self.planner.active_session_id,
                "sessions": self.planner.session_manager.list_sessions(limit=50),
            })
            return

        if cmd == "/resume":
            if not arg:
                await self._send_json(writer, {
                    "type": "sessions_list",
                    "active_session_id": self.planner.active_session_id,
                    "sessions": self.planner.session_manager.list_sessions(limit=50),
                })
                return
            res = self.planner.switch_session(arg)
            if not res:
                await self._send_json(writer, {
                    "type": "error", "code": "session_not_found",
                    "message": f"Sesi '{arg}' tidak ditemukan.",
                })
                return
            await self._broadcast({
                "type": "session_resumed", "session_id": arg,
                "title": res["session"]["title"], "model": res["session"]["model"],
                "messages": res["messages"],
            })
            return

        if cmd == "/model":
            if arg:
                self.planner.set_model(arg)
                await self._broadcast({"type": "model_changed", "model": arg})
            else:
                await self._send_json(writer, {
                    "type": "session_info", **self.planner.get_history_stats(),
                })
            return

        if cmd == "/models":
            models = await self.planner.llm.list_models()
            await self._send_json(writer, {"type": "models_list", "models": models})
            return

        if cmd == "/compact":
            try:
                res = await self.planner.compact_session()
                await self._broadcast({"type": "session_compacted", **res})
            except LLMError as e:
                await self._send_json(writer, {
                    "type": "error", "code": e.code, "message": f"Gagal compact: {e.message}",
                })
            return

        if cmd == "/help":
            await self._send_json(writer, {
                "type": "command_help",
                "commands": [
                    "/clear", "/new [judul]", "/resume [id]", "/sessions",
                    "/session", "/compact", "/model [nama]", "/models", "/help",
                ],
            })
            return

        await self._send_json(writer, {
            "type": "error",
            "code": "unknown_command",
            "message": f"Perintah {cmd} tidak dikenal. Ketik /help.",
        })

    async def _run_chat_task(self, writer: asyncio.StreamWriter, run_id: str, text: str) -> None:
        await self._broadcast({"type": "run_started", "run_id": run_id})

        async def on_token(token: str) -> None:
            await self._broadcast({"type": "token", "run_id": run_id, "text": token})

        async def on_state(state_name: str) -> None:
            await self._set_state(state_name)

        async def on_event(event_dict: Dict[str, Any]) -> None:
            await self._broadcast(event_dict)

        try:
            await self.planner.execute_chat(
                run_id, text, on_token, on_state, on_event=on_event
            )
            await self._set_state("idle")
            await self._broadcast({"type": "final", "run_id": run_id})
        except asyncio.CancelledError:
            print(f"[Server] Run {run_id} dibatalkan.")
            await self._set_state("idle")
            await self._broadcast({"type": "final", "run_id": run_id})
        except LLMError as e:
            print(f"[Server] LLM error pada run {run_id}: [{e.code}] {e.message}")
            await self._broadcast({
                "type": "error",
                "run_id": run_id,
                "code": e.code,
                "message": e.message,
            })
            await self._set_state("error")
            # Kembali ke idle setelah 3 detik
            await asyncio.sleep(3.0)
            await self._set_state("idle")
        except Exception as e:
            print(f"[Server] Internal error pada run {run_id}: {e}")
            await self._broadcast({
                "type": "error",
                "run_id": run_id,
                "code": "internal",
                "message": f"Terjadi kesalahan internal: {e}",
            })
            await self._set_state("error")
            await asyncio.sleep(3.0)
            await self._set_state("idle")
        finally:
            if self._active_run_id == run_id:
                self._active_run_id = None
                self._active_task = None

    async def start(self) -> None:
        # Guard multi-instance: socket hidup berarti Core lain sudah jalan.
        # Tanpa ini, stop() instance lama bisa menghapus socket instance aktif.
        if self.socket_path.exists():
            try:
                _, probe = await asyncio.open_unix_connection(str(self.socket_path))
                probe.close()
                await probe.wait_closed()
                raise RuntimeError(
                    f"Core lain sudah berjalan di {self.socket_path}. "
                    "Hentikan instance itu dulu, atau pakai socket path berbeda."
                )
            except OSError as exc:
                # ECONNREFUSED/ENOENT/ENOTSOCK = socket basi; yang lain jangan dihapus
                if exc.errno not in (errno.ECONNREFUSED, errno.ENOENT, errno.ENOTSOCK):
                    raise
                try:
                    self.socket_path.unlink()
                except Exception as e:
                    print(f"[Server] Gagal menghapus socket basi: {e}")

        self._running = True
        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=str(self.socket_path),
        )

        # Set permission socket ke 0600 (hanya user pemilik yang dapat membaca/menulis)
        try:
            os.chmod(self.socket_path, 0o600)
        except Exception as e:
            print(f"[Server] Gagal mengatur chmod 0600 pada socket: {e}")

        print(f"[Server] Arviine Core listening on Unix socket: {self.socket_path}")
        print(f"[Server] Model aktif: {self.config.llm.model} (preset: {self.config.llm.preset})")

        async with self._server:
            try:
                await self._server.serve_forever()
            except asyncio.CancelledError:
                pass

    async def stop(self) -> None:
        self._running = False
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        if self.socket_path.exists():
            try:
                self.socket_path.unlink()
            except Exception:
                pass
        print("[Server] Arviine Core berhenti.")
