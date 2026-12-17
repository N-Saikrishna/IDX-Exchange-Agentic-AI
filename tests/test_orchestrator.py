"""Tests for src/orchestrator.py: routing, parallel execution, merging, and a mixed-intent suite."""

import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import orchestrator as orch  # noqa: E402


@pytest.fixture(autouse=True)
def sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("IDX_SESSION_DIR", str(tmp_path))


def _task(agent, query="q", city=None, reference="", descriptive=False):
    return {"agent": agent, "query": query, "descriptive": descriptive, "city": city, "reference": reference}


def _route(monkeypatch, *tasks):
    tasks = list(tasks)
    intent = "none" if not tasks else tasks[0]["agent"] if len(tasks) == 1 else "mixed"
    monkeypatch.setattr(orch, "classify", lambda m, s=None: {"intent": intent, "tasks": tasks})


# ---------- offline: routing and merging with fake agents ----------


def test_single_agent_reply_is_unchanged(monkeypatch):
    _route(monkeypatch, _task("knowledge", "What does DOM mean?"))
    monkeypatch.setitem(orch.RUNNERS, "knowledge", lambda t, u: {"text": "DOM is days on market."})
    out = orch.orchestrate("What does DOM mean?", "u")
    assert out["intent"] == "knowledge" and out["agents"] == ["knowledge"]
    assert out["text"] == "DOM is days on market."


def test_mixed_runs_in_parallel_and_merges_in_order(monkeypatch):
    _route(monkeypatch, _task("search", "homes in Pasadena"), _task("market", "Pasadena prices"))
    running = []

    def slow(name):
        def run(t, u, **kw):
            running.append(name)
            time.sleep(0.5)
            return {"text": f"{name} result", "shows_listings": name == "search"}
        return run

    monkeypatch.setattr(orch, "property_search_agent", slow("search"))
    monkeypatch.setitem(orch.RUNNERS, "market", slow("market"))
    start = time.time()
    out = orch.orchestrate("homes in Pasadena and are prices rising", "u")
    assert time.time() - start < 0.9  # both ran at once
    assert out["intent"] == "mixed" and out["agents"] == ["search", "market"]
    assert out["text"].index("🏡 *Listings*") < out["text"].index("📊 *Market*")
    assert "search result" in out["text"] and "market result" in out["text"]


def test_session_agents_run_in_order(monkeypatch):
    _route(monkeypatch, _task("search"), _task("recommend"))
    order, lock = [], threading.Lock()

    def rec(name, delay):
        def run(t, u, **kw):
            time.sleep(delay)
            with lock:
                order.append(name)
            return {"text": name}
        return run

    monkeypatch.setattr(orch, "property_search_agent", rec("search", 0.3))
    monkeypatch.setitem(orch.RUNNERS, "recommend", rec("recommend", 0))
    orch.orchestrate("x", "u")
    assert order == ["search", "recommend"]  # recommend waits for the search results


def test_mixed_search_skips_clarifying_questions(monkeypatch):
    _route(monkeypatch, _task("search"), _task("market"))
    seen = {}

    def search(t, u, direct=False):
        seen["direct"] = direct
        return {"text": "listings"}

    monkeypatch.setattr(orch, "property_search_agent", search)
    monkeypatch.setitem(orch.RUNNERS, "market", lambda t, u: {"text": "stats"})
    orch.orchestrate("x", "u")
    assert seen["direct"] is True


def test_one_failing_agent_does_not_sink_the_reply(monkeypatch, capsys):
    _route(monkeypatch, _task("market"), _task("knowledge"))

    def boom(t, u):
        raise RuntimeError("db down")

    monkeypatch.setitem(orch.RUNNERS, "market", boom)
    monkeypatch.setitem(orch.RUNNERS, "knowledge", lambda t, u: {"text": "answer"})
    out = orch.orchestrate("x", "u")
    assert "Sorry, I hit a problem" in out["text"] and "answer" in out["text"]


def test_no_tasks_gives_help_message(monkeypatch):
    _route(monkeypatch)
    out = orch.orchestrate("hi", "u")
    assert out["intent"] == "none" and out["text"] == orch.FALLBACK


def test_email_uses_this_turns_results_and_never_sends(monkeypatch):
    from session import get_session

    _route(monkeypatch, _task("market", city="Pasadena"), _task("email", city="Pasadena"))
    monkeypatch.setitem(orch.RUNNERS, "market", lambda t, u: {"text": "📊 *Pasadena market*\n• median $1.2M"})
    out = orch.orchestrate("email me the Pasadena market", "u")
    draft = get_session("u")["email_draft"]
    assert draft["status"] == "draft" and draft["subject"] == "Market summary for Pasadena"
    assert "• median $1.2M" in draft["body"]
    assert "📊" not in draft["body"] and "*" not in draft["body"]
    assert "Nothing has been sent" in out["text"]


def test_email_with_nothing_to_send(monkeypatch):
    _route(monkeypatch, _task("email"))
    assert "nothing to email yet" in orch.orchestrate("email me", "u")["text"]


def test_failed_lookup_is_not_remembered_as_listings(monkeypatch):
    from session import get_session

    _route(monkeypatch, _task("recommend"))
    monkeypatch.setitem(orch.RUNNERS, "recommend", lambda t, u: {"text": "Which listing?", "shows_listings": False})
    orch.orchestrate("like the 2nd one", "u")
    assert "last_listings_text" not in get_session("u")


def test_whatsapp_bold():
    assert orch.re.sub(r"\*\*(.+?)\*\*", r"*\1*", "**DOM** means") == "*DOM* means"


# ---------- live: mixed-intent routing suite (OpenAI) ----------

ROUTING_CASES = [
    ("Find me affordable homes in Pasadena and tell me whether prices are rising", {"search", "market"}),
    ("3 bed homes in Irvine under $1.2M", {"search"}),
    ("Is San Diego a buyer's market?", {"market"}),
    ("What does DOM mean?", {"knowledge"}),
    ("What columns are in california_sold?", {"knowledge"}),
    ("Show me homes like MLS# 1173107924", {"recommend"}),
    ("Cozy craftsman with a big backyard in Pasadena", {"search"}),
    ("Condos in Long Beach under 700k, and what's a list-to-close ratio?", {"search", "knowledge"}),
    ("How competitive is Fremont right now and what does months of inventory mean?", {"market", "knowledge"}),
    ("Find 2 bed condos in San Jose and email them to me", {"search", "email"}),
    ("Email me a market summary for Irvine", {"market", "email"}),
    ("Thanks!", set()),
]


@pytest.mark.live
@pytest.mark.parametrize("message,expected", ROUTING_CASES)
def test_routing(message, expected):
    route = orch.classify(message)
    assert {t["agent"] for t in route["tasks"]} == expected
    assert route["intent"] == ("none" if not expected else "mixed" if len(expected) > 1 else next(iter(expected)))


@pytest.mark.live
def test_mixed_task_queries_stand_alone():
    route = orch.classify("Find me affordable homes in Pasadena and tell me whether prices are rising")
    for t in route["tasks"]:
        assert "pasadena" in t["query"].lower() and (t["city"] or "").lower() == "pasadena"


@pytest.mark.live
def test_followups_route_to_search_and_recommend():
    session = {"filters": {"city": "Irvine"}, "last_result_ids": ["1", "2", "3"]}
    assert [t["agent"] for t in orch.classify("only condos under 900k", session)["tasks"]] == ["search"]
    assert [t["agent"] for t in orch.classify("show more", session)["tasks"]] == ["search"]
    rec = orch.classify("homes like the 2nd one", session)["tasks"]
    assert [t["agent"] for t in rec] == ["recommend"] and "2nd" in rec[0]["reference"]


@pytest.mark.live
@pytest.mark.db
def test_handbook_example_end_to_end():
    out = orch.orchestrate("Find me affordable homes in Pasadena and tell me whether prices are rising", "e2e")
    assert out["intent"] == "mixed" and set(out["agents"]) == {"search", "market"}
    assert "Found" in out["text"] and "Pasadena market" in out["text"] and "Median price" in out["text"]
