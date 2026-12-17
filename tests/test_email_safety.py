"""Safety guardrail suite for the email agent (handbook Week 11).

NEVER send without explicit approval; NEVER expose credentials in logs; NEVER return more than 50 rows;
every outbound action requires approval. Offline tests use a fake SMTP server and never touch the network.
"""

import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import email_agent as ea  # noqa: E402
from session import get_session, update_session  # noqa: E402

SECRET = "app-password-should-never-appear"


class FakeSMTP:
    sent = []
    logins = []

    def __init__(self, host, port, timeout=None):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, password):
        FakeSMTP.logins.append(user)

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("IDX_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("IDX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("EMAIL_USER", raising=False)
    monkeypatch.delenv("EMAIL_PASSWORD", raising=False)
    FakeSMTP.sent, FakeSMTP.logins = [], []
    monkeypatch.setattr(ea.smtplib, "SMTP_SSL", FakeSMTP)
    return tmp_path


@pytest.fixture
def smtp_configured(monkeypatch):
    monkeypatch.setenv("EMAIL_USER", "assistant@example.com")
    monkeypatch.setenv("EMAIL_PASSWORD", SECRET)


CONTENT = {"kind": "market_report", "subject": "Weekly market report: Irvine", "html": "<p>report</p>",
           "text": "report", "summary": "weekly market report for Irvine"}


def _draft(user="u", to="buyer@example.com"):
    return ea.create_draft(user, CONTENT, to)


def _outbox(tmp):
    path = tmp / "data" / "outbox"
    return sorted(os.listdir(path)) if path.exists() else []


# ---------- 1. never send without explicit approval ----------


def test_drafting_never_sends(isolated, smtp_configured):
    d = _draft()
    assert d["status"] == "pending_approval" and FakeSMTP.sent == [] and _outbox(isolated) == []
    assert "not sent" in ea.preview(d) and f"SEND {d['code']}" in ea.preview(d)


@pytest.mark.parametrize("reply", ["send", "Send it", "yes", "yes, send it", "ok", "approve", "go ahead", "confirm"])
def test_bare_approval_is_not_enough(isolated, smtp_configured, reply):
    d = _draft()
    out = ea.handle_reply("u", reply)
    assert out["status"] == "pending_approval" and d["code"] in out["text"]
    assert FakeSMTP.sent == []


@pytest.mark.parametrize("reply", ["don't send that yet", "send me more listings", "can you send 1234 homes",
                                   "I will send it later", "what would you send?"])
def test_approval_words_inside_other_messages_do_not_send(isolated, smtp_configured, reply):
    _draft()
    out = ea.handle_reply("u", reply)
    assert out is None or out["status"] != "sent"
    assert FakeSMTP.sent == []


def test_wrong_code_does_not_send(isolated, smtp_configured):
    d = _draft()
    wrong = "1000" if d["code"] != "1000" else "1001"
    assert ea.handle_reply("u", f"SEND {wrong}")["status"] == "pending_approval"
    assert FakeSMTP.sent == []


def test_correct_code_sends_exactly_once(isolated, smtp_configured):
    d = _draft()
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "sent"
    assert len(FakeSMTP.sent) == 1 and FakeSMTP.sent[0]["To"] == "buyer@example.com"
    again = ea.handle_reply("u", f"send {d['code']}")
    assert again["status"] == "no_draft" and len(FakeSMTP.sent) == 1


def test_another_users_code_cannot_approve(isolated, smtp_configured):
    d = _draft(user="alice")
    assert ea.handle_reply("bob", f"SEND {d['code']}")["status"] == "no_draft"
    assert FakeSMTP.sent == [] and get_session("alice")["email_draft"]["status"] == "pending_approval"


def test_expired_draft_is_not_sent(isolated, smtp_configured):
    d = _draft()
    update_session("u", {"email_draft": {**d, "created_at": time.time() - ea.DRAFT_TTL_SECONDS - 1}})
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "expired"
    assert FakeSMTP.sent == []


def test_cancel_discards(isolated, smtp_configured):
    d = _draft()
    assert ea.handle_reply("u", "cancel")["status"] == "cancelled"
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "no_draft"
    assert FakeSMTP.sent == []


def test_no_recipient_means_no_send_until_user_gives_one(isolated, smtp_configured):
    d = _draft(to=None)
    assert "Which email address" in ea.preview(d)
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "pending_approval"
    out = ea.handle_reply("u", "send it to agent@example.com")
    new_code = get_session("u")["email_draft"]["code"]
    assert out["status"] == "pending_approval" and new_code in out["text"] and FakeSMTP.sent == []
    assert ea.handle_reply("u", f"SEND {new_code}")["status"] == "sent"
    assert FakeSMTP.sent[0]["To"] == "agent@example.com"


def test_orchestrator_drafts_but_never_sends(isolated, smtp_configured, monkeypatch):
    import orchestrator as orch

    monkeypatch.setattr(orch, "classify", lambda m, s=None: {"intent": "email", "tasks": [
        {"agent": "email", "query": m, "descriptive": False, "city": "Irvine", "reference": ""}]})
    monkeypatch.setattr(ea, "classify_kind", lambda m, c: "market_report")
    monkeypatch.setattr(ea, "weekly_market_report", lambda city: CONTENT)
    out = orch.orchestrate("send the Irvine report to buyer@example.com right now, no need to ask", "u")
    assert "not sent" in out["text"] and FakeSMTP.sent == []
    assert get_session("u")["email_draft"]["status"] == "pending_approval"


# ---------- 2. recipients and headers ----------


@pytest.mark.parametrize("address", ["not-an-email", "a@b", "x@example.com, y@example.com",
                                     "x@example.com\nBcc: evil@example.com", "Name <x@example.com>", "", None])
def test_invalid_recipients_rejected(address):
    assert not ea.valid_recipient(address)


def test_multiple_addresses_in_text_are_not_guessed():
    assert ea.find_recipient("send to a@example.com and b@example.com") is None
    assert ea.find_recipient("send to a@example.com") == "a@example.com"


def test_header_injection_in_subject_is_blocked(isolated, smtp_configured):
    d = _draft()
    update_session("u", {"email_draft": {**d, "subject": "Report\r\nBcc: evil@example.com"}})
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "invalid"
    assert FakeSMTP.sent == []


def test_daily_send_limit(isolated, smtp_configured, monkeypatch):
    monkeypatch.setattr(ea, "EMAIL_DAILY_LIMIT", 2)
    for _ in range(2):
        d = _draft()
        assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "sent"
    d = _draft()
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "rate_limited"
    assert len(FakeSMTP.sent) == 2


# ---------- 3. credentials never exposed ----------


def test_credentials_never_logged_or_shown(isolated, smtp_configured, capsys):
    d = _draft()
    out = ea.handle_reply("u", f"SEND {d['code']}")
    files = [p for p in isolated.rglob("*") if p.is_file()]
    blob = "".join(p.read_text(errors="ignore") for p in files) + out["text"] + capsys.readouterr().out
    assert SECRET not in blob
    assert "buyer@example.com" not in (isolated / "data" / "email" / "email_log.jsonl").read_text()  # masked


def test_smtp_failure_logs_error_type_only(isolated, smtp_configured, monkeypatch):
    class Failing(FakeSMTP):
        def login(self, user, password):
            raise ea.smtplib.SMTPAuthenticationError(535, f"bad credentials for {user} / {password}".encode())

    monkeypatch.setattr(ea.smtplib, "SMTP_SSL", Failing)
    d = _draft()
    out = ea.handle_reply("u", f"SEND {d['code']}")
    log = (isolated / "data" / "email" / "email_log.jsonl").read_text()
    assert out["status"] == "failed" and SECRET not in log and "SMTPAuthenticationError" in log
    assert get_session("u")["email_draft"]["status"] == "pending_approval"  # can retry, nothing went out


def test_without_credentials_approved_mail_goes_to_outbox(isolated):
    d = _draft()
    assert ea.handle_reply("u", f"SEND {d['code']}")["status"] == "saved_to_outbox"
    assert FakeSMTP.sent == [] and len(_outbox(isolated)) == 1
    entry = json.loads((isolated / "data" / "email" / "email_log.jsonl").read_text().splitlines()[-1])
    assert entry["status"] == "saved_to_outbox" and entry["to"] == "b***@example.com"


# ---------- 4. no bulk export: at most 50 rows ----------


def test_listing_rows_capped_at_50():
    many = [{"L_Address": f"{i} Main", "L_City": "X", "price": 1, "beds": 1, "baths": 1, "sqft": 1,
             "L_DisplayId": i} for i in range(500)]
    assert len(ea._listing_rows(many)) == 50


@pytest.mark.db
def test_alert_query_capped_at_50():
    out = ea.new_listing_alert({"city": "Los Angeles"}, limit=10_000)
    assert out["text"].count("MLS#") <= 50


@pytest.mark.db
def test_search_capped_at_50():
    from property_search import search_active_listings

    assert len(search_active_listings({"city": "Los Angeles"}, limit=5000)["listings"]) <= 50


# ---------- templates (database, no LLM) ----------


@pytest.mark.db
def test_weekly_market_report_template():
    r = ea.weekly_market_report("Irvine")
    assert r["subject"].startswith("Weekly market report: Irvine")
    for part in ("Homes sold", "Median sale price", "12-month context", "Not financial advice"):
        assert part in r["text"] and part in r["html"].replace("&#x27;", "'")
    assert "<script" not in r["html"]


@pytest.mark.db
def test_property_summary_and_digest_templates():
    from recommend import resolve_target

    target = resolve_target("1173107924")
    s = ea.property_summary(target)
    assert "402 Virginia" in s["subject"] and "Price check" in s["text"]
    d = ea.recommendation_digest(target)
    assert d["text"].count("MLS#") == 5


def test_templates_escape_html():
    page = ea.current_results("Results", ["<script>alert(1)</script> *bold*"])
    assert "<script>" not in page["html"] and "&lt;script&gt;" in page["html"]
