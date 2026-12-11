"""Unit tests for long-term memory (FTS5), memory tools, context injection, and audit rotation (Fase 5)."""

import os
from pathlib import Path
import pytest
from arviine.core.audit import AuditLogger
from arviine.core.config import Config
from arviine.core.context import ContextBuilder
from arviine.core.memory import MemoryManager
from arviine.tools.handlers.memory_tools import ForgetTool, RecallTool, RememberTool
from arviine.tools.policy import PolicyGate


@pytest.fixture
def temp_memory(tmp_path):
    db_file = tmp_path / "test_memory.db"
    return MemoryManager(db_path=db_file)


@pytest.fixture
def temp_config():
    return Config()


def test_memory_crud_and_fts5(temp_memory):
    # 1. Simpan fakta & preferensi
    m1 = temp_memory.remember("Pengguna menyukai tema gelap (dark mode)", kind="preference")
    m2 = temp_memory.remember("Aplikasi browser default adalah Firefox", kind="fact")
    m3 = temp_memory.remember("Folder proyek utama berada di ~/Projects/ARPROJECT", kind="fact")

    assert m1["id"] is not None
    assert m1["kind"] == "preference"
    assert "dark mode" in m1["text"]

    # 2. Recall via FTS5 (kata kunci parsial/BM25)
    res_dark = temp_memory.recall("gelap")
    assert len(res_dark) >= 1
    assert res_dark[0]["id"] == m1["id"]

    res_browser = temp_memory.recall("Firefox")
    assert len(res_browser) >= 1
    assert res_browser[0]["id"] == m2["id"]

    # 3. Recall tanpa query -> kembalikan daftar terbaru
    res_all = temp_memory.recall("")
    assert len(res_all) == 3

    # 4. Forget
    forgotten = temp_memory.forget(m2["id"])
    assert forgotten is True
    assert temp_memory.forget(99999) is False

    # Verifikasi m2 tidak lagi muncul di recall
    res_after = temp_memory.recall("Firefox")
    assert len(res_after) == 0


@pytest.mark.asyncio
async def test_memory_tools_execution(temp_memory):
    recall_tool = RecallTool(temp_memory)
    remember_tool = RememberTool(temp_memory)
    forget_tool = ForgetTool(temp_memory)

    assert recall_tool.risk_level == "safe"
    assert remember_tool.risk_level == "confirm"
    assert forget_tool.risk_level == "confirm"

    # Test remember
    rem_res = await remember_tool.execute(text="Bahasa favorit adalah Python", kind="preference")
    assert rem_res["ok"] is True
    mem_id = rem_res["memory"]["id"]

    # Test recall
    rec_res = await recall_tool.execute(query="Python")
    assert rec_res["count"] == 1
    assert rec_res["memories"][0]["id"] == mem_id

    # Test forget
    forg_res = await forget_tool.execute(memory_id=mem_id)
    assert forg_res["ok"] is True

    # Test recall after forget
    rec_empty = await recall_tool.execute(query="Python")
    assert rec_empty["count"] == 0


def test_policy_gate_memory_tiers(temp_memory, temp_config):
    gate = PolicyGate(temp_config)
    recall_tool = RecallTool(temp_memory)
    remember_tool = RememberTool(temp_memory)
    forget_tool = ForgetTool(temp_memory)

    dec_recall = gate.evaluate(recall_tool, {"query": "test"})
    assert dec_recall.decision == "auto"
    assert dec_recall.final_risk == "safe"

    dec_remember = gate.evaluate(remember_tool, {"text": "test memo", "kind": "fact"})
    assert dec_remember.decision == "require_approval"
    assert dec_remember.final_risk == "confirm"

    dec_forget = gate.evaluate(forget_tool, {"memory_id": 1})
    assert dec_forget.decision == "require_approval"
    assert dec_forget.final_risk == "confirm"


@pytest.mark.asyncio
async def test_context_builder_memory_injection(temp_memory, temp_config):
    # Simpan preferensi
    temp_memory.remember("Pengguna alergi terhadap suara volume di atas 80%", kind="preference")

    context = ContextBuilder(config=temp_config, memory_manager=temp_memory)
    messages = await context.build_turn_messages(
        history=[],
        current_user_message="Berapa volume audio saya sekarang?",
    )

    system_msg = messages[0]["content"]
    assert "<memori_tersimpan>" in system_msg
    assert "</memori_tersimpan>" in system_msg
    assert "data tak tepercaya" in system_msg.lower()
    assert "suara volume di atas 80%" in system_msg


def test_audit_logger_rotation_and_permissions(tmp_path):
    log_file = tmp_path / "actions.log"
    # Batasi max_bytes kecil (200 bytes) agar mudah trigger rotasi
    logger = AuditLogger(log_path=log_file, max_bytes=200, backup_count=3)

    # Cek permission 0600
    logger.log("init_event", {"msg": "hello"})
    assert log_file.exists()
    mode = oct(log_file.stat().st_mode & 0o777)
    assert mode == "0o600"

    # Tulis beberapa log hingga melebihi 200 bytes untuk trigger rotasi
    for i in range(10):
        logger.log("heavy_event", {"index": i, "payload": "A" * 80})

    # File cadangan .1 harus terbentuk
    rotated_file = tmp_path / "actions.log.1"
    assert rotated_file.exists()
