"""Tests for src/nl_parser.py.

Offline tests check the validation logic. Live tests send 12 real queries to
the LLM (a few cents in total) and need OPENAI_API_KEY and MySQL:

    pytest tests/test_nl_parser.py              # everything
    pytest tests/test_nl_parser.py -m "not live"  # offline only
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from nl_parser import clean_filters, match_city, parse_property_query  # noqa: E402

CITIES = ["Irvine", "Los Angeles", "Newport Beach", "San Diego", "Pasadena", "Palm Springs"]


# ---------- offline ----------

def test_city_case_and_suffix():
    assert match_city("los angeles", CITIES) == "Los Angeles"
    assert match_city("Irvine, CA", CITIES) == "Irvine"


def test_city_typo():
    assert match_city("Pasedena", CITIES) == "Pasadena"


def test_unknown_city_warns():
    out = clean_filters({"city": "Gotham"}, CITIES)
    assert out["filters"]["city"] == "Gotham"
    assert out["warnings"]


def test_price_swap_and_nulls_dropped():
    out = clean_filters({"min_price": 900000, "max_price": 500000, "pool": None}, CITIES)
    assert out["filters"] == {"min_price": 500000, "max_price": 900000}


def test_pool_maps_to_stored_value():
    out = clean_filters({"pool": True, "view": False}, CITIES)
    assert {"column": "PoolPrivateYN", "op": "=", "value": "1"} in out["db_filters"]
    assert {"column": "ViewYN", "op": "is_not", "value": "1"} in out["db_filters"]


def test_bad_zip_dropped():
    out = clean_filters({"zip": "9261"}, CITIES)
    assert "zip" not in out["filters"]


# ---------- live: 12 queries ----------

LIVE_CASES = [
    ("Show me 3-bedroom condos in Irvine under $1.5M with a pool.",
     {"city": "Irvine", "min_beds": 3, "property_type": "Condominium", "max_price": 1500000, "pool": True}),
    ("single family homes in san diego between 800k and 1.2 million",
     {"city": "San Diego", "property_type": "SingleFamilyResidence", "min_price": 800000, "max_price": 1200000}),
    ("4br 3ba house in Pasadena, at least 2500 sq ft",
     {"city": "Pasadena", "min_beds": 4, "min_baths": 3, "min_sqft": 2500, "property_type": "SingleFamilyResidence"}),
    ("townhomes in Newport Beach with an ocean view, HOA under $500",
     {"city": "Newport Beach", "property_type": "Townhouse", "view": True, "max_hoa": 500}),
    ("cheap homes in Los Angeles under 600k",
     {"city": "Los Angeles", "max_price": 600000}),
    ("2.5 bath condo in Irvine built after 2015",
     {"city": "Irvine", "min_baths": 2.5, "property_type": "Condominium", "min_year_built": 2016}),
    ("homes in 92618 with a pool",
     {"zip": "92618", "pool": True}),
    ("palm springs houses with no pool under 900k",
     {"city": "Palm Springs", "pool": False, "max_price": 900000, "property_type": "SingleFamilyResidence"}),
    ("anything in Irvine over $2M",
     {"city": "Irvine", "min_price": 2000000}),
    ("looking for a 5 bedroom place with a view, max 3 million",
     {"min_beds": 5, "view": True, "max_price": 3000000}),
    ("duplex in Los Angeles",
     {"city": "Los Angeles", "property_type": "Duplex"}),
    ("condo with no HOA in San Diego",
     {"city": "San Diego", "property_type": "Condominium", "max_hoa": 0}),
]


@pytest.mark.live
@pytest.mark.parametrize("query,expected", LIVE_CASES, ids=[q[:40] for q, _ in LIVE_CASES])
def test_live_parse(query, expected):
    filters = parse_property_query(query)["filters"]
    assert filters == expected
