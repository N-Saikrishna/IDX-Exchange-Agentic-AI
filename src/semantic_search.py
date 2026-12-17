"""Semantic property search: rank active listings by meaning, not keywords.

"charming craftsman with mountain views and character" matches listings whose
descriptions mean that, even without those exact words. Hard filters in the
same request (city, price, beds, ...) are applied first with SQL, then the
remaining listings are ranked by cosine similarity to the request.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import query  # noqa: E402
from embeddings import get_embedding, load_index  # noqa: E402
from property_search import LISTING_COLUMNS, _clean, build_where, format_listing  # noqa: E402

DEFAULT_TOP_K = 5
MAX_TOP_K = 50


def find_similar_listings(query_vec: np.ndarray, ids: np.ndarray, matrix: np.ndarray,
                          top_k: int = DEFAULT_TOP_K, allowed: Optional[set] = None) -> List[Tuple[str, float]]:
    """Top-k (listing_id, cosine similarity). `matrix` rows must be unit-normalized."""
    q = query_vec / (np.linalg.norm(query_vec) or 1)
    scores = matrix @ q.astype(np.float32)
    if allowed is not None:
        mask = np.isin(ids, np.array(sorted(allowed)))
        scores = np.where(mask, scores, -np.inf)
    k = min(top_k, int(np.isfinite(scores).sum()))
    if k <= 0:
        return []
    top = np.argpartition(-scores, k - 1)[:k]
    top = top[np.argsort(-scores[top])]
    return [(str(ids[i]), float(scores[i])) for i in top]


def _candidate_ids(filters: Dict[str, Any]) -> Optional[set]:
    """Listing IDs passing the hard filters (IDs only; never sent to the user). None = no filters."""
    if not filters:
        return None
    where, params = build_where(filters)
    return {str(r["L_ListingID"]) for r in query(f"SELECT L_ListingID FROM rets_property WHERE {where}", params)}


def _fetch(listing_ids: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    if not listing_ids:
        return {}
    marks = ",".join(["%s"] * len(listing_ids))
    rows = query(f"SELECT {LISTING_COLUMNS}, L_Remarks FROM rets_property WHERE L_ListingID IN ({marks})", list(listing_ids))
    return {str(r["L_ListingID"]): r for r in rows}


def semantic_search(text: str, top_k: int = DEFAULT_TOP_K, use_filters: bool = True) -> Dict[str, Any]:
    from nl_parser import parse_property_query

    top_k = max(1, min(int(top_k), MAX_TOP_K))
    parsed = parse_property_query(text) if use_filters else {"filters": {}, "warnings": []}
    filters = parsed["filters"]
    allowed = _candidate_ids(filters)

    ids, matrix = load_index()
    matches = find_similar_listings(get_embedding(text), ids, matrix, top_k, allowed)
    rows = _fetch([m[0] for m in matches])
    listings = []
    for listing_id, score in matches:
        row = rows.get(listing_id)
        if row:
            row = _clean(row)
            row["similarity"] = round(score, 3)
            listings.append(row)
    return {"query": text, "filters": filters, "warnings": parsed["warnings"],
            "candidates": len(allowed) if allowed is not None else int(len(ids)),
            "listings": listings, "text": format_semantic(listings, filters)}


def _snippet(remarks: Optional[str], n: int = 140) -> str:
    r = " ".join((remarks or "").split())
    return (r[:n].rsplit(" ", 1)[0] + "…") if len(r) > n else r


def format_semantic(listings: List[Dict[str, Any]], filters: Dict[str, Any]) -> str:
    if not listings:
        return "No active listings match that description with those filters. Try loosening the price or location."
    head = f"Top {len(listings)} matches for your description"
    if filters.get("city"):
        head += f" in {filters['city']}"
    lines = [head + ":"]
    for i, l in enumerate(listings, 1):
        card = format_listing(i, l)
        snippet = _snippet(l.get("L_Remarks"))
        lines.append(card + (f"\n_{snippet}_" if snippet else ""))
    return "\n\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Semantic listing search. The description comes on stdin.")
    ap.add_argument("--top", type=int, default=DEFAULT_TOP_K)
    ap.add_argument("--no-filters", action="store_true", help="rank all listings, ignoring city/price/etc.")
    ap.add_argument("--user", default="default", help="sender id; results are saved so 'homes like the 2nd one' works")
    args = ap.parse_args()
    out = semantic_search(sys.stdin.read().strip(), args.top, not args.no_filters)
    from session import update_session

    update_session(args.user, {"last_result_ids": [l["L_ListingID"] for l in out["listings"]]})
    for l in out["listings"]:
        l.pop("L_Remarks", None)
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
