"""Search active listings (rets_property) and sold comps (california_sold).

Filters come from nl_parser. Every value goes into the SQL as a %s parameter;
only column names from the fixed clause table below are ever written into SQL.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import MAX_ROWS, query  # noqa: E402

# Listings under this price are timeshares or typos (e.g. a house at $1,345).
MIN_VALID_PRICE = 10_000

LISTING_COLUMNS = """
    L_ListingID, L_DisplayId, L_Address, L_City, L_Zip,
    L_SystemPrice AS price, L_Keyword2 AS beds, LM_Dec_3 AS baths,
    LM_Int2_3 AS sqft, L_Type_ AS type, L_Status AS status,
    LMD_MP_Latitude AS lat, LMD_MP_Longitude AS lng,
    YearBuilt, AssociationFee, DaysOnMarket,
    PoolPrivateYN, ViewYN, FireplaceYN, PhotoCount,
    LA1_UserFirstName, LA1_UserLastName, LO1_OrganizationName
"""

# filter key -> SQL fragment with one %s
CLAUSES = {
    "city": "L_City = %s",
    "zip": "L_Zip = %s",
    "min_price": "L_SystemPrice >= %s",
    "max_price": "L_SystemPrice <= %s",
    "min_beds": "L_Keyword2 >= %s",
    "min_baths": "LM_Dec_3 >= %s",
    "min_sqft": "LM_Int2_3 >= %s",
    "property_type": "L_Type_ = %s",
    "min_year_built": "YearBuilt >= %s",
}

SORTS = {
    "price_asc": "L_SystemPrice ASC",
    "price_desc": "L_SystemPrice DESC",
    "newest": "DaysOnMarket ASC",
}


def build_where(filters: Dict[str, Any]) -> Tuple[str, List[Any]]:
    """Return a WHERE clause and its parameters for the given filters."""
    where = ["L_Status = 'Active'", "L_SystemPrice >= %s"]
    params: List[Any] = [MIN_VALID_PRICE]

    for key, clause in CLAUSES.items():
        if filters.get(key) is not None:
            where.append(clause)
            params.append(filters[key])

    # PoolPrivateYN / ViewYN store '1' for yes, '' or NULL otherwise
    for key, column in (("pool", "PoolPrivateYN"), ("view", "ViewYN")):
        if filters.get(key) is True:
            where.append(f"{column} = '1'")
        elif filters.get(key) is False:
            where.append(f"({column} IS NULL OR {column} <> '1')")

    if filters.get("max_hoa") is not None:
        if filters["max_hoa"] == 0:
            where.append("(AssociationFee IS NULL OR AssociationFee = 0)")
        else:
            where.append("(AssociationFee IS NULL OR AssociationFee <= %s)")
            params.append(filters["max_hoa"])

    return " AND ".join(where), params


def search_active_listings(
    filters: Dict[str, Any], page: int = 1, limit: int = 5, sort: str = "price_asc"
) -> Dict[str, Any]:
    limit = max(1, min(int(limit), MAX_ROWS))
    page = max(1, int(page))
    order = SORTS.get(sort, SORTS["price_asc"])
    where, params = build_where(filters)

    total = query(f"SELECT COUNT(*) AS n FROM rets_property WHERE {where}", params)[0]["n"]
    rows = query(
        f"SELECT {LISTING_COLUMNS} FROM rets_property WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s",
        params + [limit, (page - 1) * limit],
    )
    return {
        "total": total,
        "page": page,
        "pages": math.ceil(total / limit) if total else 0,
        "limit": limit,
        "sort": sort if sort in SORTS else "price_asc",
        "listings": [_clean(r) for r in rows],
    }


def get_sold_comps(city: str, months: int = 12, limit: int = MAX_ROWS) -> Dict[str, Any]:
    """Residential sales in a city over the last `months` of the data, newest first, with a short summary."""
    limit = max(1, min(int(limit), MAX_ROWS))
    from market_stats import data_window

    last = data_window()[1]  # newest valid sale; the export ends in Sep 2026
    where = """City = %s
        AND PropertyType = 'Residential'
        AND CloseDate >= DATE_SUB(%s, INTERVAL %s MONTH)
        AND CloseDate <= %s"""
    params = [city, last, int(months), last]

    stats = query(
        f"""SELECT COUNT(*) AS sold_count,
                   ROUND(AVG(ClosePrice)) AS avg_close_price,
                   ROUND(AVG(DaysOnMarket), 1) AS avg_dom,
                   ROUND(AVG(ClosePrice / NULLIF(ListPrice, 0)) * 100, 1) AS list_to_close_pct
            FROM california_sold WHERE {where}""",
        params,
    )[0]
    prices = [r["ClosePrice"] for r in query(f"SELECT ClosePrice FROM california_sold WHERE {where}", params)]
    rows = query(
        f"""SELECT ListingKey, UnparsedAddress, City, PostalCode, CloseDate, ClosePrice,
                   OriginalListPrice, ListPrice, DaysOnMarket,
                   BedroomsTotal, BathroomsTotalInteger, LivingArea,
                   PropertySubType, YearBuilt, ListAgentFullName, ListOfficeName
            FROM california_sold WHERE {where}
            ORDER BY CloseDate DESC LIMIT %s""",
        params + [limit],
    )
    summary = {k: _num(v) for k, v in stats.items()}
    summary["median_close_price"] = round(statistics.median(prices)) if prices else None
    return {"city": city, "months": int(months), "summary": summary, "sales": [_clean(r) for r in rows]}


def _num(v: Any) -> Any:
    """Decimal -> int/float for JSON."""
    if v is None or isinstance(v, (int, float, str)):
        return v
    f = float(v)
    return int(f) if f.is_integer() else f


def _clean(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else _num(v)) for k, v in row.items()}


# ---------- WhatsApp formatting ----------

def _money(v: Any) -> str:
    return f"${v:,.0f}" if v else "price n/a"


def format_listing(n: int, l: Dict[str, Any]) -> str:
    beds = f"{l['beds']:g}bd" if l.get("beds") is not None else "?bd"
    baths = f"{l['baths']:g}ba" if l.get("baths") is not None else "?ba"
    sqft = f"{l['sqft']:,} sqft" if l.get("sqft") else "sqft n/a"
    address = l.get("L_Address") or "Address not listed"
    lines = [
        f"{n}. *{address}, {l.get('L_City') or ''} {l.get('L_Zip') or ''}*".rstrip(),
        f"💰 {_money(l.get('price'))} | 🛏 {beds}/{baths} | 📐 {sqft}",
        f"📅 {l.get('DaysOnMarket') if l.get('DaysOnMarket') is not None else '?'} days on market"
        f" | 📷 {l.get('PhotoCount') or 0} photos | MLS# {l.get('L_DisplayId') or 'n/a'}",
    ]
    return "\n".join(lines)


def format_results(result: Dict[str, Any]) -> str:
    if not result["total"]:
        return "No active listings match those filters. Try a higher budget, fewer beds, or a nearby city."
    start = (result["page"] - 1) * result["limit"] + 1
    end = start + len(result["listings"]) - 1
    order = {"price_asc": "cheapest first", "price_desc": "priciest first", "newest": "newest first"}[result["sort"]]
    head = f"Found {result['total']:,} active listings. Showing {start}-{end} ({order}):"
    cards = [format_listing(start + i, l) for i, l in enumerate(result["listings"])]
    tail = f"Page {result['page']} of {result['pages']}. Ask for more to see the next page." if result["page"] < result["pages"] else ""
    return "\n\n".join([head] + cards + ([tail] if tail else []))


def format_comps(comps: Dict[str, Any]) -> str:
    s = comps["summary"]
    if not s["sold_count"]:
        return f"No residential sales recorded in {comps['city']} in the last {comps['months']} months."
    lines = [
        f"*{comps['city']}: {s['sold_count']:,} homes sold in the last {comps['months']} months*",
        f"Median price {_money(s['median_close_price'])} | Average {_money(s['avg_close_price'])}",
        f"Average {s['avg_dom']} days on market | Sold at {s['list_to_close_pct']}% of list price",
        "",
        "Most recent sales:",
    ]
    for r in comps["sales"][:5]:
        beds = f"{r['BedroomsTotal']:g}bd" if r.get("BedroomsTotal") is not None else "?bd"
        lines.append(f"• {r.get('UnparsedAddress') or 'Address n/a'}: {_money(r.get('ClosePrice'))} on {r.get('CloseDate')} ({beds})")
    return "\n".join(lines)


# ---------- CLI (used by the OpenClaw skill) ----------

def main() -> None:
    ap = argparse.ArgumentParser(description="Search MLS listings or sold comps. Text comes on stdin.")
    ap.add_argument("mode", choices=["search", "comps"])
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--sort", choices=list(SORTS), default="price_asc")
    ap.add_argument("--months", type=int, default=12)
    args = ap.parse_args()
    text = sys.stdin.read().strip()

    if args.mode == "search":
        from nl_parser import parse_property_query

        parsed = parse_property_query(text)
        result = search_active_listings(parsed["filters"], args.page, args.limit, args.sort)
        out = {**parsed, **result, "text": format_results(result)}
    else:
        from nl_parser import known_cities, match_city

        city = match_city(text, known_cities()) or text
        comps = get_sold_comps(city, args.months)
        out = {**comps, "text": format_comps(comps)}

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
