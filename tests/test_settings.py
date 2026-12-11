"""Tests untuk settings provider: mask key, persistensi 0600, dan Test Connection."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.test_server_guard import make_server, start_background
from tests.test_slash_commands import send_and_read


async def connect(sock):
    reader, writer = await asyncio.open_unix_connection(str(sock))
    await send_and_read(writer, reader, {"type": "hello", "v": 1, "client": "test"}, "hello_ok")
    return reader, writer


@pytest.mark.asyncio
async def test_get_settings_masks_api_key(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    server.config.llm.api_key = "secret-yang-tidak-boleh-bocor"
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        msg = await send_and_read(writer, reader, {"type": "get_settings"}, "settings")
        payload = json.dumps(msg)
        assert msg["type"] == "settings"
        assert msg["api_key_masked"] == "****"
        assert "secret-yang-tidak-boleh-bocor" not in payload
        assert msg["preset"] in msg["presets"]
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_set_settings_applies_runtime_and_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        await send_and_read(writer, reader, {
            "type": "set_settings",
            "preset": "custom",
            "base_url": "http://127.0.0.1:19999/v1",
            "model": "model-baru",
            "api_key": "kunci-baru",
        }, "settings_changed")
        assert server.config.llm.preset == "custom"
        assert server.config.llm.model == "model-baru"
        assert server.config.llm.api_key == "kunci-baru"
        assert server.config.llm.base_url == "http://127.0.0.1:19999/v1"

        config_file = tmp_path / ".config" / "arviine" / "config.yaml"
        env_file = tmp_path / ".config" / "arviine" / ".env"
        assert "model-baru" in config_file.read_text(encoding="utf-8")
        assert "ARVIINE_LLM_API_KEY=kunci-baru" in env_file.read_text(encoding="utf-8")
        assert oct(env_file.stat().st_mode & 0o777) == "0o600"
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_invalid_base_url_is_rejected_without_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        error = await send_and_read(writer, reader, {
            "type": "set_settings",
            "preset": "custom",
            "base_url": "javascript:alert(1)",
            "model": "Z",
        }, "error")
        assert error["code"] == "invalid_settings"
        assert not (tmp_path / ".config" / "arviine" / "config.yaml").exists()
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_corrupt_config_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    config_dir = tmp_path / ".config" / "arviine"
    config_dir.mkdir(parents=True)
    config_file = config_dir / "config.yaml"
    config_file.write_text("llm: [rusak\n", encoding="utf-8")

    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        error = await send_and_read(writer, reader, {
            "type": "set_settings", "preset": "9router", "model": "Z",
        }, "error")
        assert error["code"] == "settings_write_failed"
        assert config_file.read_text(encoding="utf-8") == "llm: [rusak\n"
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_newline_in_api_key_is_rejected(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        error = await send_and_read(writer, reader, {
            "type": "set_settings", "preset": "9router", "model": "Z",
            "api_key": "baris1\nbaris2",
        }, "error")
        assert error["code"] == "invalid_settings"
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_test_connection_success_returns_models(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    fake_client = MagicMock()
    fake_client.test_connection = AsyncMock(return_value={"ok": True, "models": ["Z", "gpt"]})
    try:
        with patch("arviine.core.server.LLMClient", return_value=fake_client):
            result = await send_and_read(writer, reader, {
                "type": "test_connection", "preset": "9router", "model": "Z",
            }, "connection_ok")
        assert result["models"] == ["Z", "gpt"]
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task


@pytest.mark.asyncio
async def test_test_connection_failure_never_echoes_key(tmp_path):
    sock = tmp_path / "core.sock"
    planner = MagicMock()
    planner.active_session_id = "sess_1"
    planner.llm.config.model = "Z"
    server = make_server(sock, planner)
    task = await start_background(server)
    reader, writer = await connect(sock)
    try:
        writer.write(
            b'{"type":"test_connection","preset":"custom",'
            b'"base_url":"http://127.0.0.1:1/v1","model":"Z",'
            b'"api_key":"rahasia-test"}\n'
        )
        await writer.drain()
        while True:
            msg = json.loads(await asyncio.wait_for(reader.readline(), 3.0))
            if msg.get("type") in ("connection_failed", "connection_ok", "error"):
                break
        payload = json.dumps(msg)
        assert msg["type"] == "connection_failed"
        assert "rahasia-test" not in payload
    finally:
        writer.close()
        await writer.wait_closed()
        await server.stop()
        await task
