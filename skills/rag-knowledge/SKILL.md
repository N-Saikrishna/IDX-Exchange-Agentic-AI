---
name: rag-knowledge
description: Answer questions about real estate terms, MLS data fields and columns, and city market summaries from indexed IDX documents, with sources.
---

# Knowledge questions

Use this for questions about what something means or what data exists: real estate terms
("What does DOM mean?", "What is a list-to-close ratio?", "What are comps?"), MLS fields and
tables ("What columns are in california_sold?", "What is L_Keyword2?"), and quick market facts
from the stored city summaries. For full, current market analysis of a city use market-stats.

```bash
bash {baseDir}/run.sh <<'IDX_QUERY_END'
<the user's question, exactly as written>
IDX_QUERY_END
```

Send the `text` field to the user unchanged. It cites the documents it used. If it says the
answer is not in the knowledge base, do not answer from general knowledge instead.
