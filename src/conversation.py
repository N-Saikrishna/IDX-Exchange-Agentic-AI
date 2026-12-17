"""Multi-turn property search: remembers each user's search and refines it message by message.

Flow per message:
1. Load the user's session (filters, page, questions already asked).
2. The LLM decides whether the message refines the search, starts a new one,
   asks for more results, resets, or is about something else.
3. If the search is too broad, ask one follow-up question (location, then
   budget, then property type), each at most once per search.
4. Otherwise run the search and return WhatsApp-ready listing cards.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nl_parser import interpret_followup  # noqa: E402
from property_search import format_results, search_active_listings  # noqa: E402
from session import clear_session, get_session, update_session  # noqa: E402

PAGE_SIZE = 5
BROAD_SEARCH = 50  # ask a narrowing question when more listings than this match

QUESTIONS = {
    "location": "Which city or ZIP code should I search?",
    "budget": "I found {total:,} active listings in {place}. What's your budget?",
    "preferences": "That's {total:,} listings. Any preference: condo, townhome, or single family? And how many bedrooms?",
}


def _place(filters: Dict[str, Any]) -> str:
    return filters.get("city") or (f"ZIP {filters['zip']}" if filters.get("zip") else "that area")


def _reply(user_id: str, session: Dict[str, Any], action: str, text: str, **extra: Any) -> Dict[str, Any]:
    update_session(user_id, {**session, "conversation_step": session.get("conversation_step", 0) + 1})
    return {"handled": True, "action": action, "reply": text, "filters": session["filters"], **extra}


def handle_message(user_id: str, message: str, ask_questions: bool = True) -> Dict[str, Any]:
    """ask_questions=False skips the budget/preference questions (used when a message mixes several requests)."""
    session = get_session(user_id)
    decision = interpret_followup(message, session["filters"])
    action = decision["action"]

    if action == "other":
        return {"handled": False, "action": action, "reply": None, "filters": session["filters"]}

    if action == "reset":
        clear_session(user_id)
        session = get_session(user_id)
        if not decision["filters"]:
            return _reply(user_id, session, action, "Okay, starting a fresh search. What city and budget do you have in mind?")
        action = "new"

    if action == "new":
        session.update(filters=decision["filters"], page=1, asked=[])
    elif action == "refine":
        session.update(prev_filters=session["filters"], prev_total=session.get("last_total"))
        session.update(filters=decision["filters"], page=1)
    elif action == "back":
        if not session.get("prev_filters"):
            return _reply(user_id, session, action, "There's no earlier search to go back to. What would you like to change?")
        session.update(filters=session["prev_filters"], prev_filters=None, prev_total=None, page=1)
    elif action == "more":
        if not session["filters"] or session.get("last_total") is None:
            return _reply(user_id, session, action, "There's no search to continue yet. What are you looking for?")
        if session["last_total"] == 0:
            return _reply(user_id, session, action, "That search had no matches, so there's nothing more to show. Want to loosen a filter?")
        if session["page"] * PAGE_SIZE >= session["last_total"]:
            return _reply(user_id, session, action, f"That's all {session['last_total']:,} listings for this search. Want to change any filters?")
        session["page"] += 1

    filters = session["filters"]
    warnings = decision["warnings"]
    prefix = "".join(f"Note: {w}\n\n" for w in warnings)

    if not filters.get("city") and not filters.get("zip"):
        if "location" not in session["asked"]:
            session["asked"].append("location")
            return _reply(user_id, session, "ask", prefix + QUESTIONS["location"], question="location")

    result = search_active_listings(filters, page=session["page"], limit=PAGE_SIZE)
    total = result["total"]
    session["last_total"] = total

    if ask_questions and action != "more" and total > BROAD_SEARCH:
        if filters.get("max_price") is None and "budget" not in session["asked"]:
            session["asked"].append("budget")
            text = QUESTIONS["budget"].format(total=total, place=_place(filters))
            return _reply(user_id, session, "ask", prefix + text, question="budget", total=total)
        no_type = filters.get("property_type") is None and filters.get("min_beds") is None
        if no_type and "preferences" not in session["asked"]:
            session["asked"].append("preferences")
            text = QUESTIONS["preferences"].format(total=total)
            return _reply(user_id, session, "ask", prefix + text, question="preferences", total=total)

    session["last_result_ids"] = [l["L_ListingID"] for l in result["listings"]]
    text = format_results(result)
    if total == 0 and action == "refine" and session.get("prev_total"):
        text = (f"Nothing matches after that change. The previous search had {session['prev_total']:,} listings. "
                "Say \"go back\" to return to it, or change another filter.")
    return _reply(user_id, session, action, prefix + text, total=total, page=session["page"])


def main() -> None:
    ap = argparse.ArgumentParser(description="Multi-turn property search. The message comes on stdin.")
    ap.add_argument("--user", default="default", help="sender id, e.g. the WhatsApp number (optional)")
    ap.add_argument("--reset", action="store_true", help="clear this user's session and exit")
    args = ap.parse_args()
    if args.reset:
        clear_session(args.user)
        print(json.dumps({"handled": True, "action": "reset", "reply": "Search cleared."}))
        return
    print(json.dumps(handle_message(args.user, sys.stdin.read()), indent=2, default=str))


if __name__ == "__main__":
    main()
