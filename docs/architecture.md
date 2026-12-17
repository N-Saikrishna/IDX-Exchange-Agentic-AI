# Architecture

How a WhatsApp message becomes an answer from the two MLS tables.

## Multi-agent flow

```mermaid
flowchart TD
    U[User on WhatsApp] --> WA[OpenClaw WhatsApp channel<br/>allow-listed numbers, typing indicator]
    WA --> AG[OpenClaw agent: idx-assistant<br/>gpt-5.4-mini, AGENTS.md rules]
    AG -->|exec, one command| SK[idx-orchestrator skill]
    SK --> WH[whatsapp.py<br/>clean input, hash sender, format reply, catch errors]
    WH --> AP{Pending email draft and<br/>reply is SEND code / CANCEL?}
    AP -->|yes| SEND
    AP -->|no| ORC{orchestrator.py<br/>classify into tasks}

    ORC -->|search| PS[propertySearchAgent<br/>conversation.py, nl_parser.py,<br/>property_search.py, semantic_search.py]
    ORC -->|market| MS[marketStatsAgent<br/>market_stats.py]
    ORC -->|recommend| RE[recommendationAgent<br/>recommend.py]
    ORC -->|knowledge| RAG[ragAgent<br/>rag.py]
    ORC -->|email, runs last| EM[emailDraftAgent<br/>email_agent.py]

    PS --> RP[(rets_property<br/>55,212 active listings)]
    PS --> EMB[(Listing embeddings<br/>55,191 x 1536)]
    MS --> CS[(california_sold<br/>98,552 sales, Mar-Sep 2026)]
    MS --> RP
    RE --> RP
    RE --> EMB
    RE -->|comp check| CS
    RAG --> KB[(Knowledge index<br/>glossary, schema notes,<br/>RESO field definitions,<br/>market summaries)]
    EM --> RP
    EM --> CS
    EM --> DR[Draft + 4-digit code<br/>shown to the user]
    DR -. user replies SEND code .-> SEND[Send approved email<br/>Gmail SMTP, or outbox if not configured]

    PS & RE & EM <--> SES[(Session per user<br/>filters, last results, draft)]
    PS & MS & RE & RAG & EM --> MERGE[Merge replies<br/>one section per agent]
    MERGE --> WH
    WH -->|reply text, copied exactly| AG --> WA --> U
```

## Components

| Component | File | Role |
|---|---|---|
| WhatsApp channel | OpenClaw config | Receives and sends messages; only allow-listed numbers; splits long replies at paragraph breaks |
| Agent | `~/.openclaw/workspace/AGENTS.md` | Sends every real estate message to one command and returns its reply unchanged; no web search |
| WhatsApp handler | `src/whatsapp.py` | Drops quoted replies and media, hashes the sender number into a session key, formats the reply, returns a friendly error on failure |
| Orchestrator | `src/orchestrator.py` | One LLM call splits the message into tasks for five agents; runs them and merges the replies |
| propertySearchAgent | `src/conversation.py`, `src/nl_parser.py`, `src/property_search.py`, `src/semantic_search.py` | Filter search with multi-turn memory, or search by description |
| marketStatsAgent | `src/market_stats.py` | Prices, $/sqft, days on market, list-to-close, months of inventory, monthly trend |
| recommendationAgent | `src/recommend.py` | Similar listings, scored and price-checked against comps |
| ragAgent | `src/rag.py` | Answers definitions and data-field questions from indexed documents, with sources |
| emailDraftAgent | `src/email_agent.py` | Weekly market report, new-listing alert, property summary, recommendation digest; draft then approve |
| Session store | `src/session.py` | One JSON file per user (2-hour expiry): filters, last results, pending email draft |
| Embeddings | `src/embeddings.py` | `text-embedding-3-small` vectors of each listing's description, type, style, and view |

## How the orchestrator routes

- The classifier returns a list of tasks, each with a standalone query, the city, and (for recommend) the listing
  reference. One task is a single-agent request; two or more is a "mixed" request.
- Market and knowledge tasks run in parallel threads. Search and recommend share the user's session, so they run
  in order, letting "homes like the 2nd one" use listings the search just found. Email runs last so it can use
  this turn's results.
- In a mixed request the search shows listings right away instead of asking follow-up questions.
- If one agent fails, its section says so and the others still answer.

Example: "Find me affordable homes in Pasadena and tell me whether prices are rising" becomes a search task
("affordable homes in Pasadena", capped at Pasadena's median sold price) and a market task, run in parallel and
merged into one reply with a Listings section and a Market section.

## Scoring and calculations

- **Recommendation score (100):** price within $50k/$150k/$300k (20/12/5), same bedrooms (15), same city (15),
  size within 300/700 sq ft (10/5), plus description similarity x 40.
- **Comp check:** sales in the same city in the last 6 months of data, living area within 20% (same property type
  when at least 3 exist). Comp price = median sold $/sqft x the listing's sq ft. Within 5% is "in line".
- **Market type:** months of inventory = active listings / sales per month. Under 3 is a seller's market, 3 to 6
  balanced, over 6 a buyer's market.
- **Time windows** are measured back from the newest valid sale (2026-09-17), not from today.

## Data sources

- **`rets_property`**: 55,212 active residential listings, 126 columns. Search, descriptions for embeddings,
  recommendations, active counts for months of inventory, listing alerts.
- **`california_sold`**: 98,552 closed residential sales, 46 columns, March 18 to September 17, 2026. Market
  stats, comps, weekly market report.
- **Linking:** the listing-ID join matches 0 rows in this export, so the tables are linked by city and ZIP
  (846 shared cities). Field-by-field notes are in [schema.md](schema.md).
- **Knowledge base:** [glossary.md](glossary.md), [schema.md](schema.md), [reso_fields.md](reso_fields.md)
  (RESO Data Dictionary 2.0 definitions), and generated market summaries for the 40 most active cities.

## Safety rules

| Rule | How it is enforced |
|---|---|
| No email without approval | Every email is a draft; it is sent only on "SEND <code>" from the same user within 30 minutes; a draft is sent once; "send" or "yes" alone is not enough |
| No credentials in logs | Secrets live in `.env` (git-ignored); the send log masks addresses and records only error types |
| No bulk export | Every query is capped at 50 rows; emails hold at most 50 listings |
| No outbound without oversight | Daily send limit per user; one recipient per email; no line breaks in addresses or subjects |
| Only MLS data | The agent has web tools disabled and answers only through the IDX command |
| Privacy | Phone numbers are hashed before use as session keys; MLS data, sessions, and logs stay in git-ignored `data/` |

Each rule has tests in `tests/test_email_safety.py`, `tests/test_whatsapp.py`, and `tests/test_orchestrator.py`.
