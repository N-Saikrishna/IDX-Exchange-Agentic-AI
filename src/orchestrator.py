"""Orchestrator: the single entry point that routes each message to the right agent(s).

    echo "Find me affordable homes in Pasadena and tell me whether prices are rising" | python src/orchestrator.py --user demo

One LLM call classifies the message into tasks for these agents:
  search     propertySearchAgent: listing search with filters (multi-turn), or by description (semantic)
  market     marketStatsAgent: prices, trends, and market type for a city or ZIP
  recommend  recommendationAgent: similar listings with comp-checked prices
  knowledge  ragAgent: definitions and data-field questions
  email      emailDraftAgent: drafts an email of listings or a market summary (never sends)
One task gives intent = that agent; several give intent = "mixed". Market and knowledge tasks run in
parallel with the rest; tasks that read or write the user's session run in order; email runs last so it can
use this turn's results.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nl_parser import MODEL, _client, known_cities, match_city  # noqa: E402
from session import get_session, update_session  # noqa: E402

AGENTS = ["search", "market", "recommend", "knowledge", "email"]
SESSION_AGENTS = {"search", "recommend"}  # read/write the user's session, so they run one after another
HEADERS = {"search": "🏡 *Listings*", "market": "📊 *Market*", "recommend": "🔁 *Similar homes*",
           "knowledge": "📚 *Knowledge*", "email": "✉️ *Email draft*"}
FALLBACK = ("I can help with California home listings, market trends, similar homes, real estate terms, "
            "and email summaries. Try \"3 bed homes in Irvine under $1.2M\" or \"Is San Diego a buyer's market?\"")
AFFORDABLE_WORDS = re.compile(r"(?i)\b(affordable|cheap|inexpensive|budget|starter|entry[- ]level|low[- ]cost)\b")
HAS_PRICE = re.compile(r"(?i)(\$\s*\d|\d\s*(k|m|mil|million|thousand)\b|\d{3},\d{3})")

TASK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tasks"],
    "properties": {
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["agent", "query", "descriptive", "city", "reference"],
                "properties": {
                    "agent": {"type": "string", "enum": AGENTS},
                    "query": {"type": "string"},
                    "descriptive": {"type": "boolean"},
                    "city": {"type": ["string", "null"]},
                    "reference": {"type": "string"},
                },
            },
        }
    },
}

ROUTER_PROMPT = """You route messages for a California real estate assistant that works over MLS data.
Split the user's message into one task per agent that is needed (usually one, sometimes two or three):
- search: find active listings (city/ZIP, price, beds, baths, type, pool, view, HOA...). Also follow-ups to an
  active search: adding or changing a filter ("under 900k", "only condos"), "show more", "go back", "start over".
- market: market statistics or trends for a place: prices rising or falling, median price, $/sqft, days on
  market, buyer's or seller's market, how competitive, recent sales or comps for a city.
- recommend: homes similar to a specific listing ("like the 2nd one", "similar to MLS# 123", "like 402 Virginia").
- knowledge: what a real estate term or data field means, how a metric is calculated, what columns or fields
  the data has.
- email: the user wants something emailed or an email written (listings, a market summary). If the content
  to email is new in this message ("email me a market summary for Irvine", "find condos in X and email them"),
  also add the task that produces it (market or search). "Email me those" alone needs only email.
For each task:
- query: a standalone request for that agent only, keeping every detail that agent needs (place, price, beds,
  features), with the place repeated if it was mentioned once for several tasks.
- descriptive: true only for a search described by style or feel rather than filters ("cozy craftsman with
  a big backyard near the beach"); false otherwise.
- city: the city the task is about, or null.
- reference: for recommend, the listing reference exactly as said ("2nd one", "MLS# 1173107924",
  "402 Virginia"), or "" if none. "" for other agents.
Return no tasks for greetings, thanks, or anything outside real estate.
Session context: {context}"""


# ---------- routing ----------

def _context(session: Dict[str, Any]) -> str:
    parts = []
    if session.get("filters"):
        parts.append(f"active listing search with filters {json.dumps(session['filters'])}")
    if session.get("last_result_ids"):
        parts.append(f"{len(session['last_result_ids'])} listings were just shown")
    if session.get("last_market"):
        parts.append("a market summary was just shown")
    return "; ".join(parts) or "new conversation"


def classify(message: str, session: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return {"intent": agent | "mixed" | "none", "tasks": [...]} for a message."""
    resp = _client().chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": ROUTER_PROMPT.format(context=_context(session or {}))},
            {"role": "user", "content": message},
        ],
        response_format={"type": "json_schema",
                         "json_schema": {"name": "route", "strict": True, "schema": TASK_SCHEMA}},
    )
    tasks = json.loads(resp.choices[0].message.content)["tasks"]
    seen, unique = set(), []
    for t in tasks:  # one task per agent
        if t["agent"] not in seen:
            seen.add(t["agent"])
            unique.append(t)
    intent = "none" if not unique else unique[0]["agent"] if len(unique) == 1 else "mixed"
    return {"intent": intent, "tasks": unique}


# ---------- agents ----------

def _affordable_cap(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """For "affordable homes in X" with no price, use X's median sold price as the budget."""
    if not AFFORDABLE_WORDS.search(task["query"]) or HAS_PRICE.search(task["query"]) or not task.get("city"):
        return None
    city = match_city(task["city"], known_cities())
    if not city:
        return None
    from market_stats import market_summary

    median = market_summary(city=city).get("median_close_price")
    return {"city": city, "max_price": median} if median else None


def property_search_agent(task: Dict[str, Any], user_id: str, direct: bool = False) -> Dict[str, Any]:
    if task["descriptive"]:
        from semantic_search import format_semantic, semantic_search

        out = semantic_search(task["query"], top_k=5)
        update_session(user_id, {"last_result_ids": [l["L_ListingID"] for l in out["listings"]]})
        return {"text": format_semantic(out["listings"], out["filters"]), "mode": "semantic",
                "shows_listings": bool(out["listings"])}

    from conversation import handle_message

    query, note = task["query"], ""
    cap = _affordable_cap(task)
    if cap:
        query += f" under ${cap['max_price']:,}"
        note = f"_\"Affordable\" here means at or below {cap['city']}'s median sold price, ${cap['max_price']:,}._\n\n"
    out = handle_message(user_id, query, ask_questions=not direct)
    if not out["handled"]:  # the follow-up interpreter saw no search in it
        from semantic_search import format_semantic, semantic_search

        res = semantic_search(task["query"], top_k=5)
        update_session(user_id, {"last_result_ids": [l["L_ListingID"] for l in res["listings"]]})
        return {"text": format_semantic(res["listings"], res["filters"]), "mode": "semantic",
                "shows_listings": bool(res["listings"])}
    return {"text": note + out["reply"], "mode": out["action"], "total": out.get("total"),
            "shows_listings": out["action"] != "ask" and bool(out.get("total"))}


def market_stats_agent(task: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    from market_stats import market_report

    out = market_report(task["query"])
    return {"text": out["text"], "summary": out.get("summary")}


def recommendation_agent(task: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    from recommend import recommend, resolve_target

    ref = task.get("reference") or ""
    target = resolve_target(ref or task["query"], user_id)
    note = ""
    last = get_session(user_id).get("last_result_ids") or []
    if not target and not ref and last:  # "show me similar homes" right after a search: use the first result
        target = resolve_target("1st", user_id)
        note = "_Using the 1st listing from your last results._\n\n"
    if not target:
        return {"text": "Which listing should I compare against? Send its MLS number or address, "
                        "or search first and say \"like the 2nd one\"."}
    out = recommend(target)
    update_session(user_id, {"last_result_ids": [r["L_ListingID"] for r in out["recommendations"]]})
    return {"text": note + out["text"], "shows_listings": bool(out["recommendations"])}


def rag_agent(task: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    from rag import rag_answer

    out = rag_answer(task["query"])
    return {"text": out["text"], "sources": out["sources"]}


def _plain(text: str) -> str:
    """WhatsApp formatting to plain email text."""
    text = re.sub(r"[*_]", "", text)
    text = re.sub("[☀-➿⬀-⯿️\U0001F000-\U0001FFFF] ?", "", text)  # emoji
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l.strip() for l in text.split("\n"))).strip()


def email_draft_agent(task: Dict[str, Any], user_id: str, this_turn: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Compose an email from this turn's results, or the last ones shown. Drafts only; nothing is sent."""
    session = get_session(user_id)
    parts, subject = [], []
    shown = [k for k in ("search", "recommend") if this_turn.get(k, {}).get("shows_listings")]
    if shown:
        key = shown[0]
        parts.append(_plain(this_turn[key]["text"]))
        subject.append("Listings" if key == "search" else "Similar homes")
    elif session.get("last_listings_text"):
        parts.append(_plain(session["last_listings_text"]))
        subject.append(session.get("last_listings_kind") or "Listings")
    market = this_turn.get("market", {}).get("text") or (None if parts else session.get("last_market"))
    if market:
        parts.append(_plain(market))
        subject.append("Market summary")
    if not parts:
        return {"text": "There's nothing to email yet. Search for homes or ask for a market summary first, "
                        "then say \"email me this\"."}
    city = task.get("city") or (session.get("filters") or {}).get("city")
    draft = {
        "subject": " and ".join(subject) + (f" for {city}" if city else ""),
        "body": "Hi,\n\nHere is the information you asked for.\n\n" + "\n\n".join(parts)
                + "\n\nData: California MLS listings and sales, March to September 2026. Not financial advice.\n",
        "created_at": time.time(),
        "status": "draft",
    }
    update_session(user_id, {"email_draft": draft})
    preview = draft["body"] if len(draft["body"]) <= 900 else draft["body"][:900].rsplit("\n", 1)[0] + "\n…"
    return {"text": f"Subject: {draft['subject']}\n\n{preview}\n\n_This is a draft. Nothing has been sent._",
            "draft": draft}


RUNNERS: Dict[str, Callable[[Dict[str, Any], str], Dict[str, Any]]] = {
    "search": property_search_agent,
    "market": market_stats_agent,
    "recommend": recommendation_agent,
    "knowledge": rag_agent,
}


def _safe(agent: str, fn: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    try:
        return fn()
    except Exception as e:  # one agent failing should not sink the whole reply
        print(f"{agent} agent error: {e!r}", file=sys.stderr)
        return {"text": "Sorry, I hit a problem with that part of your request. Please try again.", "error": str(e)}


# ---------- orchestrate ----------

def orchestrate(message: str, user_id: str = "default") -> Dict[str, Any]:
    started = time.time()
    session = get_session(user_id)
    route = classify(message, session)
    tasks = route["tasks"]
    if not tasks:
        return {"intent": "none", "agents": [], "text": FALLBACK, "seconds": round(time.time() - started, 1)}

    results: Dict[str, Dict[str, Any]] = {}
    parallel = [t for t in tasks if t["agent"] in ("market", "knowledge")]
    ordered = [t for t in tasks if t["agent"] in SESSION_AGENTS]

    def run_ordered() -> None:
        for t in ordered:
            if t["agent"] == "search":  # part of a mixed request: show listings rather than ask questions
                fn = lambda t=t: property_search_agent(t, user_id, direct=len(tasks) > 1)
            else:
                fn = lambda t=t: RUNNERS[t["agent"]](t, user_id)
            results[t["agent"]] = _safe(t["agent"], fn)

    with ThreadPoolExecutor(max_workers=len(parallel) + 1) as pool:
        futures = {t["agent"]: pool.submit(_safe, t["agent"], lambda t=t: RUNNERS[t["agent"]](t, user_id))
                   for t in parallel}
        seq = pool.submit(run_ordered)
        seq.result()
        for agent, f in futures.items():
            results[agent] = f.result()

    for t in tasks:
        if t["agent"] == "email":
            results["email"] = _safe("email", lambda t=t: email_draft_agent(t, user_id, results))

    remember: Dict[str, Any] = {}
    if "market" in results and "error" not in results["market"]:
        remember["last_market"] = results["market"]["text"]
    for key in ("search", "recommend"):
        if results.get(key, {}).get("shows_listings"):
            remember["last_listings_text"] = results[key]["text"]
            remember["last_listings_kind"] = "Listings" if key == "search" else "Similar homes"
    if remember:
        update_session(user_id, remember)

    order = [t["agent"] for t in tasks]
    if len(order) == 1:
        text = results[order[0]]["text"]
    else:
        text = "\n\n".join(f"{HEADERS[a]}\n{results[a]['text']}" for a in order)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)  # WhatsApp bold is *x*
    return {"intent": route["intent"], "agents": order, "tasks": tasks, "text": text,
            "seconds": round(time.time() - started, 1)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Route a message to the right agents. The message comes on stdin.")
    ap.add_argument("--user", default="default", help="sender id; keeps each user's search and results separate")
    args = ap.parse_args()
    out = orchestrate(sys.stdin.read().strip(), args.user)
    print(json.dumps({k: out[k] for k in ("intent", "agents", "text", "seconds")}, indent=2, default=str))


if __name__ == "__main__":
    main()
