"""Tests for context compaction: rolling summary, safe boundaries, auto-trigger."""

import pytest
from unittest.mock import patch

from arviine.core.audit import AuditLogger
from arviine.core.config import Config
from arviine.core.context import ContextBuilder, TOOL_HISTORY_PREVIEW_CHARS
from arviine.core.llm import LLMError
from arviine.core.memory import MemoryManager
from arviine.core.planner import Planner, estimate_tokens
from arviine.core.session import SessionManager
from arviine.tools.registry import create_default_registry


def make_planner(tmp_path, history_messages=4, threshold_tokens=16000):
    """Planner terisolasi: DB sesi/memori/audit di tmp, bukan state asli user."""
    cfg = Config()
    cfg.agent.history_messages = history_messages
    cfg.agent.compact_threshold_tokens = threshold_tokens
    audit = AuditLogger(log_path=tmp_path / "audit.log")
    sm = SessionManager(db_path=tmp_path / "sessions.db")
    mm = MemoryManager(db_path=tmp_path / "memory.db")
    reg = create_default_registry(cfg, audit=audit, memory_manager=mm)
    return Planner(cfg, audit=audit, registry=reg, session_manager=sm, memory_manager=mm)


def fake_stream(text):
    """Generator stream_chat palsu yang menghasilkan satu token teks."""
    async def gen(*args, **kwargs):
        yield {"type": "token", "text": text}
    return gen


def add_turns(sm, sess_id, n):
    """Tambah n pasang user/assistant; kembalikan list id pesan."""
    ids = []
    for i in range(n):
        ids.append(sm.add_message(sess_id, sender="user", role="user", content=f"pertanyaan {i}"))
        ids.append(sm.add_message(sess_id, sender="assistant", role="assistant", content=f"jawaban {i}"))
    return ids


# --- SessionManager: ringkasan sebagai context ---

def test_summary_prepended_and_covered_messages_excluded(tmp_path):
    sm = SessionManager(db_path=tmp_path / "s.db")
    sess = sm.create_session()
    ids = add_turns(sm, sess["id"], 3)  # 6 pesan

    sm.save_summary(sess["id"], "Ringkasan lama.", covered_until_id=ids[3])

    msgs = sm.get_planner_messages(sess["id"])
    assert msgs[0]["role"] == "system"
    assert "Ringkasan lama." in msgs[0]["content"]
    assert [m["role"] for m in msgs[1:]] == ["user", "assistant"]
    # Pesan asli tidak pernah dihapus
    assert len(sm.get_ui_messages(sess["id"])) == 6


def test_slice_trims_orphan_tool_messages(tmp_path):
    sm = SessionManager(db_path=tmp_path / "s.db")
    sess = sm.create_session()
    sid = sess["id"]
    sm.add_message(sid, sender="user", role="user", content="u1")
    sm.add_message(sid, sender="assistant", role="assistant", content=None,
                   tool_calls=[{"id": "c1", "function": {"name": "get_time", "arguments": "{}"}}])
    sm.add_message(sid, sender="tool", role="tool", content="hasil 1", tool_call_id="c1", tool_name="get_time")
    sm.add_message(sid, sender="tool", role="tool", content="hasil 2", tool_call_id="c1", tool_name="get_time")
    sm.add_message(sid, sender="user", role="user", content="u2")
    sm.add_message(sid, sender="assistant", role="assistant", content="a2")

    # limit 3 -> ekor [tool, user, assistant]; tool yatim harus dibuang
    msgs = sm.get_planner_messages(sid, limit=3)
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_clear_session_removes_summary(tmp_path):
    sm = SessionManager(db_path=tmp_path / "s.db")
    sess = sm.create_session()
    ids = add_turns(sm, sess["id"], 2)
    sm.save_summary(sess["id"], "Ringkasan.", covered_until_id=ids[1])
    sm.clear_session(sess["id"])
    assert sm.get_summary(sess["id"]) is None
    assert sm.get_planner_messages(sess["id"]) == []


# --- Planner.compact_session ---

@pytest.mark.asyncio
async def test_compact_saves_rolling_summary_and_keeps_raw(tmp_path):
    planner = make_planner(tmp_path, history_messages=4)
    sid = planner.active_session_id
    ids = add_turns(planner.session_manager, sid, 5)  # 10 pesan, keep 4 -> compact 6

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("RINGKASAN: topik X")):
        res = await planner.compact_session()

    assert res["compacted"] is True
    assert res["compacted_messages"] == 6
    summary = planner.session_manager.get_summary(sid)
    assert summary["summary"] == "RINGKASAN: topik X"
    assert summary["covered_until_id"] == ids[5]
    # Pesan asli utuh; history in-memory diawali ringkasan
    assert len(planner.session_manager.get_ui_messages(sid)) == 10
    assert planner.history[0]["role"] == "system"


@pytest.mark.asyncio
async def test_compact_boundary_never_splits_tool_pair(tmp_path):
    planner = make_planner(tmp_path, history_messages=4)
    sm = planner.session_manager
    sid = planner.active_session_id
    sm.add_message(sid, sender="user", role="user", content="u1")
    sm.add_message(sid, sender="assistant", role="assistant", content="a1")
    sm.add_message(sid, sender="user", role="user", content="u2")
    sm.add_message(sid, sender="assistant", role="assistant", content=None,
                   tool_calls=[{"id": "c1", "function": {"name": "get_time", "arguments": "{}"}}])
    sm.add_message(sid, sender="tool", role="tool", content="t1", tool_call_id="c1", tool_name="get_time")
    sm.add_message(sid, sender="user", role="user", content="u3")
    sm.add_message(sid, sender="assistant", role="assistant", content="a3")
    sm.add_message(sid, sender="user", role="user", content="u4")
    sm.add_message(sid, sender="assistant", role="assistant", content=None,
                   tool_calls=[{"id": "c2", "function": {"name": "get_time", "arguments": "{}"}}])
    sm.add_message(sid, sender="tool", role="tool", content="t2", tool_call_id="c2", tool_name="get_time")

    # cut awal = 6 (assistant a3) -> harus maju ke user u4 (index 7)
    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("RINGKASAN")):
        res = await planner.compact_session()

    assert res["compacted_messages"] == 7
    summary = sm.get_summary(sid)
    tail = sm.get_planner_messages_after(sid, summary["covered_until_id"])
    assert [m["role"] for m in tail] == ["user", "assistant", "tool"]


@pytest.mark.asyncio
async def test_compact_noop_when_too_few_messages(tmp_path):
    planner = make_planner(tmp_path, history_messages=4)
    add_turns(planner.session_manager, planner.active_session_id, 1)  # 2 pesan < 4

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("X")):
        res = await planner.compact_session()

    assert res["compacted"] is False
    assert res["reason"] == "too_few_messages"
    assert planner.session_manager.get_summary(planner.active_session_id) is None


@pytest.mark.asyncio
async def test_compact_empty_summary_raises(tmp_path):
    planner = make_planner(tmp_path, history_messages=4)
    add_turns(planner.session_manager, planner.active_session_id, 5)

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("   ")):
        with pytest.raises(LLMError):
            await planner.compact_session()
    assert planner.session_manager.get_summary(planner.active_session_id) is None


# --- Auto-trigger ---

@pytest.mark.asyncio
async def test_auto_compact_fires_at_threshold(tmp_path):
    planner = make_planner(tmp_path, history_messages=4, threshold_tokens=10)
    add_turns(planner.session_manager, planner.active_session_id, 3)  # ~15 token >= 10

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("RINGKASAN AUTO")):
        await planner._maybe_auto_compact()

    assert planner.session_manager.get_summary(planner.active_session_id) is not None


@pytest.mark.asyncio
async def test_auto_compact_skips_below_threshold(tmp_path):
    planner = make_planner(tmp_path, history_messages=4, threshold_tokens=1000)
    add_turns(planner.session_manager, planner.active_session_id, 1)  # ~5 token < 1000

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("X")):
        await planner._maybe_auto_compact()

    assert planner.session_manager.get_summary(planner.active_session_id) is None


@pytest.mark.asyncio
async def test_auto_compact_failure_does_not_break_turn(tmp_path):
    planner = make_planner(tmp_path, history_messages=4, threshold_tokens=10)
    add_turns(planner.session_manager, planner.active_session_id, 3)

    async def failing_stream(*args, **kwargs):
        raise LLMError("llm_unreachable", "endpoint mati")
        yield  # pragma: no cover

    with patch.object(planner.llm, "stream_chat", side_effect=failing_stream):
        await planner._maybe_auto_compact()  # tidak boleh melempar

    assert planner.session_manager.get_summary(planner.active_session_id) is None


# --- Action compaction & estimasi token ---

def test_estimate_tokens_heuristic():
    assert estimate_tokens("x" * 400) == 100
    assert estimate_tokens("") == 0


@pytest.mark.asyncio
async def test_context_truncates_old_tool_results(tmp_path):
    cfg = Config()
    builder = ContextBuilder(cfg)
    long_output = "data tool " * 200  # 2000 karakter
    history = [
        {"role": "user", "content": "cek windows"},
        {"role": "tool", "tool_call_id": "c1", "name": "get_windows", "content": long_output},
        {"role": "assistant", "content": "Ada 3 window."},
    ]

    msgs = await builder.build_turn_messages(history, "lanjut", registry=None)

    tool_msg = next(m for m in msgs if m.get("role") == "tool")
    assert len(tool_msg["content"]) < len(long_output)
    assert "diringkas" in tool_msg["content"]
    # Riwayat asli tidak dimutasi
    assert history[1]["content"] == long_output
    # Pesan pendek tidak dipotong
    short_history = [{"role": "tool", "tool_call_id": "c2", "name": "get_time", "content": "12:00"}]
    msgs2 = await builder.build_turn_messages(short_history, "jam?", registry=None)
    assert msgs2[1]["content"] == "12:00"


@pytest.mark.asyncio
async def test_session_stats_show_summary(tmp_path):
    planner = make_planner(tmp_path, history_messages=4)
    add_turns(planner.session_manager, planner.active_session_id, 5)

    stats_before = planner.get_history_stats()
    assert stats_before["has_summary"] is False
    assert stats_before["summary_characters"] == 0

    with patch.object(planner.llm, "stream_chat", side_effect=fake_stream("RINGKASAN: topik X")):
        await planner.compact_session()

    stats = planner.get_history_stats()
    assert stats["has_summary"] is True
    assert stats["summary_characters"] == len("RINGKASAN: topik X")