"""MySQL access for the agents: one connection pool, parameterized queries only."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

MAX_ROWS = 50  # safety rule: never return more than 50 rows per query

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        from mysql.connector import pooling

        _pool = pooling.MySQLConnectionPool(
            pool_name="idx",
            pool_size=5,
            host=os.getenv("MYSQL_HOST", "localhost"),
            user=os.getenv("MYSQL_USER"),
            password=os.getenv("MYSQL_PASSWORD"),
            database=os.getenv("MYSQL_DATABASE"),
        )
    return _pool


def query(sql: str, params: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
    """Run a SELECT with %s placeholders and return rows as dicts."""
    conn = _get_pool().get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, tuple(params or ()))
        return cur.fetchall()
    finally:
        conn.close()  # returns the connection to the pool
