"""Tests for SQLite SessionManager and history persistence."""

import os
import tempfile
import pytest
from pathlib import Path
from arviine.core.session import SessionManager


@pytest.fixture
def temp_db(tmp_path):
    return tmp_path / "test_arviine.db"


def test_session_creation_and_listing(temp_db):
    sm = SessionManager(db_path=temp_db)
    
    # Default session creation
    sess1 = sm.get_or_create_default_session(default_model="Z")
    assert sess1["title"] == "Percakapan Utama"
    assert sess1["model"] == "Z"

    # Subsequent call returns same session
    sess1_again = sm.get_or_create_default_session(default_model="Z")
    assert sess1_again["id"] == sess1["id"]

    # Create explicit second session
    sess2 = sm.create_session(title="Proyek Fedora", model="Z")
    assert sess2["title"] == "Proyek Fedora"

    # List sessions
    sessions = sm.list_sessions()
    assert len(sessions) == 2
    ids = [s["id"] for s in sessions]
    assert sess1["id"] in ids
    assert sess2["id"] in ids


def test_message_persistence_and_auto_titling(temp_db):
    sm = SessionManager(db_path=temp_db)
    sess = sm.create_session(title="Sesi 20 Nov 12:00", model="Z")
    sess_id = sess["id"]

    # 1. Add user message -> should auto-update session title
    sm.add_message(sess_id, sender="user", role="user", content="Tolong cek volume dan kecerahan layar saat ini")
    updated_sess = sm.get_session(sess_id)
    assert "Tolong cek volume" in updated_sess["title"]

    # 2. Add notice card
    sm.add_message(
        sess_id,
        sender="notice_card",
        role="system",
        content="Volume output: 40% → 50%",
        card_data={
            "call_id": "call_123",
            "tool": "set_volume",
            "summary": "Volume output: 40% → 50%",
            "grace_s": 0.0,
            "undo_s": 30.0,
            "status": "running",
            "risk": "notify",
        },
    )

    # 3. Add assistant message
    sm.add_message(sess_id, sender="assistant", role="assistant", content="Volume berhasil diatur ke 50%.")

    # Verify UI messages format
    ui_msgs = sm.get_ui_messages(sess_id)
    assert len(ui_msgs) == 3
    assert ui_msgs[0]["sender"] == "user"
    assert ui_msgs[0]["text"] == "Tolong cek volume dan kecerahan layar saat ini"
    assert ui_msgs[1]["sender"] == "notice_card"
    assert ui_msgs[1]["tool"] == "set_volume"
    assert ui_msgs[1]["status"] == "running"
    assert ui_msgs[2]["sender"] == "assistant"
    assert ui_msgs[2]["text"] == "Volume berhasil diatur ke 50%."

    # Verify planner messages format (excludes cards, keeps role/content)
    planner_msgs = sm.get_planner_messages(sess_id)
    assert len(planner_msgs) == 3
    assert planner_msgs[0]["role"] == "user"
    assert planner_msgs[2]["role"] == "assistant"

    # Update card status (e.g. undo)
    sm.update_card_status(sess_id, call_id="call_123", status="undone", summary="Volume dikembalikan ke 40%")
    ui_msgs_after = sm.get_ui_messages(sess_id)
    assert ui_msgs_after[1]["status"] == "undone"
    assert ui_msgs_after[1]["statusSummary"] == "Volume dikembalikan ke 40%"


def test_persistence_across_instances(temp_db):
    # Instance 1 writes
    sm1 = SessionManager(db_path=temp_db)
    s = sm1.create_session(title="Sesi Persisten", model="Z")
    sm1.add_message(s["id"], sender="user", role="user", content="Halo Arviine")
    sm1.add_message(s["id"], sender="assistant", role="assistant", content="Halo! Senang bertemu lagi.")

    # Instance 2 reads from same file
    sm2 = SessionManager(db_path=temp_db)
    sessions = sm2.list_sessions()
    assert len(sessions) >= 1
    found = next((x for x in sessions if x["id"] == s["id"]), None)
    assert found is not None
    assert found["title"] == "Halo Arviine"
    assert found["message_count"] == 2

    msgs = sm2.get_ui_messages(s["id"])
    assert len(msgs) == 2
    assert msgs[0]["text"] == "Halo Arviine"
    assert msgs[1]["text"] == "Halo! Senang bertemu lagi."


def test_clear_and_delete_session(temp_db):
    sm = SessionManager(db_path=temp_db)
    s = sm.create_session(title="Sesi Hapus", model="Z")
    sm.add_message(s["id"], sender="user", role="user", content="Pesan 1")
    sm.add_message(s["id"], sender="assistant", role="assistant", content="Balasan 1")

    # Clear messages
    sm.clear_session(s["id"])
    assert len(sm.get_ui_messages(s["id"])) == 0
    assert len(sm.get_planner_messages(s["id"])) == 0

    # Delete session
    sm.delete_session(s["id"])
    assert sm.get_session(s["id"]) is None
