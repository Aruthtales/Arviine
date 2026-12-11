import asyncio
from unittest.mock import AsyncMock, patch
import pytest
from arviine.core.audit import AuditLogger
from arviine.core.config import Config, load_config
from arviine.core.planner import Planner
from arviine.tools.registry import create_default_registry


@pytest.mark.asyncio
async def test_react_loop_max_steps_limit(tmp_path):
    cfg = load_config()
    cfg.agent.max_steps = 3  # set batas rendah 3 langkah
    audit = AuditLogger(log_path=tmp_path / "test_react_audit.log")
    reg = create_default_registry(cfg, audit=audit)
    planner = Planner(cfg, audit=audit, registry=reg)

    # Mock llm.stream_chat agar terus-menerus memanggil get_time tanpa pernah selesai
    async def infinite_tool_calls(*args, **kwargs):
        yield {
            "type": "tool_call",
            "tool_calls": [
                {
                    "id": "c_loop",
                    "function": {"name": "get_time", "arguments": "{}"},
                }
            ],
        }

    with patch.object(planner.llm, "stream_chat", side_effect=infinite_tool_calls):
        tokens = []

        async def dummy_on_token(t):
            tokens.append(t)

        async def dummy_on_state(s):
            pass

        res = await planner.execute_chat("run_limit_test", "tes batas", dummy_on_token, dummy_on_state)

        assert "batas maksimal 3 langkah" in res
        assert "get_time" in res
