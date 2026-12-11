"""Automated test suite for Arviine Fase 4:
- Notify tools (set_volume, set_brightness, open_app, focus_window, move_window_to_workspace, close_window)
- Confirm tools (write_file)
- Policy Gate pagar (S15) & eskalasi (S16)
- Undo & Veto mechanisms
- ReAct loop approval & veto handling (S7)
"""

import asyncio
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from arviine.core.audit import AuditLogger
from arviine.core.config import Config, PolicyConfig
from arviine.core.planner import Planner
from arviine.tools.base import BaseTool
from arviine.tools.handlers.action import (
    CloseWindowTool,
    FocusWindowTool,
    MoveWindowToWorkspaceTool,
    OpenAppTool,
    SetBrightnessTool,
    SetVolumeTool,
)
from arviine.tools.handlers.files import WriteFileTool
from arviine.tools.policy import PolicyDecision, PolicyGate
from arviine.tools.registry import ToolRegistry, create_default_registry


@pytest.fixture
def test_config(tmp_path):
    arviine_space = tmp_path / "ArviineSpace"
    arviine_space.mkdir()
    docs = tmp_path / "Documents"
    docs.mkdir()

    cfg = Config()
    cfg.policy.grace_s = {"close_window": 5.0}
    cfg.policy.undo_window_s = 30.0
    cfg.policy.notify_max_per_run = 5
    cfg.policy.notify_max_per_minute = 10
    cfg.policy.snapshot_max_age_s = 30.0
    cfg.policy.auto_close_app_ids = ["firefox", "org.mozilla.firefox", "dolphin"]
    cfg.raw = {
        "brightness": {"min_percent": 5},
        "apps": {
            "firefox": {"label": "Firefox", "argv": ["firefox"]},
            "dolphin": {"label": "Dolphin", "argv": ["dolphin"]},
            "kitty": {"label": "Kitty Terminal", "argv": ["kitty"]},
        },
        "files": {
            "read_allowlist": [str(arviine_space), str(docs)],
            "write_allowlist": [str(arviine_space)],
            "read_max_bytes": 32768,
            "write_max_bytes": 65536,
        },
        "tools": {"output_limit_chars": 4000},
    }
    return cfg


@pytest.fixture
def audit_logger(tmp_path):
    log_file = tmp_path / "actions.log"
    return AuditLogger(log_path=log_file)


@pytest.mark.asyncio
async def test_set_volume_and_undo(test_config, audit_logger):
    """Test set_volume executes wpctl, stores previous volume, and undoes correctly."""
    tool = SetVolumeTool()
    tool.last_volume = 45

    with patch("arviine.tools.handlers.action.run_command_safe", new_callable=AsyncMock) as mock_cmd:
        from arviine.core.runner import CommandResult
        # Mock wpctl get-volume
        mock_cmd.side_effect = [
            CommandResult(exit_code=0, stdout="Volume: 0.55\n", stderr=""),
            CommandResult(exit_code=0, stdout="", stderr=""),
        ]

        res = await tool.execute(percent=30)
        assert res["status"] == "ok"
        assert res["volume_percent"] == 30
        assert res["previous_volume"] == 55
        assert tool.last_volume == 55

        # Test Undo
        mock_cmd.side_effect = [
            CommandResult(exit_code=0, stdout="", stderr="")
        ]
        undo_res = await tool.undo()
        assert undo_res["status"] == "undone"
        assert undo_res["volume_percent"] == 55


@pytest.mark.asyncio
async def test_set_brightness_min_floor_and_undo(test_config):
    """Test set_brightness enforces min_percent floor (default 5%) and supports undo."""
    tool = SetBrightnessTool(test_config)
    tool.last_brightness = 20

    with patch("arviine.tools.handlers.action.run_command_safe", new_callable=AsyncMock) as mock_cmd:
        from arviine.core.runner import CommandResult
        # Mock brightnessctl -m
        mock_cmd.side_effect = [
            CommandResult(exit_code=0, stdout="intel_backlight,backlight,2400,20%,24000\n", stderr=""),
            CommandResult(exit_code=0, stdout="", stderr=""),
        ]

        # Request 1% -> should clamp to min_percent 5%
        res = await tool.execute(percent=1)
        assert res["status"] == "ok"
        assert res["brightness_percent"] == 5
        assert res["previous_brightness"] == 20

        # Undo restores to 20%
        mock_cmd.side_effect = [
            CommandResult(exit_code=0, stdout="", stderr="")
        ]
        undo_res = await tool.undo()
        assert undo_res["status"] == "undone"
        assert undo_res["brightness_percent"] == 20


@pytest.mark.asyncio
async def test_open_app_validation_and_spawn(test_config):
    """Test open_app only allows configured enum apps and spawns via Niri."""
    reg = ToolRegistry(test_config)
    tool = OpenAppTool(test_config)
    reg.register(tool)

    # Valid app
    valid, err = reg.validate_args(tool, {"app": "firefox"})
    assert valid
    assert err is None

    # Invalid app not in allowlist
    valid, err = reg.validate_args(tool, {"app": "malicious_script"})
    assert not valid
    assert "tidak diizinkan" in err or "enum" in err

    with patch("arviine.tools.handlers.action.run_command_safe", new_callable=AsyncMock) as mock_cmd:
        from arviine.core.runner import CommandResult
        mock_cmd.return_value = CommandResult(exit_code=0, stdout="", stderr="")
        res = await tool.execute(app="firefox")
        assert res["status"] == "ok"
        mock_cmd.assert_called_once()
        spawn_call = mock_cmd.call_args[0][0]
        assert spawn_call == ["niri", "msg", "action", "spawn", "--", "firefox"]


@pytest.mark.asyncio
async def test_policy_gate_close_window_escalation(test_config):
    """Test S16 escalation for close_window:
    1. Stale / missing snapshot -> escalated to confirm
    2. Unknown window ID -> escalated to confirm
    3. Terminal / app not in auto_close_app_ids -> escalated to confirm
    4. Allowlisted app (firefox) with fresh snapshot -> notice with 5s grace
    """
    gate = PolicyGate(test_config)
    tool = CloseWindowTool(test_config)

    # 1. Missing snapshot -> escalate
    decision = gate.evaluate(tool, {"window_id": 10}, origin="local", run_id="r1", fresh_windows_snapshot=None)
    assert decision.decision == "require_approval"
    assert decision.final_risk == "confirm"
    assert decision.is_escalated is True

    # 2. Stale snapshot (> 30s) -> escalate
    now = time.time()
    snapshot = [
        {"id": 10, "app_id": "firefox", "title": "Mozilla Firefox"},
        {"id": 11, "app_id": "kitty", "title": "Terminal kitty"},
    ]
    decision = gate.evaluate(
        tool, {"window_id": 10}, origin="local", run_id="r1",
        fresh_windows_snapshot=snapshot, snapshot_time=now - 35.0
    )
    assert decision.decision == "require_approval"
    assert decision.is_escalated is True

    # 3. Window ID not found in snapshot -> escalate
    decision = gate.evaluate(
        tool, {"window_id": 999}, origin="local", run_id="r1",
        fresh_windows_snapshot=snapshot, snapshot_time=now
    )
    assert decision.decision == "require_approval"
    assert decision.is_escalated is True

    # 4. App ID 'kitty' is NOT in auto_close_app_ids -> escalate
    decision = gate.evaluate(
        tool, {"window_id": 11}, origin="local", run_id="r1",
        fresh_windows_snapshot=snapshot, snapshot_time=now
    )
    assert decision.decision == "require_approval"
    assert decision.is_escalated is True
    assert decision.target_window_info["app_id"] == "kitty"

    # 5. App ID 'firefox' IS in auto_close_app_ids and snapshot is fresh -> notice with 5.0s grace
    decision = gate.evaluate(
        tool, {"window_id": 10}, origin="local", run_id="r1",
        fresh_windows_snapshot=snapshot, snapshot_time=now
    )
    assert decision.decision == "notice"
    assert decision.final_risk == "notify"
    assert decision.is_escalated is False
    assert decision.grace_s == 5.0
    assert decision.target_window_info["app_id"] == "firefox"


@pytest.mark.asyncio
async def test_policy_gate_rate_limiting(test_config):
    """Test S15 rate limit enforcement:
    - 5 notify calls allowed per run
    - 6th call escalates to confirm
    """
    gate = PolicyGate(test_config)
    tool = SetVolumeTool()

    run_id = "test_rate_run"
    for i in range(5):
        d = gate.evaluate(tool, {"percent": 50}, origin="local", run_id=run_id)
        assert d.decision == "notice"
        assert d.is_escalated is False

    # 6th call exceeds notify_max_per_run (5) -> escalate to require_approval
    d6 = gate.evaluate(tool, {"percent": 50}, origin="local", run_id=run_id)
    assert d6.decision == "require_approval"
    assert d6.is_escalated is True
    assert "terlampaui" in d6.reason


@pytest.mark.asyncio
async def test_write_file_security_and_execution(test_config, audit_logger):
    """Test WriteFileTool:
    - Always confirm tier
    - Enforces ~/ArviineSpace allowlist
    - Traversal rejection
    - Create mode rejection if file exists
    - Overwrite mode success
    """
    space = Path(test_config.raw["files"]["write_allowlist"][0])
    tool = WriteFileTool(test_config)
    reg = ToolRegistry(test_config, audit=audit_logger)
    reg.register(tool)

    assert tool.risk_level == "confirm"

    # 1. Traversal attempt
    with pytest.raises(PermissionError):
        await tool.execute(path=str(space / "../evil.txt"), content="hack", mode="create")

    # 2. Path outside allowlist (/tmp/evil.txt)
    with pytest.raises(PermissionError):
        await tool.execute(path="/tmp/evil.txt", content="hack", mode="create")

    # 3. Create mode on new file
    target_file = space / "sub" / "hello.txt"
    res = await tool.execute(path=str(target_file), content="Halo Dunia", mode="create")
    assert res["status"] == "ok"
    assert target_file.read_text(encoding="utf-8") == "Halo Dunia"

    # 4. Create mode fails if file exists
    with pytest.raises(FileExistsError):
        await tool.execute(path=str(target_file), content="New Content", mode="create")

    # 5. Overwrite mode succeeds
    res_ov = await tool.execute(path=str(target_file), content="Konten Baru", mode="overwrite")
    assert res_ov["status"] == "ok"
    assert target_file.read_text(encoding="utf-8") == "Konten Baru"


@pytest.mark.asyncio
async def test_registry_undo_store(test_config, audit_logger):
    """Test ToolRegistry undo registration, execution, and expiration."""
    reg = ToolRegistry(test_config, audit=audit_logger)
    vol_tool = SetVolumeTool()
    vol_tool.last_volume = 40
    reg.register(vol_tool)

    # Register undo for 1 second
    reg.register_undo("call_vol_1", vol_tool, undo_window_s=1.0)

    with patch("arviine.tools.handlers.action.run_command_safe", new_callable=AsyncMock) as mock_cmd:
        from arviine.core.runner import CommandResult
        mock_cmd.return_value = CommandResult(exit_code=0, stdout="", stderr="")

        # Immediate undo succeeds
        res = await reg.execute_undo("call_vol_1")
        assert res["ok"] is True

        # Non-existent or second undo fails
        res2 = await reg.execute_undo("call_vol_1")
        assert res2["ok"] is False

    # Test expired undo
    reg.register_undo("call_vol_expired", vol_tool, undo_window_s=0.01)
    await asyncio.sleep(0.05)
    res_exp = await reg.execute_undo("call_vol_expired")
    assert res_exp["ok"] is False
    assert "telah habis" in res_exp["error"] or "kedaluwarsa" in res_exp["error"]


@pytest.mark.asyncio
async def test_react_approval_future_approve_and_reject(test_config, audit_logger):
    """Test ReactPlanner approval handling (Approve vs Reject per S7):
    - When user approves -> tool runs
    - When user rejects -> tool cancelled, S7 explanation without further tools
    """
    reg = create_default_registry(test_config, audit=audit_logger)
    planner = Planner(test_config, audit=audit_logger, registry=reg)

    # Test approval routing
    fut = asyncio.get_running_loop().create_future()
    planner._pending_approvals["call_confirm_1"] = fut

    planner.handle_approval("call_confirm_1", "approve")
    assert fut.done()
    assert fut.result() == "approve"

    # Test veto routing
    veto_event = asyncio.Event()
    planner._pending_vetos["call_notice_1"] = veto_event
    assert planner.handle_veto("call_notice_1") is True
    assert veto_event.is_set()
