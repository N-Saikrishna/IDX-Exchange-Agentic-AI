---
name: idx-orchestrator
description: Single entry point for every IDX real estate message. Routes to listing search, market stats, recommendations, the knowledge base and email drafts, running several at once for mixed questions.
---

# IDX orchestrator

Send every real estate message here, including follow-ups ("under 900k", "show more",
"like the 2nd one", "email me those") and messages that ask for several things at once.

```bash
bash {baseDir}/run.sh --user <sender> <<'IDX_QUERY_END'
<the user's message, exactly as written>
IDX_QUERY_END
```

Use the sender's phone digits for `--user` when shown; otherwise leave `--user` out.
Never ask for a phone number. Reply with the `text` field unchanged.

Agents behind it: search (filters and descriptive search), market, recommend, knowledge (RAG),
email (drafts only; nothing is sent without the user's approval).
