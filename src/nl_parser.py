"""Natural language property query parser.

Turns a free-text request such as
    "3 bed condos in Irvine under $1.5M with a pool"
into structured filters that map onto rets_property columns.

The LLM extracts the filters with a strict JSON schema, then the result is
checked against the real data: city names are matched to the cities that
exist in rets_property, numbers are sanity-checked, and boolean flags are
translated to the values the table actually stores.
"""

from __future__ import annotations

import difflib
import json
import os
import sys
from functools import lru_cache
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-mini")

# Values that exist in rets_property.L_Type_
PROPERTY_TYPES = [
    "SingleFamilyResidence",
    "Condominium",
    "Townhouse",
    "ManufacturedOnLand",
    "ManufacturedHome",
    "MobileHome",
    "Duplex",
    "Triplex",
    "Quadruplex",
    "Cabin",
    "StockCooperative",
    "MixedUse",
]

# Parsed filter name -> rets_property column
COLUMN_MAP = {
    "city": "L_City",
    "zip": "L_Zip",
    "min_price": "L_SystemPrice",
    "max_price": "L_SystemPrice",
    "min_beds": "L_Keyword2",
    "min_baths": "LM_Dec_3",
    "min_sqft": "LM_Int2_3",
    "property_type": "L_Type_",
    "pool": "PoolPrivateYN",
    "view": "ViewYN",
    "max_hoa": "AssociationFee",
    "min_year_built": "YearBuilt",
}


def _nullable(kind: str) -> Dict[str, Any]:
    return {"type": [kind, "null"]}


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "city": _nullable("string"),
        "zip": _nullable("string"),
        "min_price": _nullable("integer"),
        "max_price": _nullable("integer"),
        "min_beds": _nullable("integer"),
        "min_baths": _nullable("number"),
        "min_sqft": _nullable("integer"),
        "property_type": {"type": ["string", "null"], "enum": PROPERTY_TYPES + [None]},
        "pool": _nullable("boolean"),
        "view": _nullable("boolean"),
        "max_hoa": _nullable("integer"),
        "min_year_built": _nullable("integer"),
    },
}
SCHEMA["required"] = list(SCHEMA["properties"])

SYSTEM_PROMPT = """You extract search filters from a California home buyer's request.
Fill a field only when the request clearly states it; otherwise use null.

Rules:
- Prices are whole US dollars: "1.5M" -> 1500000, "800k" -> 800000.
- "under / below / max / up to X" -> max_price. "over / above / at least / from X" -> min_price.
  "between X and Y" or "X to Y" -> both.
- "3 bed", "3br", "3 bedrooms", "at least 3 beds" -> min_beds 3. Same idea for baths and sq ft.
- property_type: condo -> Condominium, townhome/townhouse -> Townhouse,
  single family / house -> SingleFamilyResidence, mobile home -> MobileHome,
  duplex/triplex/fourplex -> Duplex/Triplex/Quadruplex, co-op -> StockCooperative.
  Generic words like "home", "homes", "place" or "property" -> null.
- pool / view: true when wanted, false when explicitly not wanted ("no pool"), else null.
- max_hoa: monthly HOA limit, e.g. "HOA under 400" -> 400. "no HOA" -> 0.
- min_year_built: "built after 2010" -> 2011, "built 2010 or newer" / "newer than 2010" -> 2010.
- city: the California city name, properly capitalized, without ", CA". zip: 5-digit ZIP.
"""


def _client():
    from openai import OpenAI

    return OpenAI()


def extract_filters(query: str) -> Dict[str, Any]:
    """Ask the LLM for the raw filter object (every field present, unknowns null)."""
    resp = _client().chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "property_filters", "strict": True, "schema": SCHEMA},
        },
    )
    return json.loads(resp.choices[0].message.content)


@lru_cache(maxsize=1)
def known_cities() -> List[str]:
    """Distinct cities in rets_property (979 at last count)."""
    import mysql.connector

    conn = mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE"),
    )
    try:
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT L_City FROM rets_property WHERE L_City IS NOT NULL AND L_City <> ''")
        return sorted(row[0] for row in cur.fetchall())
    finally:
        conn.close()


def match_city(name: str, cities: List[str]) -> Optional[str]:
    """Return the matching city as stored in the table, or None."""
    lookup = {c.lower(): c for c in cities}
    key = name.strip().lower()
    if key.endswith(", ca"):
        key = key[:-4].strip()
    if key in lookup:
        return lookup[key]
    close = difflib.get_close_matches(key, list(lookup), n=1, cutoff=0.85)
    return lookup[close[0]] if close else None


def clean_filters(raw: Dict[str, Any], cities: Optional[List[str]] = None) -> Dict[str, Any]:
    """Validate raw LLM output. Returns {"filters", "db_filters", "warnings"}."""
    filters = {k: v for k, v in raw.items() if k in COLUMN_MAP and v is not None}
    warnings: List[str] = []

    if "city" in filters:
        matched = match_city(filters["city"], cities if cities is not None else known_cities())
        if matched:
            filters["city"] = matched
        else:
            warnings.append(f"No listings in a city named '{filters['city']}'.")

    if "zip" in filters:
        z = str(filters["zip"]).strip()[:5]
        if z.isdigit() and len(z) == 5:
            filters["zip"] = z
        else:
            warnings.append(f"Ignored invalid ZIP '{filters['zip']}'.")
            del filters["zip"]

    for key in ("min_price", "max_price", "min_beds", "min_baths", "min_sqft", "max_hoa"):
        if key in filters and filters[key] < 0:
            warnings.append(f"Ignored negative {key}.")
            del filters[key]

    if "min_price" in filters and "max_price" in filters and filters["min_price"] > filters["max_price"]:
        filters["min_price"], filters["max_price"] = filters["max_price"], filters["min_price"]
        warnings.append("Swapped min and max price.")

    if filters.get("property_type") not in PROPERTY_TYPES:
        filters.pop("property_type", None)

    return {"filters": filters, "db_filters": to_db_filters(filters), "warnings": warnings}


def to_db_filters(filters: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Express filters as (column, operator, value) conditions for the Week 3 query layer.

    rets_property stores PoolPrivateYN / ViewYN as '1' for yes and '' or NULL otherwise.
    """
    ops = {
        "city": "=", "zip": "=", "property_type": "=",
        "min_price": ">=", "max_price": "<=", "min_beds": ">=", "min_baths": ">=",
        "min_sqft": ">=", "max_hoa": "<=", "min_year_built": ">=",
    }
    out = []
    for key, value in filters.items():
        column = COLUMN_MAP[key]
        if key in ("pool", "view"):
            out.append({"column": column, "op": "=" if value else "is_not", "value": "1"})
        elif key == "max_hoa" and value == 0:
            out.append({"column": column, "op": "no_hoa", "value": 0})
        else:
            out.append({"column": column, "op": ops[key], "value": value})
    return out


def parse_property_query(query: str) -> Dict[str, Any]:
    query = query.strip()
    if not query:
        return {"filters": {}, "db_filters": [], "warnings": ["Empty query."]}
    result = clean_filters(extract_filters(query))
    result["query"] = query
    return result


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()
    print(json.dumps(parse_property_query(text), indent=2))
