# IDX Multi-Agent Real Estate Assistant

IDX Exchange AI Agentic Engineer Internship, Summer 2026.

A multi-agent AI assistant built on [OpenClaw](https://github.com/openclaw/openclaw) that answers real estate questions over two MLS datasets:

| Table | Contents |
|---|---|
| `rets_property` | Active California MLS listings (130+ fields) |
| `california_sold` | Sold and closed transactions, Mar–Sep 2026 (46 fields) |

**LLM provider:** OpenAI (`gpt-5.4-mini` for generation, `text-embedding-3-small` for embeddings), as in the handbook.

## Progress

| Week | Module |
| --- | --- |
| 0 | Environment setup |
| 1 | OpenClaw architecture |
| 2 | Natural-language property search |
| 3 | MLS database integration |
| 4 | Conversational agent |
| 5 | Market analytics |
| 6 | Embeddings and vector search |
| 7 | Recommendation engine |
| 8 | RAG pipeline |
| 9 | Multi-agent orchestration |
| 10 | WhatsApp layer |
| 11 | Email agents and safety |
| 12 | Capstone demo |

## Setup

```bash
# 1. Python env
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. Secrets
cp .env.example .env   # then fill in values

# 3. Import the MLS dumps (place them in data/; they are git-ignored)
mysql -u root -p -e "CREATE DATABASE idx_exchange CHARACTER SET utf8mb4;"
mysql -u root -p idx_exchange < data/rets_property.sql
mysql -u root -p idx_exchange < data/california_sold.sql

# 4. Verify everything
python scripts/verify_setup.py

# 5. Load the repo's skills into OpenClaw
openclaw config set skills.load.extraDirs '["~/idx-internship/skills"]'
```

## Natural-language query parser

`src/nl_parser.py` turns a request like "3 bed condos in Irvine under $1.5M with a pool" into
`rets_property` filters. The LLM fills a strict JSON schema, then the result is checked against the
data: city names are matched to the 979 cities in the table (typos included), prices are sanity-checked,
and pool/view are mapped to the stored value `'1'`.

```bash
python src/nl_parser.py "2 bed townhouse in irvine under 1.1M"
pytest tests/test_nl_parser.py              # 6 offline + 12 live queries
pytest tests/test_nl_parser.py -m "not live"  # offline only
```

The OpenClaw skill `skills/property-query-parser` runs the same parser from WhatsApp.

## Listing search and sold comps

`src/property_search.py` runs the parsed filters against MySQL and returns WhatsApp-ready listing cards.

- `search_active_listings(filters, page, limit, sort)`: active listings from `rets_property`, cheapest first by
  default, with pagination. Listings priced under $10k (timeshares and typos) are skipped.
- `get_sold_comps(city, months)`: recent sales from `california_sold` with median price, average days on market,
  and list-to-close ratio.
- All values are passed as SQL parameters, and no query returns more than 50 rows (`src/db.py`).

```bash
echo "3 bed condos in Irvine under 1.5M with a pool" | python src/property_search.py search
echo "Pasadena" | python src/property_search.py comps --months 12
pytest -m "not live"   # SQL building + read-only database tests, no API calls
```

The OpenClaw skill `skills/property-search` handles both from WhatsApp.

## Repo layout

```
docs/      architecture notes and diagrams
src/       agent code (query parser, search)
skills/    OpenClaw skills
tests/     pytest suites
scripts/   setup and utility scripts
sql/       reusable SQL (sanity checks, analytics)
data/      local MLS dumps (git-ignored, confidential)
```

## Data handling

MLS data is confidential. SQL dumps, `.env`, and generated embeddings are never committed.
