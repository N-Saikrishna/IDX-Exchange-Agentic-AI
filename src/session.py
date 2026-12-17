"""Per-user search sessions, stored as small JSON files.

Each skill call runs in a new process, so session state lives on disk in
data/sessions/ (git-ignored) instead of in memory. A session expires after
SESSION_TTL_SECONDS without activity.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSION_TTL_SECONDS = 2 * 60 * 60


def _dir() -> str:
    path = os.getenv("IDX_SESSION_DIR", os.path.join(ROOT, "data", "sessions"))
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def _path(user_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", user_id or "")[:64] or "default"
    return os.path.join(_dir(), f"{safe}.json")


def new_session() -> Dict[str, Any]:
    return {
        "filters": {},
        "page": 1,
        "asked": [],  # follow-up questions already asked: location, budget, preferences
        "last_total": None,
        "last_result_ids": [],
        "conversation_step": 0,
        "updated_at": time.time(),
    }


def get_session(user_id: str) -> Dict[str, Any]:
    try:
        with open(_path(user_id)) as f:
            session = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return new_session()
    if time.time() - session.get("updated_at", 0) > SESSION_TTL_SECONDS:
        return new_session()
    return session


def update_session(user_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    session = {**get_session(user_id), **updates, "updated_at": time.time()}
    path = _path(user_id)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(session, f)
    os.replace(tmp, path)
    return session


def clear_session(user_id: str) -> None:
    try:
        os.remove(_path(user_id))
    except FileNotFoundError:
        pass
