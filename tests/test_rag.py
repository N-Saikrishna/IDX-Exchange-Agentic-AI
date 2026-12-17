"""Tests for src/rag.py. Live tests need the built index (python src/rag.py build) and the OpenAI API."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from rag import chunk_document, source_paths  # noqa: E402

DOC = """# Glossary

Intro line.

## Days on market (DOM)

DOM is the number of days a listing was on the market.

## Comps

Recent similar sales.
"""


# ---------- offline ----------


def test_chunks_follow_sections_and_carry_labels():
    chunks = chunk_document("glossary.md", DOC)
    assert [c["section"] for c in chunks] == ["Glossary", "Days on market (DOM)", "Comps"]
    assert chunks[1]["text"].startswith("Glossary > Days on market (DOM)\n")
    assert all(c["source"] == "glossary.md" for c in chunks)


def test_long_sections_split_on_whole_lines():
    rows = [f"| Field{i} | some description number {i} |" for i in range(200)]
    chunks = chunk_document("schema.md", "# Schema\n\n## Table\n\n" + "\n".join(rows), limit=600)
    assert len(chunks) > 1
    for c in chunks:
        body = c["text"].split("\n")[1:]
        assert all(line in rows for line in body)  # no row cut in half
        assert len(c["text"]) <= 600 + 100
    texts = "\n".join(c["text"] for c in chunks)
    assert all(r in texts for r in rows)  # nothing lost


def test_repo_sources_exist():
    names = [os.path.basename(p) for p in source_paths()]
    for required in ("glossary.md", "schema.md", "reso_fields.md"):
        assert required in names


# ---------- live: the handbook's three test questions ----------


def _ask(q):
    from rag import rag_answer

    return rag_answer(q)


@pytest.mark.live
def test_what_does_dom_mean():
    out = _ask("What does DOM mean?")
    assert "days on market" in out["answer"].lower()
    assert any("glossary.md" in s for s in out["sources"])


@pytest.mark.live
def test_what_columns_are_in_california_sold():
    out = _ask("What columns are in california_sold?")
    for col in ("ListingKey", "ClosePrice", "CloseDate", "DaysOnMarket", "LotSizeSquareFeet"):
        assert col in out["answer"]
    assert "46" in out["answer"]


@pytest.mark.live
def test_what_is_list_to_close_ratio():
    out = _ask("What is a list-to-close ratio?")
    a = out["answer"].lower()
    assert "list" in a and ("close" in a or "sold" in a) and "100" in a


@pytest.mark.live
def test_unknown_answer_is_not_invented():
    out = _ask("What is the property tax rate in Irvine?")
    assert "don't have" in out["answer"].lower().replace("’", "'") and out["sources"] == []
