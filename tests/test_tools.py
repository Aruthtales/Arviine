"""Unit tests for Fase 3 - Safe read-only tools, Registry, Schema Validation, and ReAct loop."""

import asyncio
import json
import os
from pathlib import Path
import pytest
from arviine.core.audit import AuditLogger
from arviine.core.config import Config, load_config
from arviine.tools.base import BaseTool
from arviine.tools.handlers.files import ReadFileTool
from arviine.tools.handlers.system import (
    GetBrightnessTool,
    GetTimeTool,
    GetVolumeTool,
    GetWindowsTool,
    GetWorkspacesTool,
)
from arviine.tools.registry import ToolRegistry, create_default_registry


@pytest.fixture
def test_config():
    return load_config()


@pytest.fixture
def temp_audit_logger(tmp_path):
    log_file = tmp_path / "test_actions.log"
    return AuditLogger(log_path=log_file)


@pytest.mark.asyncio
async def test_get_time():
    tool = GetTimeTool()
    res = await tool.execute()
    assert "datetime" in res
    assert "iso" in res
    assert "weekday" in res


@pytest.mark.asyncio
async def test_get_volume():
    tool = GetVolumeTool()
    res = await tool.execute()
    assert "volume_percent" in res
    assert isinstance(res["volume_percent"], int)
    assert 0 <= res["volume_percent"] <= 150
    assert "muted" in res
    assert isinstance(res["muted"], bool)


@pytest.mark.asyncio
async def test_get_brightness():
    tool = GetBrightnessTool()
    res = await tool.execute()
    assert "percent" in res
    assert isinstance(res["percent"], int)
    assert 0 <= res["percent"] <= 100


@pytest.mark.asyncio
async def test_get_windows(test_config):
    tool = GetWindowsTool(test_config)
    res = await tool.execute()
    assert isinstance(res, list)
    for w in res:
        assert "id" in w
        assert "title" in w
        assert "app_id" in w
        assert "workspace_id" in w
        assert "is_focused" in w


@pytest.mark.asyncio
async def test_get_workspaces():
    tool = GetWorkspacesTool()
    res = await tool.execute()
    assert isinstance(res, list)
    assert len(res) > 0
    for ws in res:
        assert "id" in ws
        assert "is_active" in ws
        assert "is_focused" in ws


@pytest.mark.asyncio
async def test_read_file_allowlist_success(test_config):
    tool = ReadFileTool(test_config)
    sample_path = Path(__file__).resolve().parent.parent / "workspace" / "test_sample.txt"
    res = await tool.execute(path=str(sample_path))
    assert "[UNTRUSTED_DATA:" in res
    assert "Halo dari ArviineSpace!" in res
    assert "[/UNTRUSTED_DATA]" in res


@pytest.mark.asyncio
async def test_read_file_allowlist_traversal_denied(test_config):
    tool = ReadFileTool(test_config)
    # Coba path traversal ke luar allowlist
    with pytest.raises(PermissionError) as exc_info:
        await tool.execute(path="/etc/passwd")
    assert "Akses ditolak" in str(exc_info.value)

    with pytest.raises(PermissionError) as exc_info2:
        await tool.execute(path="~/ArviineSpace/../../etc/shadow")
    assert "Akses ditolak" in str(exc_info2.value)


@pytest.mark.asyncio
async def test_registry_validation_rejects_extra_fields(test_config, temp_audit_logger):
    reg = create_default_registry(test_config, audit=temp_audit_logger)
    # get_time tidak menerima argumen apapun (additionalProperties: False)
    res = await reg.execute("get_time", {"extra_arg": "hacked"}, origin="local")
    assert not res["ok"]
    assert res["error_code"] == "tool_invalid_args"
    assert "additionalProperties: False" in res["error"]


@pytest.mark.asyncio
async def test_registry_validation_rejects_missing_required(test_config, temp_audit_logger):
    reg = create_default_registry(test_config, audit=temp_audit_logger)
    # read_file mewajibkan field 'path'
    res = await reg.execute("read_file", {}, origin="local")
    assert not res["ok"]
    assert res["error_code"] == "tool_invalid_args"
    assert "wajib diisi" in res["error"]


@pytest.mark.asyncio
async def test_registry_validation_rejects_unregistered_tool(test_config, temp_audit_logger):
    reg = create_default_registry(test_config, audit=temp_audit_logger)
    res = await reg.execute("unknown_hacker_tool", {}, origin="local")
    assert not res["ok"]
    assert res["error_code"] == "tool_invalid_args"
    assert "tidak terdaftar" in res["error"]


@pytest.mark.asyncio
async def test_registry_audit_log_written(test_config, temp_audit_logger):
    reg = create_default_registry(test_config, audit=temp_audit_logger)
    await reg.execute("get_time", {}, origin="local", run_id="test_run", call_id="c1")

    # Pastikan log ditulis
    log_path = temp_audit_logger.log_path
    assert log_path.exists()
    with open(log_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    assert len(lines) >= 1
    last_log = json.loads(lines[-1])
    assert last_log.get("event") == "tool_execution"
    assert last_log.get("tool") == "get_time"
    assert last_log.get("ok") is True
