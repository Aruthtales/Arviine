"""Tests untuk slash command yang ditangani Core, bukan LLM."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.test_server_guard import make_server, start_background


async def send_and_read(writer, reader, payload, wanted):
    writer.write((json.dumps(payload) + "\n").encode())
    await writer.drain()
    while True:
        line = await asyncio.wait_for(reader.readline(), 2.0)
        if not line:
            raise AssertionError(f"putus sebelum {wanted}")
        msg = json.loads(line)
        if msg.get("type") == wanted:
            return msg


@pytest.mark.asyncio
async def test_slash_clear_does_not_go_to_llm(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await asyncio.open_unix_connection(str(sock))
    try:
        await send_and_read(writer, reader, {"type": "hello", "v": 1, "client": "test"}, "hello_ok")
        await send_and_read(
            writer, reader,
            {"type": "chat", "text": "/clear"},
            "session_cleared",
        )
        planner.clear_history.assert_called_once()
        planner.execute_chat.assert_not_called()
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_slash_session_returns_info(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    planner.get_history_stats.return_value = {
        "session_id": "sess_1", "session_title": "Uji", "has_summary": False,
    }
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await asyncio.open_unix_connection(str(sock))
    try:
        await send_and_read(writer, reader, {"type": "hello", "v": 1, "client": "test"}, "hello_ok")
        info = await send_and_read(
            writer, reader,
            {"type": "chat", "text": "/session"},
            "session_info",
        )
        assert info["session_title"] == "Uji"
        planner.execute_chat.assert_not_called()
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_chat_from_one_client_echoes_user_message_to_other(tmp_path):
    """Chat floating muncul di main app: tiap klien terima event `user_message`."""
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"

    async def execute_chat(run_id, text, on_token, on_state, on_event=None):
        await on_event({
            "type": "user_message", "run_id": run_id,
            "session_id": planner.active_session_id, "text": text,
        })

    planner.execute_chat = AsyncMock(side_effect=execute_chat)
    server = make_server(sock, planner)
    task = await start_background(server)
    a_r, a_w = await asyncio.open_unix_connection(str(sock))
    b_r, b_w = await asyncio.open_unix_connection(str(sock))
    try:
        await send_and_read(a_w, a_r, {"type": "hello", "v": 1, "client": "floating"}, "hello_ok")
        await send_and_read(b_w, b_r, {"type": "hello", "v": 1, "client": "main"}, "hello_ok")
        a_w.write(b'{"type":"chat","text":"halo dari floating"}\n')
        await a_w.drain()
        await a_w.drain()

        async def next_of_type(reader, wanted):
            while True:
                msg = json.loads(await asyncio.wait_for(reader.readline(), 2.0))
                if msg.get("type") == wanted:
                    return msg
        floating = await next_of_type(a_r, "user_message")
        main = await next_of_type(b_r, "user_message")
        assert floating == main
        assert main["text"] == "halo dari floating"
    finally:
        a_w.close()
        b_w.close()
        await a_w.wait_closed()
        await b_w.wait_closed()
        await server.stop()
        await task
