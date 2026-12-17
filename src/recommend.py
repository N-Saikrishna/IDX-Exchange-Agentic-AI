"""Recommendation engine: "show me homes like this one", with a comp-checked price.

Score (out of 100), from the handbook:
  structured 60: price within $50k/$150k/$300k (20/12/5), same bedrooms (15),
                 same city (15), sq ft within 300/700 (10/5)
  semantic   40: cosine similarity of listing embeddings x 40

Each listing's price is checked against recent sales (california_sold) in the
same city with living area within 20%: median sold $/sqft x the listing's sq ft.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import query  # noqa: E402
from property_search import LISTING_COLUMNS, MIN_VALID_PRICE, _clean, _money, format_listing  # noqa: E402

TOP_K = 5
PRICE_BAND = 0.5  # candidates priced within +/-50% of the target
COMP_MONTHS = 6
COMP_AREA_BAND = 0.2
MIN_COMPS = 3
FAIR_BAND_PCT = 5.0


# ---------- scoring ----------

def structured_score(target: Dict[str, Any], candidate: Dict[str, Any]) -> float:
    """The handbook's 60-point structured similarity."""
    score = 0.0
    price_diff = abs((target.get("price") or 0) - (candidate.get("price") or 0))
    if price_diff < 50_000:
        score += 20
    elif price_diff < 150_000:
        score += 12
    elif price_diff < 300_000:
        score += 5
    if target.get("beds") is not None and target.get("beds") == candidate.get("beds"):
        score += 15
    if target.get("L_City") and target.get("L_City") == candidate.get("L_City"):
        score += 15
    if target.get("sqft") and candidate.get("sqft"):
        sqft_diff = abs(target["sqft"] - candidate["sqft"])
        if sqft_diff < 300:
            score += 10
        elif sqft_diff < 700:
            score += 5
    return score


def similarity_score(target: Dict[str, Any], candidate: Dict[str, Any], semantic_sim: float) -> float:
    return round(structured_score(target, candidate) + max(semantic_sim, 0.0) * 40, 2)


# ---------- comp validation ----------

@lru_cache(maxsize=64)
def _city_sales(city: str) -> Tuple[Tuple[str, float, float], ...]:
    """(subtype, close price, living area) for a city's sales in the last COMP_MONTHS of data.

    california_sold has no index on City, so each city is read once per process.
    """
    from market_stats import MIN_SALE_PRICE, data_window

    last = data_window()[1]
    rows = query(
        """SELECT PropertySubType, ClosePrice, LivingArea FROM california_sold
           WHERE City = %s AND PropertyType = 'Residential' AND LivingArea > 0 AND ClosePrice >= %s
             AND CloseDate > DATE_SUB(%s, INTERVAL %s MONTH) AND CloseDate <= %s""",
        [city, MIN_SALE_PRICE, last, COMP_MONTHS, last],
    )
    return tuple((r["PropertySubType"], float(r["ClosePrice"]), float(r["LivingArea"])) for r in rows)


def validate_with_comps(city: str, sqft: Optional[float], price: Optional[float],
                        property_type: Optional[str] = None) -> Dict[str, Any]:
    """Compare a list price with recent sales of similar size (+/-20%) in the same city."""
    if not city or not sqft or not price:
        return {"assessment": "not enough data", "comp_count": 0}
    lo, hi = sqft * (1 - COMP_AREA_BAND), sqft * (1 + COMP_AREA_BAND)
    sized = [(t, p, a) for t, p, a in _city_sales(city) if lo <= a <= hi]
    same_type = [x for x in sized if property_type and x[0] == property_type]
    matched_type = len(same_type) >= MIN_COMPS
    comps = same_type if matched_type else sized

    if len(comps) < MIN_COMPS:
        return {"assessment": "not enough comps", "comp_count": len(comps)}
    ppsf = statistics.median(p / a for _, p, a in comps)
    comp_price = ppsf * sqft
    delta = (price - comp_price) / comp_price * 100
    if delta > FAIR_BAND_PCT:
        assessment = "above comps"
    elif delta < -FAIR_BAND_PCT:
        assessment = "below comps"
    else:
        assessment = "in line with comps"
    return {
        "comp_price": round(comp_price),
        "list_price": round(price),
        "comp_count": len(comps),
        "comp_ppsf": round(ppsf),
        "delta_pct": round(delta, 1),
        "same_type_comps": matched_type,
        "assessment": assessment,
    }


def describe_comps(v: Dict[str, Any]) -> str:
    if v.get("assessment") in ("not enough comps", "not enough data"):
        return "Price check: not enough recent comparable sales"
    word = {"above comps": "above", "below comps": "below"}.get(v["assessment"])
    where = f"{abs(v['delta_pct'])}% {word}" if word else "in line with"
    return f"Price check: {where} {v['comp_count']} recent comps (~{_money(v['comp_price'])})"


# ---------- target lookup ----------

ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
            "fifth": 5, "5th": 5, "last": -1}


def _get_listing(where: str, params: List[Any]) -> Optional[Dict[str, Any]]:
    rows = query(f"SELECT {LISTING_COLUMNS} FROM rets_property WHERE {where} LIMIT 1", params)
    return _clean(rows[0]) if rows else None


def resolve_target(text: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Find the listing the user means: an MLS number, a position in their last results, or an address."""
    text = (text or "").strip()
    mls = re.search(r"\b(\d{7,12})\b", text)
    if mls:
        return _get_listing("(L_DisplayId = %s OR L_ListingID = %s)", [mls.group(1), mls.group(1)])

    last_ids: List[str] = []
    if user_id:
        from session import get_session

        last_ids = [str(i) for i in get_session(user_id).get("last_result_ids") or []]
    position = None
    lowered = text.lower()
    for word, n in ORDINALS.items():
        if re.search(rf"\b{word}\b", lowered):
            position = n
            break
    num = re.search(r"(?:#|number|no\.?)\s*(\d{1,2})\b", lowered)
    if num:
        position = int(num.group(1))
    if last_ids and (position is not None or not text or re.fullmatch(r"(this|that|it|this one|that one)", lowered)):
        idx = (position or 1) - 1 if position != -1 else len(last_ids) - 1
        if 0 <= idx < len(last_ids):
            return _get_listing("L_ListingID = %s", [last_ids[idx]])
        return None

    address = re.sub(r"(?i)^(homes?|houses?|places?|listings?)?\s*(like|similar to)\s+", "", text).strip(" .?!")
    if len(address) >= 5 and re.search(r"\d", address):
        street = address.split(",")[0].strip()
        return _get_listing("L_Status = 'Active' AND L_Address LIKE %s", [street + "%"])
    return None


# ---------- recommend ----------

def recommend(target: Dict[str, Any], top_k: int = TOP_K) -> Dict[str, Any]:
    from embeddings import load_index

    top_k = max(1, min(int(top_k), 50))
    price = target.get("price") or 0
    where = ["L_Status = 'Active'", "L_SystemPrice >= %s", "L_SystemPrice BETWEEN %s AND %s",
             "L_ListingID <> %s"]
    params: List[Any] = [MIN_VALID_PRICE, price * (1 - PRICE_BAND), price * (1 + PRICE_BAND), target["L_ListingID"]]
    if target.get("type"):
        where.append("L_Type_ = %s")
        params.append(target["type"])
    if target.get("L_Address"):
        where.append("NOT (L_Address <=> %s AND L_City <=> %s)")  # skip duplicate rows of the same home
        params += [target["L_Address"], target.get("L_City")]
    candidates = [_clean(r) for r in query(
        f"SELECT L_ListingID, L_SystemPrice AS price, L_Keyword2 AS beds, L_City, LM_Int2_3 AS sqft "
        f"FROM rets_property WHERE {' AND '.join(where)}", params)]

    ids, matrix = load_index()
    pos = {str(i): n for n, i in enumerate(ids)}
    t_idx = pos.get(str(target["L_ListingID"]))
    t_vec = matrix[t_idx] if t_idx is not None else None

    scored = []
    seen = set()
    for c in candidates:
        cid = str(c["L_ListingID"])
        if cid in seen:
            continue
        seen.add(cid)
        c_idx = pos.get(cid)
        sem = float(matrix[c_idx] @ t_vec) if (t_vec is not None and c_idx is not None) else 0.0
        scored.append((similarity_score(target, c, sem), structured_score(target, c), round(sem, 3), cid))
    scored.sort(key=lambda s: s[0], reverse=True)
    top = scored[:top_k]

    rows = {}
    if top:
        marks = ",".join(["%s"] * len(top))
        for r in query(f"SELECT {LISTING_COLUMNS} FROM rets_property WHERE L_ListingID IN ({marks})", [t[3] for t in top]):
            rows.setdefault(str(r["L_ListingID"]), _clean(r))

    recs = []
    for score, structured, sem, cid in top:
        row = rows.get(cid)
        if not row:
            continue
        row["score"] = score
        row["structured_score"] = structured
        row["semantic_similarity"] = sem
        row["price_check"] = validate_with_comps(row["L_City"], row.get("sqft"), row.get("price"), row.get("type"))
        recs.append(row)

    target_check = validate_with_comps(target.get("L_City"), target.get("sqft"), target.get("price"), target.get("type"))
    return {"target": {**target, "price_check": target_check}, "candidates": len(scored),
            "recommendations": recs, "text": format_recommendations(target, target_check, recs)}


def format_recommendations(target: Dict[str, Any], target_check: Dict[str, Any], recs: List[Dict[str, Any]]) -> str:
    head = (f"Homes like *{target.get('L_Address') or 'this listing'}, {target.get('L_City') or ''}* "
            f"({_money(target.get('price'))}).\n{describe_comps(target_check)}.")
    if not recs:
        return head + "\n\nNo similar active listings found in that price range."
    cards = []
    for i, r in enumerate(recs, 1):
        cards.append(f"{format_listing(i, r)}\n⭐ {r['score']:.0f}/100 match | {describe_comps(r['price_check'])}")
    return "\n\n".join([head] + cards)


def main() -> None:
    ap = argparse.ArgumentParser(description="Recommend similar listings. The target (MLS#, 'the 2nd one', or address) comes on stdin.")
    ap.add_argument("--user", default="default", help="sender id, to resolve 'the 2nd one' from their last results")
    ap.add_argument("--top", type=int, default=TOP_K)
    args = ap.parse_args()
    text = sys.stdin.read().strip()
    target = resolve_target(text, args.user)
    if not target:
        out = {"target": None, "recommendations": [],
               "text": "Which listing should I compare against? Send its MLS number or address, or search first and say \"like the 2nd one\"."}
    else:
        out = recommend(target, args.top)
        from session import update_session

        update_session(args.user, {"last_result_ids": [r["L_ListingID"] for r in out["recommendations"]]})
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
