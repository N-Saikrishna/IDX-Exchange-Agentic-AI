"""Tests for src/market_stats.py."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import market_stats as ms  # noqa: E402

# ---------- offline ----------


def _row(price, list_price=None, area=1500, dom=10, date="2026-05-01"):
    return {"ClosePrice": price, "ListPrice": list_price or price, "LivingArea": area, "DaysOnMarket": dom, "CloseDate": date}


def test_metrics_skip_bad_values():
    rows = [
        _row(1_000_000, 1_000_000, area=1000, dom=10),
        _row(1_100_000, 1_000_000, area=1100, dom=20),
        _row(900_000, 90_000, area=50, dom=-3),  # ratio 10x, tiny area, negative DOM: all excluded
    ]
    m = ms._metrics(rows)
    assert m["sold_count"] == 3
    assert m["median_close_price"] == 1_000_000
    assert m["median_price_per_sqft"] == 1000  # only the two plausible areas
    assert m["avg_price_per_sqft"] == 1000
    assert m["list_to_close_pct"] == 105.0  # (1.0 + 1.1) / 2, outlier ratio dropped
    assert m["pct_over_asking"] == 50.0
    assert m["median_dom"] == 15


@pytest.mark.parametrize("moi,expected", [(2.9, "seller's market"), (3, "balanced market"), (6, "balanced market"), (6.1, "buyer's market")])
def test_classify_market(moi, expected):
    assert ms.classify_market({"months_of_inventory": moi, "sold_count": 100}) == expected


def test_classify_needs_enough_sales():
    assert ms.classify_market({"months_of_inventory": 2, "sold_count": 3}) is None


def test_price_change_uses_full_months_only():
    trend = [
        {"month": "2026-03", "partial": True, "median_close_price": 500, "sold_count": 50},
        {"month": "2026-04", "partial": False, "median_close_price": 1000, "sold_count": 50},
        {"month": "2026-08", "partial": False, "median_close_price": 1100, "sold_count": 50},
        {"month": "2026-09", "partial": True, "median_close_price": 2000, "sold_count": 50},
    ]
    assert ms.price_change(trend) == {"from": "2026-04", "to": "2026-08", "pct": 10.0}


# ---------- database ----------

db = pytest.mark.db


@db
def test_data_window_ignores_future_typos():
    first, last = ms.data_window()
    assert first == "2026-03-18" and last == "2026-09-17"


@db
def test_city_summary():
    s = ms.market_summary(city="San Diego")
    assert s["sold_count"] > 1000
    assert 100_000 < s["median_close_price"] < 5_000_000
    assert 80 < s["list_to_close_pct"] < 120
    assert s["active_listings"] > 0 and s["months_of_inventory"] > 0
    assert s["market_type"] in ("seller's market", "balanced market", "buyer's market")


@db
def test_type_and_zip_filters_narrow_results():
    all_homes = ms.market_summary(city="Irvine")["sold_count"]
    condos = ms.market_summary(city="Irvine", property_type="Condominium")["sold_count"]
    assert 0 < condos < all_homes
    assert ms.market_summary(zip_code="92618")["sold_count"] > 0


@db
def test_monthly_trend_flags_partial_months():
    trend = ms.monthly_trend(city="Los Angeles")
    months = [t["month"] for t in trend]
    assert months == sorted(months) and months[0] == "2026-03" and months[-1] == "2026-09"
    assert trend[0]["partial"] and trend[-1]["partial"]
    assert not any(t["partial"] for t in trend[1:-1])
    assert trend[0]["median_change_pct"] is None


@db
def test_unknown_city_has_no_sales():
    s = ms.market_summary(city="Gotham")
    assert s["sold_count"] == 0 and s["market_type"] is None
    assert "No recorded sales" in ms.format_market("Gotham", s, [])


@db
def test_top_cities():
    rows = ms.top_cities(limit=10)
    counts = [r["sold_count"] for r in rows]
    assert len(rows) == 10 and counts == sorted(counts, reverse=True)
    assert len(ms.top_cities(limit=500)) == 50


@db
def test_shorter_window_has_fewer_sales():
    assert 0 < ms.market_summary(city="Pasadena", months=3)["sold_count"] < ms.market_summary(city="Pasadena", months=12)["sold_count"]


# ---------- live (LLM parses the question) ----------


@pytest.mark.live
def test_market_question():
    r = ms.market_report("Is now a good time to buy a condo in Irvine?")
    assert r["filters"]["city"] == "Irvine" and r["filters"]["property_type"] == "Condominium"
    assert "Irvine market, condos" in r["text"] and "months of inventory" in r["text"]


@pytest.mark.live
def test_market_question_without_place_asks():
    assert "Which city" in ms.market_report("is the market hot right now?")["text"]
