# Architecture (Week 1 draft)

## Request flow

```mermaid
flowchart LR
    U[User] -->|message| WA[WhatsApp]
    WA --> OC[OpenClaw Runtime]
    OC --> ORC{Orchestrator<br/>intent classifier}

    ORC -->|search| PS[propertySearchAgent]
    ORC -->|market| MS[marketStatsAgent]
    ORC -->|recommend| RE[recommendationAgent]
    ORC -->|knowledge| RAG[ragAgent]
    ORC -->|email| EM[emailDraftAgent]

    PS --> RP[(rets_property)]
    RE --> RP
    RE --> CS[(california_sold)]
    MS --> CS
    RAG --> VS[(Vector index<br/>OpenAI embeddings)]
    EM -->|draft| HA{Human approval}
    HA -->|approved| SMTP[Gmail SMTP]

    PS & MS & RE & RAG --> MEM[Session memory]
    MEM --> OC
    OC -->|formatted reply| WA --> U
```

## Components

| Component | Role |
|---|---|
| **Channels** | WhatsApp (primary), email (outbound, gated) |
| **Sessions** | Per-user state: current filters, last results, conversation step |
| **Orchestrator** | Classifies intent and routes to one or more agents; runs agents in parallel for mixed queries |
| **Skills / agents** | Property search, market stats, recommendations, RAG, email drafting |
| **Tools** | Typed async functions: parameterized SQL queries, embedding lookups, email send |
| **Memory** | Short-term session state plus a long-term vector index |
| **LLM** | OpenAI gpt-5.4-mini (reasoning and generation), text-embedding-3-small (vectors) |

## Data sources

- **`rets_property`**: active listings. Used for search, semantic matching (`L_Remarks`), and recommendations.
- **`california_sold`**: closed transactions, Mar–Sep 2026 (4 rows have typo future dates, so queries filter on `CloseDate <= CURDATE()`). Used for market stats and comp validation.
- **Flags:** `PoolPrivateYN` and `ViewYN` store `'1'` for yes and `''` or NULL otherwise (not `'True'`), so filters compare against `'1'`.
- **Scope:** every row in this `rets_property` export is `L_Status = 'Active'` and `L_Class = 'Residential'`.
- **Join:** the listing-ID join (`L_ListingID` = `ListingKey`) matches 0 rows in this export, so the tables are linked on city + ZIP (846 shared cities).

## Safety rules

- Emails are drafted only and sent after explicit user approval.
- All SQL is parameterized, with at most 50 rows per query.
- Secrets live in `.env` only and are never logged.
