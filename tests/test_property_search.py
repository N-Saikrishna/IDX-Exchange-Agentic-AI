"""Tests for src/property_search.py.

Offline tests check SQL building. Tests marked db run read-only queries
against the local MySQL copy of the MLS tables (no LLM calls).
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from property_search import (  # noqa: E402
    MIN_VALID_PRICE,
    build_where,
    format_results,
    get_sold_comps,
    search_active_listings,
)

# ---------- offline ----------


def test_values_are_parameters_not_sql():
    where, params = build_where({"city": "Irvine", "max_price": 900000})
    assert "Irvine" not in where and "900000" not in where
    assert params == [MIN_VALID_PRICE, "Irvine", 900000]


def test_pool_and_view_use_stored_flag():
    where, _ = build_where({"pool": True, "view": False})
    assert "PoolPrivateYN = '1'" in where
    assert "(ViewYN IS NULL OR ViewYN <> '1')" in where


def test_no_hoa():
    where, params = build_where({"max_hoa": 0})
    assert "(AssociationFee IS NULL OR AssociationFee = 0)" in where
    assert params == [MIN_VALID_PRICE]


def test_unknown_filter_keys_ignored():
    where, params = build_where({"L_City; DROP TABLE rets_property": "x"})
    assert "DROP" not in where and params == [MIN_VALID_PRICE]


def test_empty_results_message():
    assert "No active listings" in format_results({"total": 0, "listings": []})


# ---------- live database ----------

db = pytest.mark.db


@db
def test_results_match_filters():
    f = {"city": "Irvine", "max_price": 1500000, "min_beds": 3, "property_type": "Condominium", "pool": True}
    res = search_active_listings(f, limit=50)
    assert res["total"] >= 1
    for l in res["listings"]:
        assert l["L_City"] == "Irvine" and l["price"] <= 1500000 and l["beds"] >= 3
        assert l["type"] == "Condominium" and l["PoolPrivateYN"] == "1"


@db
def test_sorted_cheapest_first_and_junk_prices_excluded():
    prices = [l["price"] for l in search_active_listings({"city": "Los Angeles"}, limit=20)["listings"]]
    assert prices == sorted(prices)
    assert min(prices) >= MIN_VALID_PRICE


@db
def test_pagination():
    f = {"city": "San Diego"}
    p1 = search_active_listings(f, page=1, limit=5)
    p2 = search_active_listings(f, page=2, limit=5)
    assert p1["total"] == p2["total"] > 10
    ids1 = {l["L_ListingID"] for l in p1["listings"]}
    ids2 = {l["L_ListingID"] for l in p2["listings"]}
    assert len(ids1) == len(ids2) == 5 and not ids1 & ids2


@db
def test_row_cap():
    res = search_active_listings({"city": "Los Angeles"}, limit=500)
    assert res["limit"] == 50 and len(res["listings"]) == 50


@db
def test_sql_injection_in_value_matches_nothing():
    res = search_active_listings({"city": "Irvine' OR '1'='1"})
    assert res["total"] == 0


@db
def test_sold_comps():
    comps = get_sold_comps("Pasadena", months=12)
    s = comps["summary"]
    assert s["sold_count"] > 0 and s["median_close_price"] > 0
    assert 0 < len(comps["sales"]) <= 50
    dates = [r["CloseDate"] for r in comps["sales"]]
    assert dates == sorted(dates, reverse=True)
