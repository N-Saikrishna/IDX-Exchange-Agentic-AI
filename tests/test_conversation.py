"""Tests for session memory (src/session.py) and multi-turn search (src/conversation.py).

Session tests are offline. Conversation tests are live: they call the LLM and MySQL.
"""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import session as session_store  # noqa: E402


@pytest.fixture(autouse=True)
def temp_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("IDX_SESSION_DIR", str(tmp_path))


# ---------- offline: session store ----------


def test_new_user_gets_empty_session():
    s = session_store.get_session("+15550001111")
    assert s["filters"] == {} and s["page"] == 1 and s["asked"] == []


def test_update_persists_and_merges():
    session_store.update_session("u1", {"filters": {"city": "Irvine"}})
    session_store.update_session("u1", {"page": 2})
    s = session_store.get_session("u1")
    assert s["filters"] == {"city": "Irvine"} and s["page"] == 2


def test_users_are_separate():
    session_store.update_session("u1", {"filters": {"city": "Irvine"}})
    assert session_store.get_session("u2")["filters"] == {}


def test_clear_session():
    session_store.update_session("u1", {"filters": {"city": "Irvine"}})
    session_store.clear_session("u1")
    assert session_store.get_session("u1")["filters"] == {}


def test_session_expires(monkeypatch):
    session_store.update_session("u1", {"filters": {"city": "Irvine"}})
    later = time.time() + session_store.SESSION_TTL_SECONDS + 1
    monkeypatch.setattr(session_store.time, "time", lambda: later)
    assert session_store.get_session("u1")["filters"] == {}


def test_user_id_cannot_escape_session_dir(tmp_path):
    session_store.update_session("../../etc/passwd", {"page": 3})
    assert os.listdir(tmp_path) == ["etcpasswd.json"]


def test_session_file_is_private(tmp_path):
    session_store.update_session("u1", {"page": 1})
    mode = os.stat(tmp_path / "u1.json").st_mode & 0o777
    assert mode == 0o600


# ---------- live: multi-turn conversations ----------


def _say(user, text):
    from conversation import handle_message

    return handle_message(user, text)


@pytest.mark.live
def test_handbook_conversation():
    """The handbook's example: city -> budget question -> type question -> results."""
    r = _say("t", "Find homes in Irvine")
    assert r["action"] == "ask" and r["question"] == "budget"

    r = _say("t", "Under $1.2M")
    assert r["action"] == "ask" and r["question"] == "preferences"
    assert r["filters"] == {"city": "Irvine", "max_price": 1200000}

    r = _say("t", "Single family with at least 3 beds")
    assert r["filters"] == {"city": "Irvine", "max_price": 1200000, "property_type": "SingleFamilyResidence", "min_beds": 3}
    assert r["total"] >= 1 and "Irvine" in r["reply"]


@pytest.mark.live
def test_refine_change_city_and_reset():
    _say("t", "3 bed condos in Irvine under 1.5M")
    r = _say("t", "what about Tustin instead")
    assert r["filters"] == {"city": "Tustin", "min_beds": 3, "property_type": "Condominium", "max_price": 1500000}

    r = _say("t", "start over")
    assert r["action"] == "reset" and r["filters"] == {}


@pytest.mark.live
def test_show_more_pages():
    r1 = _say("t", "single family homes in San Diego under 900k")
    assert r1["total"] > 5 and r1["page"] == 1
    r2 = _say("t", "show me more")
    assert r2["action"] == "more" and r2["page"] == 2
    assert r2["filters"] == r1["filters"]
    assert "Showing 6-10" in r2["reply"]


@pytest.mark.live
def test_dead_end_then_go_back():
    _say("t", "3 bed single family homes in Irvine under 1.2M")
    r = _say("t", "only ones with a pool")
    if r["total"] == 0:
        assert "go back" in r["reply"]
        r = _say("t", "go back")
        assert r["action"] == "back" and "pool" not in r["filters"]


@pytest.mark.live
def test_small_talk_is_left_to_the_agent():
    assert _say("t", "thanks!")["handled"] is False
