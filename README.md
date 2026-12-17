# IDX Multi-Agent Real Estate Assistant

IDX Exchange AI Agentic Engineer Internship, Summer 2026.

A multi-agent AI assistant built on [OpenClaw](https://github.com/openclaw/openclaw) that answers California real
estate questions over WhatsApp from two MLS datasets. One entry point routes each message to five agents
(listing search, market stats, recommendations, knowledge base, and email) and merges their answers.

| Table | Contents |
|---|---|
| `rets_property` | 55,212 active California residential listings (126 columns) |
| `california_sold` | 98,552 closed residential sales, March 18 to September 17, 2026 (46 columns) |

**LLM provider:** OpenAI (`gpt-5.4-mini` for generation, `text-embedding-3-small` for embeddings).

## Features

| Required feature | Data | Code |
| --- | --- | --- |
| Natural language property search | rets_property | `nl_parser.py`, `property_search.py` |
| Conversational multi-turn memory | rets_property | `conversation.py`, `session.py` |
| Market analytics and trends | california_sold | `market_stats.py` |
| Comp-validated price assessments | california_sold | `recommend.py` (`validate_with_comps`) |
| Semantic similarity search | rets_property (`L_Remarks` embeddings) | `embeddings.py`, `semantic_search.py` |
| Recommendation engine | rets_property + california_sold | `recommend.py` |
| RAG knowledge assistant | indexed docs + MLS field definitions | `rag.py` |
| Multi-agent orchestration | both tables | `orchestrator.py` |
| WhatsApp communication layer | both tables | `whatsapp.py`, `skills/idx-orchestrator` |
| Email drafting with approval gate | both tables | `email_agent.py` |

Example messages:

```text
Find me affordable homes in Pasadena and tell me whether prices are rising
only condos
charming craftsman with a big backyard in Pasadena
show me homes like the 2nd one
What's a list-to-close ratio?
Email me the weekly market report for Irvine      -> draft, then "SEND <code>" to send
```

## Capstone deliverables

| Deliverable | Where |
| --- | --- |
| Repository, commit history, README | this repo |
| Architecture diagram (multi-agent flow, both databases) | [docs/architecture.md](docs/architecture.md) |
| Schema annotation document (field-usage notes) | [docs/schema.md](docs/schema.md) |
| Safety guardrail test suite | [tests/test_email_safety.py](tests/test_email_safety.py) |
| Written reflection | [docs/reflection.md](docs/reflection.md) |

## Progress

| Week | Module | Status |
| --- | --- | --- |
| 0 | Environment setup | Done |
| 1 | OpenClaw architecture | Done |
| 2 | Natural-language property search | Done |
| 3 | MLS database integration | Done |
| 4 | Conversational agent | Done |
| 5 | Market analytics | Done |
| 6 | Embeddings and vector search | Done |
| 7 | Recommendation engine | Done |
| 8 | RAG pipeline | Done |
| 9 | Multi-agent orchestration | Done |
| 10 | WhatsApp layer | Done |
| 11 | Email agents and safety | Done |
| 12 | Capstone demo | Done |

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

# 5. Build the search indexes (embeddings take a while and cost under $1)
python src/embeddings.py build && python src/embeddings.py finalize
python src/rag.py summaries && python src/rag.py build

# 6. Load the repo's skills into OpenClaw
openclaw config set skills.load.extraDirs '["~/idx-internship/skills"]'
```

Tests: `pytest` runs everything (about 160 tests). `pytest -m "not live and not db"` runs the offline tests only;
`live` tests call OpenAI and `db` tests need the MySQL tables.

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

## Conversational search

`src/conversation.py` keeps a search per user across messages, so follow-ups build on the previous search.

- Each message is classified as refine ("only ones with a pool", "what about Tustin instead"), new search,
  more results, go back, start over, or not a search. Unchanged filters carry over.
- Broad searches get one narrowing question at a time: location, then budget, then type and beds
  (only when more than 50 listings match), each asked at most once.
- Sessions are JSON files in `data/sessions/` (git-ignored, owner-only), one per WhatsApp number,
  and expire after 2 hours idle. `src/session.py` provides `get_session`, `update_session`, `clear_session`.

```bash
echo "Find homes in Irvine" | python src/conversation.py --user demo   # asks for a budget
echo "Under \$1.2M"         | python src/conversation.py --user demo   # asks for type and beds
python src/conversation.py --user demo --reset
```

## Market analytics

`src/market_stats.py` answers questions like "Is now a good time to buy in San Diego?" from `california_sold`,
with active inventory from `rets_property`.

- Median and average close price, price per sq ft, days on market, list-to-close ratio, and share sold over asking,
  for a city, ZIP, and/or property type.
- Months of inventory (active listings / monthly sales) with the standard reading: under 3 is a seller's market,
  3-6 balanced, over 6 a buyer's market.
- A monthly trend with partial months flagged, and the median price change between the first and last full month.
- Time windows are measured back from the newest valid sale (2026-09-17), not from today, because the export
  ends in September 2026. Typo rows are left out of the metric they would distort (sales under $20k, living areas
  under 200 sq ft, close/list ratios outside 50-200%, negative days on market, future close dates).

```bash
echo "Is now a good time to buy in San Diego?" | python src/market_stats.py
```

The OpenClaw skill `skills/market-stats` serves these answers on WhatsApp.

## Semantic search

Searches like "charming craftsman with mountain views and character" are matched on meaning with
OpenAI `text-embedding-3-small` embeddings of every active listing.

- `src/embeddings.py` turns each listing into text (type, city, beds/baths, sq ft, year, price, style, view,
  and the full description) and embeds it in batches sized to the API limits. Progress is saved after every
  batch, so an interrupted build resumes where it stopped. Vectors are stored as float16 in `data/embeddings/`
  (git-ignored, about 170 MB for 55k listings).
- `src/semantic_search.py` applies any hard filters in the request first (city, price, beds, ...), then ranks
  the remaining listings by cosine similarity and returns the top 5 with a short excerpt of each description.

```bash
python src/embeddings.py build      # one-time, well under $1 of API usage
python src/embeddings.py status
echo "charming craftsman with mountain views in Pasadena" | python src/semantic_search.py
```

The OpenClaw skill `skills/property-semantic` serves these searches on WhatsApp.

## Recommendations

`src/recommend.py` answers "show me homes like the 2nd one" (or an MLS number or street address).

- Candidates are active listings of the same type priced within 50% of the target.
- Score out of 100, as in the handbook: price within $50k/$150k/$300k (20/12/5 points), same bedrooms (15),
  same city (15), size within 300/700 sq ft (10/5), plus embedding similarity x 40.
- Each listing's price is checked against sales in the same city over the last 6 months of data with living area
  within 20% (same property type when at least 3 exist): median sold $/sqft x its sq ft. Within 5% counts as in line.
  Median is used instead of the average so one very expensive sale does not skew the comp price.
- Price per sq ft runs higher for small homes, so very small listings tend to read as above comps.

```bash
echo "MLS# 1173107924" | python src/recommend.py
echo "homes like the 2nd one" | python src/recommend.py --user demo   # uses demo's last results
```

The OpenClaw skill `skills/recommend-similar` serves recommendations on WhatsApp.

## Knowledge assistant (RAG)

`src/rag.py` answers questions such as "What does DOM mean?", "What columns are in california_sold?" and
"What is a list-to-close ratio?" from indexed documents and cites the sources it used. If the answer isn't in the
documents, it says so and doesn't guess.

Sources (the Trestle docs and Real Estate Data Primer were not provided, so these stand in for them):

- `docs/reso_fields.md`: official RESO Data Dictionary 2.0 definitions for every `california_sold` field
- `docs/glossary.md`: real estate terms and how this project calculates them
- `docs/schema.md`: notes on both MLS tables (doubles as the schema annotation document)
- `data/docs/market_summaries.md`: market summaries for the 40 most active cities (git-ignored)

Documents are split by heading, embedded with `text-embedding-3-small`, and the top 5 chunks are passed to the model.
To add official documents later, put the `.md`, `.txt` or `.pdf` files in `data/docs/` and rebuild.

```bash
python src/rag.py summaries     # regenerate the market summaries
python src/rag.py build         # chunk + embed all sources (data/rag/)
echo "What does DOM mean?" | python src/rag.py ask
```

The OpenClaw skill `skills/rag-knowledge` serves these answers on WhatsApp.

## Orchestrator (single entry point)

`src/orchestrator.py` is the one entry point for every message. One model call splits the message into tasks
for five agents, runs them, and merges the replies:

| Agent | Handles | Code |
| --- | --- | --- |
| search | listing search with filters and follow-ups, or by description | `conversation.py`, `semantic_search.py` |
| market | prices, trends, market type for a city or ZIP | `market_stats.py` |
| recommend | homes similar to a listing, with comp-checked prices | `recommend.py` |
| knowledge | definitions and data-field questions, with sources | `rag.py` |
| email | drafts an email of listings or a market summary (never sends) | `orchestrator.py` |

- One task routes straight to that agent; several make a "mixed" request. Market and knowledge run in parallel
  with the rest. Search and recommend share the user's session, so they run in order (recommend can use the
  listings search just found). Email runs last so it can include this turn's results.
- In a mixed request the search shows listings right away instead of asking follow-up questions.
- "Affordable" with no price means at or below the city's median sold price, and the reply says so.
- If one agent fails, the others still answer.

```bash
echo "Find me affordable homes in Pasadena and tell me whether prices are rising" | python src/orchestrator.py --user demo
echo "show me homes like the 2nd one" | python src/orchestrator.py --user demo
```

The OpenClaw skill `skills/idx-orchestrator` is the agent's only IDX command; the other skills stay available for
direct testing. `tests/test_orchestrator.py` includes a 12-message routing suite with mixed-intent cases.

## WhatsApp layer

WhatsApp → OpenClaw WhatsApp channel → `idx-orchestrator` skill → `src/whatsapp.py` → `orchestrate()` → agents →
MySQL → formatted reply → WhatsApp.

- `src/whatsapp.py` drops quoted-reply blocks from the incoming message, answers image or voice messages with a
  text-only note, runs the orchestrator, and converts any leftover Markdown to WhatsApp style (`*bold*`, no code
  marks, `label: url` links). Replies over 3,500 characters are cut at a whole listing card.
- Errors reply "Sorry, I hit an issue. Please try again." and go to `data/errors.log` without the message text.
- Phone numbers are hashed before they're used as session keys, so they never appear in file names or logs.
- OpenClaw settings: typing indicator starts as soon as a message arrives (`agents.defaults.typingMode instant`),
  long replies split at paragraph breaks (`channels.whatsapp.streaming.chunkMode newline`), and only allow-listed
  numbers can use the assistant (`dmPolicy allowlist`).

```bash
echo "3 bed homes in Irvine under 1.5M" | python src/whatsapp.py --user 15551234567
```

## Email agent and safety guardrails

`src/email_agent.py` writes four kinds of email from the MLS data:

| Email | Built from |
| --- | --- |
| Weekly market report | `california_sold`: the newest week of sales vs. the week before, 12-month context, recent sales |
| New-listing alert | `rets_property`: listings on the market 7 days or less that match the user's saved search |
| Property summary card | photo, price, beds/baths, size, comp price check, description, listing agent |
| Recommendation digest | the 5 most similar homes with match scores and price checks |

"Email me those" sends whatever was just shown. Emails are HTML with a plain-text copy.

Draft, then approve:

1. Every email starts as a draft. The user sees the full preview, the recipient, and a 4-digit code.
2. It goes out only when the same user replies `SEND <code>` within 30 minutes. "send", "yes" or "ok" alone
   are not enough, and `CANCEL` discards it. A draft can be sent once.
3. With `EMAIL_USER` and `EMAIL_PASSWORD` in `.env` (a Gmail app password), it is sent over Gmail SMTP. Without
   them, an approved email is saved to `data/outbox/` instead.

Guardrails: one valid recipient per email, no line breaks in addresses or subjects, at most 10 sends per user
per day (`EMAIL_DAILY_LIMIT`), at most 50 listings per email, and a send log (`data/email/email_log.jsonl`)
that masks addresses and never records credentials. `tests/test_email_safety.py` (40 tests) checks each rule.

```bash
python src/email_agent.py report --city Irvine --out report.html   # preview the weekly report template
```

## Repo layout

```
docs/      architecture, schema notes, glossary, RESO field definitions
src/       agent code (WhatsApp handler, orchestrator, email, parser, search, market, embeddings, recommendations, RAG)
skills/    OpenClaw skills
tests/     pytest suites
scripts/   setup and utility scripts
sql/       reusable SQL (sanity checks, analytics)
data/      local MLS dumps (git-ignored, confidential)
```

## Data handling

MLS data is confidential. SQL dumps, `.env`, embeddings, sessions, email logs, and the outbox live in `data/`
or `.env`, which are git-ignored and never committed.

Data notes (details in [docs/schema.md](docs/schema.md)): the export is smaller than the handbook describes
(about 154,000 rows rather than 667,000), sold data covers six months of 2026, the listing-ID join between the
tables matches no rows (they are linked by city and ZIP instead), and pool/view flags are stored as `'1'`.
