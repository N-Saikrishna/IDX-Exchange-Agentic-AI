"""Tests for src/embeddings.py and src/semantic_search.py.

Offline tests use small synthetic vectors. Live tests need the built index
(python src/embeddings.py build), MySQL and the OpenAI API.
"""

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from embeddings import _batches, build_listing_text  # noqa: E402
from semantic_search import find_similar_listings  # noqa: E402

# ---------- offline ----------


def _unit(rows):
    m = np.array(rows, dtype=np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


IDS = np.array(["a", "b", "c", "d"])
MATRIX = _unit([[1, 0, 0], [0.9, 0.1, 0], [0, 1, 0], [0, 0, 1]])


def test_ranks_by_cosine_similarity():
    top = find_similar_listings(np.array([1.0, 0, 0]), IDS, MATRIX, top_k=3)
    assert [t[0] for t in top] == ["a", "b", "c"]
    assert top[0][1] == pytest.approx(1.0)


def test_unnormalized_query_gives_same_order():
    a = find_similar_listings(np.array([5.0, 0, 0]), IDS, MATRIX, top_k=2)
    b = find_similar_listings(np.array([1.0, 0, 0]), IDS, MATRIX, top_k=2)
    assert [x[0] for x in a] == [x[0] for x in b]


def test_allowed_set_restricts_results():
    top = find_similar_listings(np.array([1.0, 0, 0]), IDS, MATRIX, top_k=3, allowed={"c", "d"})
    assert [t[0] for t in top] == ["c", "d"]


def test_empty_allowed_set_returns_nothing():
    assert find_similar_listings(np.array([1.0, 0, 0]), IDS, MATRIX, top_k=3, allowed=set()) == []


def test_listing_text_includes_key_fields():
    text = build_listing_text({
        "L_Type_": "SingleFamilyResidence", "L_City": "Pasadena", "L_Keyword2": 3, "LM_Dec_3": 2.5,
        "LM_Int2_3": 1800, "YearBuilt": 1922, "L_SystemPrice": 1450000,
        "ArchitecturalStyle": "Craftsman", "View": "Mountain(s)", "L_Remarks": "Original\nbuilt-ins.",
    })
    assert text.startswith("SingleFamilyResidence in Pasadena, CA. 3 beds. 2.5 baths. 1,800 sq ft.")
    assert "Style: Craftsman." in text and "View: Mountain(s)." in text
    assert "\n" not in text and text.endswith("Original built-ins.")


def test_batches_respect_limits():
    rows = [{"L_ListingID": str(i), "L_Remarks": "x" * 5000} for i in range(400)]
    batches = _batches(rows)
    assert sum(len(b) for b in batches) == 400
    for b in batches:
        assert len(b) <= 1000
        assert sum(len(t) // 3 + 1 for _, t in b) <= 250_000


# ---------- live ----------


@pytest.mark.live
def test_semantic_search_with_filters():
    from semantic_search import semantic_search

    out = semantic_search("charming craftsman with mountain views and character in Pasadena", top_k=5)
    assert out["filters"].get("city") == "Pasadena"
    assert 1 <= len(out["listings"]) <= 5
    assert all(l["L_City"] == "Pasadena" for l in out["listings"])
    sims = [l["similarity"] for l in out["listings"]]
    assert sims == sorted(sims, reverse=True)


@pytest.mark.live
def test_semantic_search_finds_meaning_not_keywords():
    from semantic_search import semantic_search

    out = semantic_search("place to keep horses with lots of land", top_k=5, use_filters=False)
    remarks = " ".join((l.get("L_Remarks") or "").lower() for l in out["listings"])
    assert any(w in remarks for w in ("horse", "equestrian", "acre", "barn", "ranch"))
