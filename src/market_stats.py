"""Market analytics over california_sold, with active inventory from rets_property.

Time windows are measured back from the newest valid sale in the data, not
from today, because this export ends in September 2026. Typo rows are left
out of each metric they would distort (see the comments in _metrics).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import query  # noqa: E402

MIN_SALE_PRICE = 20_000
MIN_LIVING_AREA = 200
SMALL_SAMPLE = 10


@lru_cache(maxsize=1)
def data_window() -> Tuple[str, str]:
    """(first, last) valid CloseDate, ignoring typo dates in the future."""
    row = query(
        "SELECT MIN(CloseDate) AS first, MAX(CloseDate) AS last FROM california_sold WHERE CloseDate <= CURDATE()"
    )[0]
    return str(row["first"]), str(row["last"])


def _window_start(months: int) -> str:
    _, last = data_window()
    return str(query("SELECT DATE_SUB(%s, INTERVAL %s MONTH) AS d", [last, int(months)])[0]["d"])


def _area_where(city: Optional[str], zip_code: Optional[str], property_type: Optional[str],
                city_col: str, zip_col: str, type_col: str) -> Tuple[List[str], List[Any]]:
    where, params = [], []
    if city:
        where.append(f"{city_col} = %s")
        params.append(city)
    if zip_code:
        where.append(f"{zip_col} = %s")
        params.append(zip_code)
    if property_type:
        where.append(f"{type_col} = %s")
        params.append(property_type)
    return where, params


def _sales(city=None, zip_code=None, property_type=None, months=12) -> List[Dict[str, Any]]:
    where, params = _area_where(city, zip_code, property_type, "City", "PostalCode", "PropertySubType")
    where += ["PropertyType = 'Residential'", "ClosePrice >= %s", "CloseDate > %s", "CloseDate <= %s"]
    params += [MIN_SALE_PRICE, _window_start(months), data_window()[1]]
    return query(
        f"""SELECT CloseDate, ClosePrice, ListPrice, LivingArea, DaysOnMarket
            FROM california_sold WHERE {' AND '.join(where)}""",
        params,
    )


def _median(values: List[float]) -> Optional[float]:
    return statistics.median(values) if values else None


def _metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    prices = [float(r["ClosePrice"]) for r in rows]
    # price per sq ft only where living area is plausible
    ppsf = [float(r["ClosePrice"]) / float(r["LivingArea"]) for r in rows
            if r["LivingArea"] and float(r["LivingArea"]) >= MIN_LIVING_AREA]
    # close/list ratio only within 50%-200%; outside that it is a data-entry error
    ratios = [float(r["ClosePrice"]) / float(r["ListPrice"]) for r in rows if r["ListPrice"]]
    ratios = [x for x in ratios if 0.5 <= x <= 2]
    dom = [float(r["DaysOnMarket"]) for r in rows if r["DaysOnMarket"] is not None and r["DaysOnMarket"] >= 0]
    return {
        "sold_count": len(rows),
        "median_close_price": _round(_median(prices)),
        "avg_close_price": _round(statistics.mean(prices) if prices else None),
        "median_price_per_sqft": _round(_median(ppsf)),
        "avg_price_per_sqft": _round(statistics.mean(ppsf) if ppsf else None),
        "median_dom": _round(_median(dom)),
        "avg_dom": round(statistics.mean(dom), 1) if dom else None,
        "list_to_close_pct": round(statistics.mean(ratios) * 100, 1) if ratios else None,
        "pct_over_asking": round(sum(x > 1 for x in ratios) / len(ratios) * 100, 1) if ratios else None,
    }


def _round(v: Optional[float]) -> Optional[int]:
    return int(round(v)) if v is not None else None


def active_count(city=None, zip_code=None, property_type=None) -> int:
    where, params = _area_where(city, zip_code, property_type, "L_City", "L_Zip", "L_Type_")
    where += ["L_Status = 'Active'", "L_SystemPrice >= 10000"]
    return query(f"SELECT COUNT(*) AS n FROM rets_property WHERE {' AND '.join(where)}", params)[0]["n"]


def market_summary(city=None, zip_code=None, property_type=None, months=12) -> Dict[str, Any]:
    rows = _sales(city, zip_code, property_type, months)
    m = _metrics(rows)
    first, last = data_window()
    start = max(_window_start(months), first)
    days = max(_days_between(start, last), 1)
    sales_per_month = len(rows) / (days / 30.44) if rows else 0
    active = active_count(city, zip_code, property_type)
    m.update(
        active_listings=active,
        sales_per_month=round(sales_per_month, 1),
        months_of_inventory=round(active / sales_per_month, 1) if sales_per_month else None,
        period={"from": start, "to": last},
    )
    m["market_type"] = classify_market(m)
    return m


def _days_between(a: str, b: str) -> int:
    return int(query("SELECT DATEDIFF(%s, %s) AS d", [b, a])[0]["d"])


def classify_market(m: Dict[str, Any]) -> Optional[str]:
    """Standard months-of-inventory reading: <3 seller's, 3-6 balanced, >6 buyer's."""
    moi = m.get("months_of_inventory")
    if moi is None or m["sold_count"] < SMALL_SAMPLE:
        return None
    if moi < 3:
        return "seller's market"
    if moi <= 6:
        return "balanced market"
    return "buyer's market"


def monthly_trend(city=None, zip_code=None, property_type=None, months=12) -> List[Dict[str, Any]]:
    """Per-month metrics, oldest first. Partial months (start/end of the data) are flagged."""
    rows = _sales(city, zip_code, property_type, months)
    by_month: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_month.setdefault(str(r["CloseDate"])[:7], []).append(r)

    first, last = data_window()
    trend = []
    prev = None
    for month in sorted(by_month):
        m = _metrics(by_month[month])
        partial = month in (first[:7], last[:7])
        change = None
        if prev and not partial and not prev["partial"] and prev["median_close_price"] and m["median_close_price"]:
            change = round((m["median_close_price"] / prev["median_close_price"] - 1) * 100, 1)
        entry = {"month": month, "partial": partial, "median_change_pct": change, **m}
        trend.append(entry)
        prev = entry
    return trend


def price_change(trend: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Median price change from the first to the last full month."""
    full = [t for t in trend if not t["partial"] and t["median_close_price"] and t["sold_count"] >= SMALL_SAMPLE]
    if len(full) < 2:
        return None
    a, b = full[0], full[-1]
    return {"from": a["month"], "to": b["month"],
            "pct": round((b["median_close_price"] / a["median_close_price"] - 1) * 100, 1)}


def top_cities(limit: int = 25, months: int = 12) -> List[Dict[str, Any]]:
    """The handbook's city market summary, ranked by sales volume."""
    limit = max(1, min(int(limit), 50))
    return query(
        """SELECT City,
                  COUNT(*) AS sold_count,
                  ROUND(AVG(ClosePrice), 0) AS avg_close_price,
                  ROUND(AVG(ClosePrice / NULLIF(LivingArea, 0)), 0) AS avg_price_per_sqft,
                  ROUND(AVG(DaysOnMarket), 1) AS avg_dom,
                  ROUND(AVG(ClosePrice / NULLIF(ListPrice, 0)) * 100, 1) AS list_to_close_pct
           FROM california_sold
           WHERE PropertyType = 'Residential'
             AND CloseDate > %s AND CloseDate <= %s
             AND LivingArea >= %s AND ClosePrice >= %s
           GROUP BY City
           ORDER BY sold_count DESC
           LIMIT %s""",
        [_window_start(months), data_window()[1], MIN_LIVING_AREA, MIN_SALE_PRICE, limit],
    )


# ---------- WhatsApp formatting ----------

TYPE_LABELS = {"SingleFamilyResidence": "single family homes", "Condominium": "condos", "Townhouse": "townhomes"}


def _money(v: Any) -> str:
    return f"${v:,.0f}" if v is not None else "n/a"


def _month_name(ym: str) -> str:
    import calendar

    y, m = ym.split("-")
    return f"{calendar.month_abbr[int(m)]} {y}"


def format_market(place: str, summary: Dict[str, Any], trend: List[Dict[str, Any]], property_type: Optional[str] = None) -> str:
    what = TYPE_LABELS.get(property_type or "", (property_type or "homes").lower() if property_type else "homes")
    s = summary
    if not s["sold_count"]:
        return f"No recorded sales of {what} in {place} in this data."
    p = s["period"]
    lines = [f"*{place} market, {what}* ({_month_name(p['from'][:7])} to {_month_name(p['to'][:7])})", ""]
    lines.append(f"• {s['sold_count']:,} sales | median {_money(s['median_close_price'])} | {_money(s['median_price_per_sqft'])}/sqft median ({_money(s['avg_price_per_sqft'])} avg)")
    lines.append(f"• {s['median_dom']} median days on market | sold at {s['list_to_close_pct']}% of list price, {s['pct_over_asking']}% over asking")
    if s["months_of_inventory"] is not None:
        lines.append(f"• {s['active_listings']:,} active listings ≈ {s['months_of_inventory']} months of inventory")
    change = price_change(trend)
    if change:
        direction = "up" if change["pct"] > 0 else "down" if change["pct"] < 0 else "flat"
        lines.append(f"• Median price {direction} {abs(change['pct'])}% from {_month_name(change['from'])} to {_month_name(change['to'])}")
        if abs(change["pct"]) > 10:
            lines.append("  (Monthly medians swing with seasons and which homes happen to sell; 6 months of data can't separate the two.)")

    if s["market_type"]:
        reading = {
            "seller's market": "Sellers have the edge: homes sell fast, often near or above asking. Expect competition.",
            "balanced market": "Fairly balanced: neither buyers nor sellers have a strong edge.",
            "buyer's market": "Buyers have the edge: plenty of inventory and more room to negotiate.",
        }[s["market_type"]]
        lines += ["", f"*Reading: {s['market_type']}.* {reading}"]
    if s["sold_count"] < SMALL_SAMPLE:
        lines += ["", f"Note: only {s['sold_count']} sales, so treat these numbers as rough."]

    lines += ["", "Monthly median price:"]
    for t in trend:
        note = " (partial month)" if t["partial"] else ""
        lines.append(f"{_month_name(t['month'])}: {_money(t['median_close_price'])} · {t['sold_count']} sales{note}")
    lines += ["", "_Source: IDX MLS sold data. Market data, not financial advice._"]
    return "\n".join(lines)


def market_report(question: str, months: int = 12) -> Dict[str, Any]:
    """Answer a free-text market question for a city or ZIP."""
    from nl_parser import parse_property_query

    parsed = parse_property_query(question)
    f = parsed["filters"]
    city, zip_code, ptype = f.get("city"), f.get("zip"), f.get("property_type")
    if not city and not zip_code:
        return {"filters": f, "warnings": parsed["warnings"],
                "text": "Which city or ZIP code would you like market stats for?"}
    summary = market_summary(city, zip_code, ptype, months)
    trend = monthly_trend(city, zip_code, ptype, months)
    place = city or f"ZIP {zip_code}"
    text = format_market(place, summary, trend, ptype)
    if parsed["warnings"]:
        text = "".join(f"Note: {w}\n" for w in parsed["warnings"]) + "\n" + text
    return {"filters": f, "warnings": parsed["warnings"], "summary": summary, "trend": trend, "text": text}


def main() -> None:
    ap = argparse.ArgumentParser(description="Market stats for a city or ZIP. The question comes on stdin.")
    ap.add_argument("--months", type=int, default=12)
    args = ap.parse_args()
    print(json.dumps(market_report(sys.stdin.read().strip(), args.months), indent=2, default=str))


if __name__ == "__main__":
    main()
