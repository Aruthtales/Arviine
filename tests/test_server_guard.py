"""Tests for CoreServer multi-instance socket guard."""

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from arviine.core.config import Config
from arviine.core.server import CoreServer


def make_server(socket_path, planner=None):
    """CoreServer dengan Planner/Audit di-mock agar tidak menyentuh state asli user."""
    if planner is None:
        planner = MagicMock()
    with patch("arviine.core.server.Planner", return_value=planner), \
         patch("arviine.core.server.AuditLogger", return_value=MagicMock()):
        return CoreServer(Config(), socket_path=socket_path)


async def start_background(server):
    """Jalankan start() sebagai task dan tunggu socket siap (start() blok di serve_forever)."""
    task = asyncio.create_task(server.start())
    for _ in range(200):
        if server._running and server.socket_path.exists():
            return task
        await asyncio.sleep(0.01)
    task.cancel()
    raise AssertionError("Socket tidak muncul dalam 2 detik")


@pytest.mark.asyncio
async def test_second_instance_refuses_live_socket(tmp_path):
    sock = tmp_path / "core.sock"
    first = make_server(sock)
    task = await start_background(first)
    try:
        second = make_server(sock)
        with pytest.raises(RuntimeError, match="sudah berjalan"):
            await second.start()
        # Socket instance pertama tidak boleh terhapus oleh instance kedua
        assert sock.exists()
    finally:
        await first.stop()
        await task


async def read_until_type(reader, wanted):
    """Baca NDJSON sampai tipe tertentu atau timeout."""
    while True:
        line = await asyncio.wait_for(reader.readline(), 1.5)
        if not line:
            raise AssertionError(f"Koneksi putus sebelum {wanted}")
        msg = json.loads(line)
        if msg.get("type") == wanted:
            return msg


async def connect_client(sock):
    """Connect + hello; kembalikan (reader, writer)."""
    reader, writer = await asyncio.open_unix_connection(str(sock))
    writer.write(b'{"type":"hello","v":1,"client":"test"}\n')
    await writer.drain()
    return reader, writer


@pytest.mark.asyncio
async def test_session_event_broadcast_to_all_clients(tmp_path):
    """Dua klien (Quickshell + Tauri) menerima event sesi yang sama."""
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_test"
    planner.llm.config.model = "Z"
    planner.create_new_session.return_value = {
        "id": "sess_baru", "title": "Sesi Baru", "model": "Z",
    }
    server = make_server(sock, planner)
    task = await start_background(server)
    a_r, a_w = await connect_client(sock)
    b_r, b_w = await connect_client(sock)
    try:
        await read_until_type(a_r, "hello_ok")
        await read_until_type(b_r, "hello_ok")
        a_w.write(b'{"type":"new_session","title":"Sesi Baru"}\n')
        await a_w.drain()
        # Kedua klien menerima broadcast yang sama
        a_evt = await read_until_type(a_r, "session_created")
        b_evt = await read_until_type(b_r, "session_created")
        assert a_evt == b_evt
        assert a_evt["session_id"] == "sess_baru"
    finally:
        a_w.close()
        b_w.close()
        await a_w.wait_closed()
        await b_w.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_stale_socket_is_reclaimed(tmp_path):
    sock = tmp_path / "core.sock"
    # Simulasikan socket basi: file ada tapi tidak ada proses yang listen
    sock.touch()
    server = make_server(sock)
    task = await start_background(server)
    try:
        assert sock.exists()
    finally:
        await server.stop()
        await task