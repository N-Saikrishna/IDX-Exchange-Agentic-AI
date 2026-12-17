# Reflection

IDX Multi-Agent Real Estate Assistant, Summer 2026.

## What I built

A WhatsApp real estate assistant on OpenClaw that answers from two MLS tables (55,212 active listings and 98,552
sales). One orchestrator routes each message to five agents: listing search, market stats, recommendations, a
RAG knowledge base, and email. All 10 required features work end to end, covered by about 160 tests.

## What worked

- **One entry point.** Sending every message through a single orchestrator command made the agent far more
  reliable than letting it choose among separate skills, and made mixed questions ("affordable homes in
  Pasadena, and are prices rising?") easy to run in parallel.
- **LLM for language, code for rules.** The model turns text into a strict JSON schema; code then checks it
  against the data (979 known cities, typo matching, price sanity checks). Anything safety-related, like email
  approval, is plain code rather than a model decision.
- **Checking prices against real sales.** Comparing each recommendation with nearby sales of similar size
  (median $/sqft) gave answers like "26.8% below 8 recent comps (~$526,096)" for a $385,000 Pasadena condo, which is more useful than a similarity score alone.
- **Draft, then approve with a code.** Emails need "SEND <code>" from the same user within 30 minutes. A safety
  suite of 40 tests covers approval, expiry, header injection, rate limits, and credentials never being logged.
- **Testing against the real data early.** Several handbook assumptions turned out to be wrong for this export,
  and finding that in Week 1 saved rework later.

## Challenges and how I handled them

- **The data differed from the handbook.** About 154,000 rows instead of 667,000; sales cover six months of
  2026, not 2021 to 2025; the listing-ID join matches 0 rows; pool/view flags are `'1'`, not `'True'`; there are
  junk prices and typo dates up to 2072. I linked the tables by city and ZIP, measured time windows back from the
  newest real sale, filtered bad rows, and documented each finding in the schema notes.
- **Model provider.** Gemini kept failing on student-plan quotas, so I switched to OpenAI (gpt-5.4-mini and
  text-embedding-3-small).
- **Agent behavior.** The OpenClaw agent sometimes searched the web for listings, reworded replies (dropping
  sources and price checks), or ran commands in the background. I disabled web tools, cut it to 8 allowed tools,
  and gave it exact commands with a rule to return replies unchanged.
- **LLM inconsistency.** The parser sometimes turned "over $2M" into $2,000,001, and the RAG model sometimes
  cited a source while saying it had no answer. I fixed the first with a prompt rule and the second with a code
  check, and re-ran the tests several times to confirm.
- **Missing documents.** The Real Estate Data Primer and Trestle docs were not provided, so the RAG uses the
  public RESO Data Dictionary 2.0, my own glossary, the schema notes, and generated market summaries. The index
  rebuilds with one command if the official documents arrive.

## What I would change

- **Refresh the data** with the updated tables IDX now offers, then re-check whether the listing-ID join works.
- **Add database indexes** on `california_sold` (City, CloseDate); per-city reads are currently cached in code
  instead.
- **Call the orchestrator as a native OpenClaw tool** instead of a shell command whose reply the agent must copy.
  That would remove the rewording risk and save several seconds per reply (about 15 to 20 seconds through the
  agent versus about 5 seconds direct).
- **Move sessions and logs to a database** so they hold up with many users at once.
- **Schedule weekly reports and listing alerts**, still drafted for approval rather than sent automatically.
- **Build an answer-quality test set** (real questions with expected answers) to measure changes, not just check
  that they run.
