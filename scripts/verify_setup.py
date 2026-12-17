"""Week 0 setup check: MySQL tables, sold-data date range, and OpenAI API key."""

import os
import sys

from dotenv import load_dotenv

load_dotenv()

ok = True


def report(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= passed
    print(f"[{'PASS' if passed else 'FAIL'}] {name}{' - ' + detail if detail else ''}")


# MySQL
try:
    import mysql.connector

    conn = mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE"),
    )
    cur = conn.cursor()
    for table in ("rets_property", "california_sold"):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        count = cur.fetchone()[0]
        report(f"table {table}", count > 0, f"{count:,} rows")
    cur.execute("SELECT MIN(CloseDate), MAX(CloseDate) FROM california_sold WHERE CloseDate <= CURDATE()")
    first, last = cur.fetchone()
    report("california_sold date range", bool(last), f"{first} -> {last}")
    conn.close()
except Exception as e:
    report("MySQL connection", False, str(e))

# OpenAI
try:
    from openai import OpenAI

    client = OpenAI()  # reads OPENAI_API_KEY
    emb = client.embeddings.create(model="text-embedding-3-small", input="3 bed condo in Irvine")
    report("OpenAI embeddings", True, f"dim={len(emb.data[0].embedding)}")
    resp = client.chat.completions.create(
        model="gpt-5.4-mini", messages=[{"role": "user", "content": "Reply with just: ok"}]
    )
    text = resp.choices[0].message.content or ""
    report("OpenAI generation", bool(text), text.strip())
except Exception as e:
    report("OpenAI API", False, str(e))

sys.exit(0 if ok else 1)
