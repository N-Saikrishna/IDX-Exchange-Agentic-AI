"""Email agent: drafts emails from MLS data and sends them only after the user approves.

Safety rules (tested in tests/test_email_safety.py):
- Every email starts as a draft (status "pending_approval") shown to the user with a 4-digit code.
- It is sent only when the same user replies "SEND <code>" while the draft is fresh (30 minutes).
  "send", "yes" or "ok" alone are not enough. "cancel" discards the draft. A draft is sent at most once.
- One valid recipient per email; no line breaks or lists in addresses or subjects (header injection).
- At most EMAIL_DAILY_LIMIT sends per user per day. Listings in an email are capped at 50 rows.
- Credentials come from .env (EMAIL_USER, EMAIL_PASSWORD) and are never logged or shown. Without them, an
  approved email is saved to data/outbox/ instead of being sent.

Email types: weekly market report, new-listing alert for a saved search, property summary card,
recommendation digest, and "email me those" for the results just shown.

    python src/email_agent.py report --city Irvine --out /tmp/report.html   # preview the weekly report
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import secrets
import smtplib
import sys
import time
from datetime import date, timedelta
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import MAX_ROWS, ROOT, query  # noqa: E402
from session import get_session, update_session  # noqa: E402

DRAFT_TTL_SECONDS = 30 * 60
EMAIL_DAILY_LIMIT = int(os.getenv("EMAIL_DAILY_LIMIT", "10"))
ALERT_DAYS = 7
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DISCLAIMER = "Data: California MLS listings and sales (sold data March to September 2026). Not financial advice."


def _data_dir(name: str) -> str:
    path = os.path.join(os.getenv("IDX_DATA_DIR", os.path.join(ROOT, "data")), name)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


# ---------- recipients and validation ----------

def valid_recipient(address: Optional[str]) -> bool:
    """Exactly one plain address: no lists, names, or line breaks."""
    return bool(address) and len(address) <= 254 and EMAIL_RE.fullmatch(address) is not None


def find_recipient(text: str) -> Optional[str]:
    """The single email address in the user's text; None if there are none or several."""
    found = EMAIL_RE.findall(text or "")
    return found[0] if len(set(found)) == 1 else None


def _self_address() -> Optional[str]:
    addr = os.getenv("EMAIL_USER") or ""
    return addr if valid_recipient(addr) else None


def mask(address: Optional[str]) -> str:
    if not address or "@" not in address:
        return "unknown"
    name, domain = address.split("@", 1)
    return f"{name[:1]}***@{domain}"


def _subject(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).strip()[:150]


# ---------- templates (plain design, no emojis) ----------

CSS = ("font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222;max-width:640px;line-height:1.45")


def _money(v: Any) -> str:
    return f"${float(v):,.0f}" if v not in (None, "") else "n/a"


def _page(title: str, sections: List[str]) -> str:
    body = "\n".join(sections)
    return (f'<div style="{CSS}"><h2 style="margin:0 0 4px">{html.escape(title)}</h2>{body}'
            f'<p style="color:#777;font-size:12px;margin-top:24px">{html.escape(DISCLAIMER)}</p></div>')


def _table(headers: List[str], rows: List[List[str]]) -> str:
    th = "".join(f'<th align="left" style="border-bottom:1px solid #ccc;padding:4px 8px">{html.escape(h)}</th>'
                 for h in headers)
    trs = "".join("<tr>" + "".join(f'<td style="padding:4px 8px">{html.escape(str(c))}</td>' for c in r) + "</tr>"
                  for r in rows)
    return f'<table cellspacing="0" style="border-collapse:collapse;margin:8px 0">{"<tr>" + th + "</tr>"}{trs}</table>'


def _listing_rows(listings: List[Dict[str, Any]]) -> List[List[str]]:
    rows = []
    for l in listings[:MAX_ROWS]:
        beds = f"{l['beds']:g}" if l.get("beds") is not None else "?"
        baths = f"{l['baths']:g}" if l.get("baths") is not None else "?"
        rows.append([f"{l.get('L_Address') or 'Address not listed'}, {l.get('L_City') or ''}", _money(l.get("price")),
                     f"{beds} bd / {baths} ba", f"{l['sqft']:,} sqft" if l.get("sqft") else "n/a",
                     f"MLS# {l.get('L_DisplayId') or 'n/a'}"])
    return rows


def _text_table(rows: List[List[str]]) -> str:
    return "\n".join(" | ".join(r) for r in rows)


# ---------- 1. weekly market report (california_sold) ----------

def _week_sales(city: str, start: str, end: str) -> List[Dict[str, Any]]:
    from market_stats import MIN_SALE_PRICE

    return query(
        """SELECT UnparsedAddress, CloseDate, ClosePrice, ListPrice, LivingArea, DaysOnMarket, PropertySubType
           FROM california_sold
           WHERE City = %s AND PropertyType = 'Residential' AND ClosePrice >= %s
             AND CloseDate >= %s AND CloseDate <= %s""",
        [city, MIN_SALE_PRICE, start, end],
    )


def weekly_market_report(city: str) -> Dict[str, Any]:
    """The newest full week of sales for a city, compared with the week before, plus 12-month context."""
    from market_stats import _metrics, data_window, market_summary, monthly_trend, price_change

    last = date.fromisoformat(data_window()[1])
    start = last - timedelta(days=6)
    prev_start, prev_end = start - timedelta(days=7), start - timedelta(days=1)
    week = _week_sales(city, start.isoformat(), last.isoformat())
    prev = _week_sales(city, prev_start.isoformat(), prev_end.isoformat())
    w, p = _metrics(week), _metrics(prev)
    year = market_summary(city=city)
    change = price_change(monthly_trend(city=city))

    def delta(a: Optional[float], b: Optional[float]) -> str:
        return f"{(a - b) / b * 100:+.1f}%" if a and b else "n/a"

    period = f"{start:%b %d} to {last:%b %d, %Y}"
    metric_rows = [
        ["Homes sold", f"{w['sold_count']:,}", f"{p['sold_count']:,}", delta(w["sold_count"], p["sold_count"])],
        ["Median sale price", _money(w["median_close_price"]), _money(p["median_close_price"]),
         delta(w["median_close_price"], p["median_close_price"])],
        ["Median $/sqft", _money(w["median_price_per_sqft"]), _money(p["median_price_per_sqft"]),
         delta(w["median_price_per_sqft"], p["median_price_per_sqft"])],
        ["Median days on market", str(w["median_dom"] if w["median_dom"] is not None else "n/a"),
         str(p["median_dom"] if p["median_dom"] is not None else "n/a"), ""],
        ["Sold vs. list price", f"{w['list_to_close_pct']}%" if w["list_to_close_pct"] else "n/a",
         f"{p['list_to_close_pct']}%" if p["list_to_close_pct"] else "n/a", ""],
    ]
    recent = sorted(week, key=lambda r: r["CloseDate"], reverse=True)[:10]
    sale_rows = [[r["UnparsedAddress"] or "Address not listed", str(r["CloseDate"]), _money(r["ClosePrice"]),
                  f"{float(r['LivingArea']):,.0f} sqft" if r["LivingArea"] else "n/a"] for r in recent]
    context = [f"Market type: {year.get('market_type') or 'n/a'} "
               f"({year.get('months_of_inventory') or 'n/a'} months of inventory, "
               f"{year.get('active_listings', 0):,} active listings).",
               f"12-month median sale price: {_money(year.get('median_close_price'))}."]
    if change:
        context.append(f"Median price {'up' if change['pct'] >= 0 else 'down'} {abs(change['pct'])}% "
                       f"from {change['from']} to {change['to']}.")
    if w["sold_count"] < 10:
        context.append(f"Only {w['sold_count']} sales this week, so weekly changes are rough.")

    subject = _subject(f"Weekly market report: {city}, {period}")
    html_body = _page(f"{city} weekly market report", [
        f"<p style='color:#555;margin-top:0'>Week of {period}, compared with the week before.</p>",
        _table(["", "This week", "Prior week", "Change"], metric_rows),
        "<h3>12-month context</h3><ul>" + "".join(f"<li>{html.escape(c)}</li>" for c in context) + "</ul>",
        ("<h3>Recent sales this week</h3>" + _table(["Address", "Closed", "Price", "Size"], sale_rows))
        if sale_rows else "<p>No sales recorded this week.</p>",
    ])
    text_body = "\n\n".join([
        f"{city} weekly market report\nWeek of {period}, compared with the week before.",
        "\n".join(f"{r[0]}: {r[1]} (prior week {r[2]}{', ' + r[3] if r[3] else ''})" for r in metric_rows),
        "12-month context:\n" + "\n".join(f"- {c}" for c in context),
        ("Recent sales this week:\n" + _text_table(sale_rows)) if sale_rows else "No sales recorded this week.",
        DISCLAIMER,
    ])
    return {"kind": "market_report", "subject": subject, "html": html_body, "text": text_body,
            "summary": f"weekly market report for {city} ({w['sold_count']} sales, week of {period})"}


# ---------- 2. new-listing alert for a saved search (rets_property) ----------

def save_search(user_id: str, filters: Dict[str, Any]) -> None:
    path = os.path.join(_data_dir("saved_searches"), f"{re.sub(r'[^A-Za-z0-9_-]', '', user_id)[:64] or 'default'}.json")
    with open(path, "w") as f:
        json.dump({"filters": filters, "saved_at": time.time()}, f)
    os.chmod(path, 0o600)


def load_saved_search(user_id: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(_data_dir("saved_searches"), f"{re.sub(r'[^A-Za-z0-9_-]', '', user_id)[:64] or 'default'}.json")
    try:
        with open(path) as f:
            return json.load(f)["filters"]
    except (FileNotFoundError, KeyError, ValueError):
        return None


def new_listing_alert(filters: Dict[str, Any], limit: int = 10) -> Dict[str, Any]:
    """Listings matching the saved filters that have been on the market ALERT_DAYS days or less."""
    from property_search import LISTING_COLUMNS, _clean, build_where

    limit = max(1, min(int(limit), MAX_ROWS))
    where, params = build_where(filters)
    new = "DaysOnMarket BETWEEN 0 AND %s"
    total = query(f"SELECT COUNT(*) AS n FROM rets_property WHERE {where} AND {new}", params + [ALERT_DAYS])[0]["n"]
    rows = [_clean(r) for r in query(
        f"SELECT {LISTING_COLUMNS} FROM rets_property WHERE {where} AND {new} "
        f"ORDER BY DaysOnMarket, L_SystemPrice LIMIT %s", params + [ALERT_DAYS, limit])]
    place = filters.get("city") or (f"ZIP {filters['zip']}" if filters.get("zip") else "your area")
    described = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in filters.items() if v not in (None, "", False))
    subject = _subject(f"New listings in {place}: {total} in the last {ALERT_DAYS} days")
    table = _listing_rows(rows)
    shown = f"Showing the {len(rows)} newest." if total > len(rows) else ""
    html_body = _page(f"New listings in {place}", [
        f"<p style='color:#555;margin-top:0'>Saved search: {html.escape(described)}. {total} listed in the last "
        f"{ALERT_DAYS} days. {shown}</p>",
        _table(["Address", "Price", "Beds/Baths", "Size", "MLS#"], table) if table else "<p>No new matches.</p>",
    ])
    text_body = "\n\n".join([f"New listings in {place}", f"Saved search: {described}. {total} listed in the last {ALERT_DAYS} days. {shown}",
                             _text_table(table) or "No new matches.", DISCLAIMER])
    return {"kind": "listing_alert", "subject": subject, "html": html_body, "text": text_body,
            "summary": f"new-listing alert for {place} ({total} new, {len(rows)} shown)"}


# ---------- 3. property summary card ----------

def _photo_and_remarks(listing_id: Any) -> Dict[str, Any]:
    row = query("SELECT L_Photos, L_Remarks FROM rets_property WHERE L_ListingID = %s LIMIT 1", [listing_id])
    if not row:
        return {"photo": None, "remarks": ""}
    try:
        photos = json.loads(row[0]["L_Photos"] or "[]")
    except ValueError:
        photos = []
    photo = photos[0] if photos and str(photos[0]).startswith("https://") else None
    return {"photo": photo, "remarks": (row[0]["L_Remarks"] or "").strip()}


def property_summary(target: Dict[str, Any]) -> Dict[str, Any]:
    from recommend import describe_comps, validate_with_comps

    extra = _photo_and_remarks(target["L_ListingID"])
    check = validate_with_comps(target.get("L_City"), target.get("sqft"), target.get("price"), target.get("type"))
    address = f"{target.get('L_Address') or 'Address not listed'}, {target.get('L_City') or ''} {target.get('L_Zip') or ''}"
    facts = _listing_rows([target])[0]
    remarks = extra["remarks"][:400] + ("..." if len(extra["remarks"]) > 400 else "")
    comps = describe_comps(check)
    agent = " ".join(x for x in (target.get("LA1_UserFirstName"), target.get("LA1_UserLastName")) if x)
    office = target.get("LO1_OrganizationName") or ""
    subject = _subject(f"Property summary: {address.strip()}")
    sections = []
    if extra["photo"]:
        sections.append(f'<p><img src="{html.escape(extra["photo"])}" alt="Listing photo" width="600" '
                        f'style="max-width:100%;border:0"></p>')
    sections += [
        _table(["Price", "Beds/Baths", "Size", "MLS#"], [facts[1:]]),
        f"<p><b>{html.escape(comps)}.</b> Based on recent sales in {html.escape(target.get('L_City') or '')} "
        f"within 20% of this home's size.</p>",
        f"<p>{html.escape(remarks)}</p>" if remarks else "",
        f"<p style='color:#555'>Listed by {html.escape(agent)}{', ' + html.escape(office) if office else ''}. "
        f"{target.get('DaysOnMarket') if target.get('DaysOnMarket') is not None else '?'} days on market.</p>",
    ]
    html_body = _page(address.strip(), sections)
    text_body = "\n\n".join(x for x in [address.strip(), " | ".join(facts[1:]), comps + ".", remarks,
                                        f"Listed by {agent}{', ' + office if office else ''}.", DISCLAIMER] if x)
    return {"kind": "property_summary", "subject": subject, "html": html_body, "text": text_body,
            "summary": f"property summary for {address.strip()}"}


# ---------- 4. recommendation digest ----------

def recommendation_digest(target: Dict[str, Any], top_k: int = 5) -> Dict[str, Any]:
    from recommend import describe_comps, recommend

    out = recommend(target, top_k)
    recs = out["recommendations"]
    rows = [r + [f"{rec['score']:.0f}/100", describe_comps(rec["price_check"]).replace("Price check: ", "")]
            for r, rec in zip(_listing_rows(recs), recs)]
    name = f"{target.get('L_Address') or 'this listing'}, {target.get('L_City') or ''}"
    subject = _subject(f"Homes like {name}")
    html_body = _page(f"Homes like {name}", [
        f"<p style='color:#555;margin-top:0'>{len(recs)} similar active listings, scored on price, bedrooms, "
        f"location, size, and description. Price checks compare each with recent nearby sales.</p>",
        _table(["Address", "Price", "Beds/Baths", "Size", "MLS#", "Match", "Price check"], rows),
    ])
    text_body = "\n\n".join([f"Homes like {name}", _text_table(rows) or "No similar listings found.", DISCLAIMER])
    return {"kind": "recommendation_digest", "subject": subject, "html": html_body, "text": text_body,
            "summary": f"recommendation digest: {len(recs)} homes like {name}"}


# ---------- 5. "email me those": the results just shown ----------

def _plain(text: str) -> str:
    text = re.sub(r"[*_]", "", text)
    text = re.sub("[☀-➿⬀-⯿️\U0001F000-\U0001FFFF] ?", "", text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l.strip() for l in text.split("\n"))).strip()


def current_results(title: str, texts: List[str]) -> Dict[str, Any]:
    plain = "\n\n".join(_plain(t) for t in texts)
    paragraphs = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in plain.split("\n\n"))
    return {"kind": "current_results", "subject": _subject(title), "html": _page(title, [paragraphs]),
            "text": plain + "\n\n" + DISCLAIMER, "summary": title.lower()}


# ---------- drafts and approval ----------

def create_draft(user_id: str, content: Dict[str, Any], to: Optional[str]) -> Dict[str, Any]:
    """Step 1: store the email as a draft pending approval. Never sends."""
    draft = {**content, "id": secrets.token_hex(4), "code": f"{secrets.randbelow(9000) + 1000}",
             "to": to if valid_recipient(to) else None, "status": "pending_approval", "created_at": time.time()}
    update_session(user_id, {"email_draft": draft})
    return draft


def preview(draft: Dict[str, Any]) -> str:
    body = draft["text"] if len(draft["text"]) <= 1200 else draft["text"][:1200].rsplit("\n", 1)[0] + "\n..."
    head = f"*Email draft* (not sent)\nTo: {draft['to'] or 'not set yet'}\nSubject: {draft['subject']}\n\n{body}\n\n"
    if not draft["to"]:
        return head + "Which email address should I send it to? Reply with the address."
    return head + f"Reply *SEND {draft['code']}* to send it, or *CANCEL* to discard it."


def pending_draft(user_id: str) -> Optional[Dict[str, Any]]:
    draft = get_session(user_id).get("email_draft")
    if not draft or draft.get("status") != "pending_approval":
        return None
    if time.time() - draft.get("created_at", 0) > DRAFT_TTL_SECONDS:
        return None
    return draft


SEND_WITH_CODE = re.compile(r"^\s*send\s+(\d{4})\s*[.!]?\s*$", re.I)
BARE_APPROVAL = re.compile(r"^\s*(send|send it|send now|yes|yes,? send( it)?|approve|ok|okay|confirm|go ahead)\s*[.!]?\s*$", re.I)
CANCEL = re.compile(r"^\s*(cancel|discard|delete( it)?|don'?t send( it)?|do not send( it)?|no|stop)\s*[.!]?\s*$", re.I)


def handle_reply(user_id: str, message: str) -> Optional[Dict[str, Any]]:
    """Step 2: approval, cancel, or recipient for a pending draft. None means "not about the draft"."""
    draft = get_session(user_id).get("email_draft")
    if not draft or draft.get("status") != "pending_approval":
        if SEND_WITH_CODE.match(message):
            return {"text": "There's no email waiting for approval, so nothing was sent.", "status": "no_draft"}
        return None
    expired = time.time() - draft.get("created_at", 0) > DRAFT_TTL_SECONDS
    if CANCEL.match(message):
        update_session(user_id, {"email_draft": {**draft, "status": "cancelled"}})
        return {"text": "Okay, I discarded the email draft. Nothing was sent.", "status": "cancelled"}
    m = SEND_WITH_CODE.match(message)
    if m or BARE_APPROVAL.match(message):
        if expired:
            update_session(user_id, {"email_draft": {**draft, "status": "expired"}})
            return {"text": "That draft expired (drafts last 30 minutes), so nothing was sent. Ask me to draft it again.",
                    "status": "expired"}
        if not draft.get("to"):
            return {"text": "Which email address should I send it to? Reply with the address.", "status": "pending_approval"}
        if not m:
            return {"text": f"To confirm, reply *SEND {draft['code']}* (the code keeps emails from going out by "
                            "accident). Or reply *CANCEL*.", "status": "pending_approval"}
        if m.group(1) != draft["code"]:
            return {"text": f"That code doesn't match this draft, so nothing was sent. Reply *SEND {draft['code']}* "
                            "to send it, or *CANCEL*.", "status": "pending_approval"}
        return send_approved(user_id, draft)
    address = find_recipient(message)
    if address and len(message) <= 120 and not expired:
        draft = {**draft, "to": address, "code": f"{secrets.randbelow(9000) + 1000}", "created_at": time.time()}
        update_session(user_id, {"email_draft": draft})
        return {"text": f"Ready to send \"{draft['subject']}\" to {address}.\n"
                        f"Reply *SEND {draft['code']}* to send it, or *CANCEL*.", "status": "pending_approval"}
    return None


# ---------- sending ----------

def _log(entry: Dict[str, Any]) -> None:
    path = os.path.join(_data_dir("email"), "email_log.jsonl")
    with open(path, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%F %T"), **entry}) + "\n")
    os.chmod(path, 0o600)


def sends_today(user_id: str) -> int:
    path = os.path.join(_data_dir("email"), "email_log.jsonl")
    today = time.strftime("%F")
    try:
        with open(path) as f:
            rows = [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        return 0
    return sum(1 for r in rows if r.get("user") == user_id and r["ts"].startswith(today)
               and r.get("status") in ("sent", "saved_to_outbox"))


def _message(draft: Dict[str, Any], sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = draft["to"]
    msg["Subject"] = _subject(draft["subject"])
    msg.set_content(draft["text"])
    msg.add_alternative(draft["html"], subtype="html")
    return msg


def send_approved(user_id: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    """Send an approved draft over Gmail SMTP, or save it to data/outbox/ if email isn't configured."""
    if not valid_recipient(draft.get("to")) or "\n" in draft.get("subject", "") or "\r" in draft.get("subject", ""):
        return {"text": "That email address or subject isn't valid, so nothing was sent.", "status": "invalid"}
    if sends_today(user_id) >= EMAIL_DAILY_LIMIT:
        return {"text": f"You've reached today's limit of {EMAIL_DAILY_LIMIT} emails, so nothing was sent.",
                "status": "rate_limited"}
    update_session(user_id, {"email_draft": {**draft, "status": "sending"}})  # never send the same draft twice
    sender, password = os.getenv("EMAIL_USER") or "", os.getenv("EMAIL_PASSWORD") or ""
    entry = {"user": user_id, "draft": draft["id"], "kind": draft.get("kind"), "to": mask(draft["to"]),
             "subject": draft["subject"]}
    if not (sender and password):
        path = os.path.join(_data_dir("outbox"), f"{time.strftime('%Y%m%d-%H%M%S')}-{draft['id']}.eml")
        with open(path, "wb") as f:
            f.write(bytes(_message(draft, "idx-assistant@localhost")))
        os.chmod(path, 0o600)
        status, text = "saved_to_outbox", ("Approved. Email isn't connected yet, so I saved it to the outbox "
                                           "instead of sending it.")
    else:
        try:
            with smtplib.SMTP_SSL(os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com"), 465, timeout=30) as smtp:
                smtp.login(sender, password)
                smtp.send_message(_message(draft, sender))
            status, text = "sent", f"Sent \"{draft['subject']}\" to {draft['to']}."
        except Exception as e:  # log the error type only: messages can echo account details
            update_session(user_id, {"email_draft": {**draft, "status": "pending_approval"}})
            _log({**entry, "status": "failed", "error": type(e).__name__})
            return {"text": "Sorry, the email couldn't be sent. Nothing went out; you can try SEND again.",
                    "status": "failed"}
    update_session(user_id, {"email_draft": {**draft, "status": status, "sent_at": time.time()}})
    _log({**entry, "status": status})
    return {"text": text, "status": status}


# ---------- request handling (called by the orchestrator) ----------

KIND_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["kind"],
    "properties": {"kind": {"type": "string", "enum": [
        "market_report", "listing_alert", "property_summary", "recommendation_digest", "current_results"]}},
}
KIND_PROMPT = """Classify an email request for a real estate assistant:
- market_report: a market report or market summary for a place (weekly report, how the market is doing).
- listing_alert: new listings / alerts for a saved or current search ("alert me about new listings like this").
- property_summary: a summary of one specific listing ("email me the 2nd one", "send details for MLS# ...").
- recommendation_digest: homes similar to a listing ("email me homes like the 2nd one").
- current_results: whatever was just shown ("email me those", "send me these results").
Context: {context}"""


def classify_kind(message: str, context: str) -> str:
    from nl_parser import MODEL, _client

    resp = _client().chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": KIND_PROMPT.format(context=context)},
                  {"role": "user", "content": message}],
        response_format={"type": "json_schema", "json_schema": {"name": "kind", "strict": True, "schema": KIND_SCHEMA}},
    )
    return json.loads(resp.choices[0].message.content)["kind"]


def email_request(task: Dict[str, Any], user_id: str, this_turn: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Build the right email as a draft and return its preview. Never sends."""
    from nl_parser import known_cities, match_city

    message = task.get("message") or task["query"]
    session = get_session(user_id)
    shown = [k for k in ("search", "recommend", "market") if this_turn.get(k)]
    context = (f"this turn produced: {', '.join(shown) or 'nothing'}; earlier: "
               f"{'listings' if session.get('last_listings_text') else 'no listings'}, "
               f"{'a market summary' if session.get('last_market') else 'no market summary'}")
    kind = classify_kind(message, context)
    city = match_city(task["city"], known_cities()) if task.get("city") else None
    city = city or (session.get("filters") or {}).get("city")

    if kind == "market_report":
        if not city:
            return {"text": "Which city should the market report cover?"}
        content = weekly_market_report(city)
    elif kind == "listing_alert":
        filters = session.get("filters") or load_saved_search(user_id)
        if not filters:
            return {"text": "Search for homes first (e.g. \"3 bed homes in Irvine under 1.5M\"), then ask me to "
                            "email new-listing alerts for that search."}
        save_search(user_id, filters)
        content = new_listing_alert(filters)
    elif kind in ("property_summary", "recommendation_digest"):
        from recommend import resolve_target

        target = resolve_target(task.get("reference") or message, user_id) or resolve_target("1st", user_id)
        if not target:
            return {"text": "Which listing? Send its MLS number or address, or search first and say \"the 2nd one\"."}
        content = property_summary(target) if kind == "property_summary" else recommendation_digest(target)
    else:
        texts = [this_turn[k]["text"] for k in ("search", "recommend", "market") if this_turn.get(k, {}).get("text")]
        texts = texts or [t for t in (session.get("last_listings_text"), session.get("last_market")) if t]
        if not texts:
            return {"text": "There's nothing to email yet. Search for homes or ask for a market summary first."}
        content = current_results(f"Your IDX results{' for ' + city if city else ''}", texts)

    to = find_recipient(message)
    if not to and re.search(r"\b(me|myself|my email)\b", message, re.I):
        to = _self_address()
    draft = create_draft(user_id, content, to)
    return {"text": preview(draft), "draft_id": draft["id"], "kind": kind}


def main() -> None:
    ap = argparse.ArgumentParser(description="Preview email templates (nothing is sent).")
    ap.add_argument("template", choices=["report", "alert"])
    ap.add_argument("--city", required=True)
    ap.add_argument("--out", help="write the HTML here")
    args = ap.parse_args()
    content = weekly_market_report(args.city) if args.template == "report" else new_listing_alert({"city": args.city})
    if args.out:
        with open(args.out, "w") as f:
            f.write(content["html"])
    print(content["subject"] + "\n\n" + content["text"])


if __name__ == "__main__":
    main()
