"""Tests for src/recommend.py."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import recommend as rec  # noqa: E402

T = {"price": 1_000_000, "beds": 3, "L_City": "Irvine", "sqft": 1800}

# ---------- offline: handbook scoring ----------


@pytest.mark.parametrize("cand,expected", [
    ({"price": 1_020_000, "beds": 3, "L_City": "Irvine", "sqft": 1850}, 60),  # everything matches
    ({"price": 1_100_000, "beds": 3, "L_City": "Irvine", "sqft": 1800}, 52),  # price within 150k -> 12
    ({"price": 1_250_000, "beds": 3, "L_City": "Irvine", "sqft": 1800}, 45),  # within 300k -> 5
    ({"price": 1_400_000, "beds": 3, "L_City": "Irvine", "sqft": 1800}, 40),  # beyond 300k -> 0
    ({"price": 1_000_000, "beds": 4, "L_City": "Tustin", "sqft": 2300}, 25),  # price 20 + sqft<700 5
    ({"price": 1_000_000, "beds": 3, "L_City": "Irvine", "sqft": None}, 50),  # missing sqft scores 0
])
def test_structured_score(cand, expected):
    assert rec.structured_score(T, cand) == expected


def test_similarity_adds_40_times_semantic():
    cand = {"price": 1_020_000, "beds": 3, "L_City": "Irvine", "sqft": 1850}
    assert rec.similarity_score(T, cand, 0.5) == 80
    assert rec.similarity_score(T, cand, -0.2) == 60  # negative similarity never subtracts


def _fake_sales(monkeypatch, sales):
    monkeypatch.setattr(rec, "_city_sales", lambda city: tuple(sales))


def test_comps_above_below_in_line(monkeypatch):
    # five 2,000 sqft condo sales at $500/sqft -> comp price $1,000,000 for 2,000 sqft
    _fake_sales(monkeypatch, [("Condominium", 1_000_000, 2000)] * 5)
    assert rec.validate_with_comps("X", 2000, 1_100_000, "Condominium")["assessment"] == "above comps"
    assert rec.validate_with_comps("X", 2000, 900_000, "Condominium")["assessment"] == "below comps"
    v = rec.validate_with_comps("X", 2000, 1_030_000, "Condominium")
    assert v["assessment"] == "in line with comps" and v["delta_pct"] == 3.0 and v["comp_count"] == 5


def test_comps_use_size_band_and_fall_back_from_type(monkeypatch):
    _fake_sales(monkeypatch, [("SingleFamilyResidence", 1_000_000, 2000)] * 4 + [("Condominium", 9_000_000, 2000)]
                + [("SingleFamilyResidence", 5_000_000, 5000)])  # outside +/-20% size band
    v = rec.validate_with_comps("X", 2000, 1_000_000, "Condominium")  # only 1 condo comp -> use all sizes-matched
    assert v["comp_count"] == 5 and v["same_type_comps"] is False


def test_not_enough_comps(monkeypatch):
    _fake_sales(monkeypatch, [("Condominium", 1_000_000, 2000)])
    assert rec.validate_with_comps("X", 2000, 1_000_000)["assessment"] == "not enough comps"
    assert "not enough" in rec.describe_comps({"assessment": "not enough comps"})


def test_describe_comps():
    v = {"assessment": "below comps", "delta_pct": -6.2, "comp_count": 14, "comp_price": 1_250_000}
    assert rec.describe_comps(v) == "Price check: 6.2% below 14 recent comps (~$1,250,000)"


# ---------- database (no LLM) ----------

db = pytest.mark.db


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("IDX_SESSION_DIR", str(tmp_path))


@db
def test_resolve_by_mls_and_address():
    by_mls = rec.resolve_target("homes like MLS# 1173107924")
    assert by_mls and by_mls["L_Address"] == "402 Virginia"
    by_addr = rec.resolve_target("similar to 402 Virginia, Pasadena")
    assert by_addr and by_addr["L_ListingID"] == by_mls["L_ListingID"]


@db
def test_resolve_by_position_in_last_results(sessions):
    from property_search import search_active_listings
    from session import update_session

    ids = [l["L_ListingID"] for l in search_active_listings({"city": "Irvine"}, limit=5)["listings"]]
    update_session("u", {"last_result_ids": ids})
    assert rec.resolve_target("homes like the 2nd one", "u")["L_ListingID"] == ids[1]
    assert rec.resolve_target("like #4", "u")["L_ListingID"] == ids[3]
    assert rec.resolve_target("the last one", "u")["L_ListingID"] == ids[-1]
    assert rec.resolve_target("like number 9", "u") is None


@db
def test_recommendations():
    target = rec.resolve_target("1173107924")
    out = rec.recommend(target, top_k=5)
    recs = out["recommendations"]
    assert len(recs) == 5
    assert all(r["L_ListingID"] != target["L_ListingID"] for r in recs)
    assert all(r["type"] == target["type"] for r in recs)
    assert all(abs(r["price"] - target["price"]) <= target["price"] * rec.PRICE_BAND for r in recs)
    scores = [r["score"] for r in recs]
    assert scores == sorted(scores, reverse=True) and all(0 < s <= 100 for s in scores)
    assert all("assessment" in r["price_check"] for r in recs)
    assert "Homes like *402 Virginia" in out["text"]
