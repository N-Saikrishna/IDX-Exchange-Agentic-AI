"""Tests for src/whatsapp.py: inbound cleanup, WhatsApp formatting, errors, and an end-to-end conversation."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import orchestrator  # noqa: E402
import whatsapp as wa  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("IDX_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(wa, "ERROR_LOG", str(tmp_path / "errors.log"))


# ---------- offline ----------


def test_phone_numbers_are_hashed_and_stable():
    a = wa.user_key("+1 (555) 123-4567")
    assert a == wa.user_key("15551234567") and a.startswith("wa_") and "555" not in a
    assert wa.user_key("15551234567") != wa.user_key("15551234568")
    assert wa.user_key("demo") == "demo" and wa.user_key("") == "default"


def test_clean_inbound_drops_quotes_and_media():
    msg = "[Replying to Bob id:ABC]\nold listing text\n[/Replying]\n  only condos  "
    assert wa.clean_inbound(msg) == "only condos"
    assert wa.clean_inbound("<media:image>") == ""


def test_media_and_empty_messages_get_help_without_calling_agents(monkeypatch):
    monkeypatch.setattr(orchestrator, "orchestrate", lambda *a: pytest.fail("should not route"))
    assert wa.on_whatsapp_message("<media:image>", "u")["text"] == wa.MEDIA_REPLY
    assert wa.on_whatsapp_message("   ", "u")["text"] == wa.EMPTY_REPLY


def test_format_converts_markdown():
    text = "## Results\n**DOM** is `DaysOnMarket`. See [RESO](https://dd.reso.org/x)\n\n\n\nend"
    assert wa.format_for_whatsapp(text) == ("*Results*\n*DOM* is DaysOnMarket. See RESO: https://dd.reso.org/x"
                                           "\n\nend")


def test_format_strips_emojis():
    assert wa.format_for_whatsapp("🏡 *Listings*\n💰 $1,000 | ⭐ 90/100 ✅") == "*Listings*\n$1,000 | 90/100"


def test_format_keeps_whatsapp_styles_and_cards():
    card = "1. *402 Virginia, Pasadena 91106*\n$1,250,000 | 3bd/2ba | 1,800 sqft\n_Source: MLS_"
    assert wa.format_for_whatsapp(card) == card


def test_long_reply_is_cut_on_a_card_boundary():
    cards = [f"{i}. *Home {i}*\n$1,000,000 | 3bd/2ba\n10 days on market" for i in range(1, 80)]
    out = wa.format_for_whatsapp("\n\n".join(cards), limit=1000)
    assert len(out) <= 1100 and out.endswith("Ask for more to see the rest.)_")
    body = out.rsplit("\n\n", 1)[0]
    assert body.split("\n\n")[-1].endswith("days on market")  # last card is whole


def test_errors_return_friendly_reply_and_are_logged_without_the_message(monkeypatch):
    def boom(*a):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(orchestrator, "orchestrate", boom)
    out = wa.on_whatsapp_message("homes in Irvine", "15551234567")
    assert out["text"] == wa.ERROR_REPLY and out["intent"] == "error"
    log = open(wa.ERROR_LOG).read()
    assert "database unavailable" in log and "homes in Irvine" not in log and "5551234567" not in log


def test_orchestrator_reply_is_formatted(monkeypatch):
    monkeypatch.setattr(orchestrator, "orchestrate",
                        lambda m, u: {"intent": "knowledge", "agents": ["knowledge"], "text": "**DOM** = days"})
    assert wa.on_whatsapp_message("What does DOM mean?", "u")["text"] == "*DOM* = days"


# ---------- live: an end-to-end WhatsApp conversation (OpenAI + MySQL) ----------


@pytest.mark.live
@pytest.mark.db
def test_whatsapp_conversation_end_to_end():
    user = "15550000001"
    steps = [
        ("3 bed homes in Irvine under $1.5M", "search", "Found"),
        ("only with a pool", "search", "Found"),
        ("Is Irvine a seller's market?", "market", "Irvine market"),
        ("show me homes like the 1st one", "recommend", "Homes like"),
        ("What does DOM mean?", "knowledge", "days on market"),
    ]
    for message, agent, expected in steps:
        out = wa.on_whatsapp_message(message, user)
        assert out["agents"] == [agent], (message, out["agents"])
        assert expected.lower() in out["text"].lower(), (message, out["text"][:300])
        assert "**" not in out["text"] and "`" not in out["text"] and len(out["text"]) <= wa.MAX_REPLY_CHARS + 80
