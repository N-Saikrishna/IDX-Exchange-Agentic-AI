"""WhatsApp layer: clean up the incoming message, run the orchestrator, and format the reply for WhatsApp.

    echo "3 bed homes in Irvine under 1.2M" | python src/whatsapp.py --user 15551234567

OpenClaw's WhatsApp channel delivers the message to the agent, which runs this through the idx-orchestrator
skill and sends back the "text" field. OpenClaw handles the typing indicator and splits long replies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import traceback
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import ROOT  # noqa: E402

MAX_REPLY_CHARS = 3500  # WhatsApp shows long messages, but past this they are hard to read on a phone
ERROR_REPLY = "Sorry, I hit an issue. Please try again."
MEDIA_REPLY = "I can only read text messages for now. Send your question as text, e.g. \"3 bed homes in Irvine\"."
EMPTY_REPLY = "Hi! Ask me about California homes, e.g. \"3 bed homes in Irvine under $1.2M\" or \"Is Pasadena a seller's market?\""
ERROR_LOG = os.path.join(ROOT, "data", "errors.log")


# ---------- inbound ----------

def user_key(sender: str) -> str:
    """Session key for a sender. Phone numbers are hashed so they never appear in file names or logs."""
    digits = re.sub(r"\D", "", sender or "")
    if len(digits) >= 7:
        return "wa_" + hashlib.sha256(digits.encode()).hexdigest()[:16]
    return sender or "default"


def clean_inbound(message: str) -> str:
    """Drop quoted-reply blocks and stray whitespace; media-only messages become ''."""
    text = re.sub(r"\[Replying to [^\]]*\].*?\[/Replying\]", " ", message or "", flags=re.S)
    text = re.sub(r"<media:[a-z]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------- outbound ----------

def format_for_whatsapp(text: str, limit: int = MAX_REPLY_CHARS) -> str:
    """Convert leftover Markdown to WhatsApp formatting and keep the reply a readable length."""
    text = text or "No results found."
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)                       # **bold** -> *bold*
    text = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"*\1*", text)                 # headings -> bold line
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1: \2", text)   # [label](url) -> label: url
    text = re.sub(r"`([^`\n]+)`", r"\1", text)                           # inline code -> plain
    text = re.sub("[\u2600-\u27bf\u2b00-\u2bff\ufe0f\U0001F000-\U0001FFFF] ?", "", text)  # no emojis
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > limit:
        cut = text[:limit].rsplit("\n\n", 1)[0]                          # end on a whole paragraph / card
        text = cut + "\n\n_(Reply shortened. Ask for more to see the rest.)_"
    return text


def _log_error(message: str, user: str) -> None:
    os.makedirs(os.path.dirname(ERROR_LOG), exist_ok=True)
    with open(ERROR_LOG, "a") as f:
        f.write(f"{time.strftime('%F %T')} user={user} len={len(message)}\n{traceback.format_exc()}\n")


def on_whatsapp_message(message: str, sender: str = "default") -> Dict[str, Any]:
    user = user_key(sender)
    text = clean_inbound(message)
    if not text:
        reply = MEDIA_REPLY if "<media:" in (message or "") else EMPTY_REPLY
        return {"intent": "none", "agents": [], "text": reply}
    try:
        from orchestrator import orchestrate

        result = orchestrate(text, user)
        return {**{k: result.get(k) for k in ("intent", "agents", "seconds")},
                "text": format_for_whatsapp(result.get("text", ""))}
    except Exception:
        _log_error(text, user)  # the message text itself is not logged
        return {"intent": "error", "agents": [], "text": ERROR_REPLY}


def main() -> None:
    ap = argparse.ArgumentParser(description="Handle one WhatsApp message. The message comes on stdin.")
    ap.add_argument("--user", default="default", help="sender phone number or id (hashed for storage)")
    args = ap.parse_args()
    print(json.dumps(on_whatsapp_message(sys.stdin.read(), args.user), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
