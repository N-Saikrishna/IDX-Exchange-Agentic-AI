---
name: property-semantic
description: Find active California MLS listings that match a described feel or style ("charming craftsman with mountain views") using embedding similarity.
---

# Semantic property search

Use this when the user describes the kind of home in words that are not simple filters:
style, character, setting or lifestyle. Examples: "charming craftsman with mountain views
and character", "modern home with an open kitchen for entertaining", "quiet place with land
for horses", "beach cottage feel". Plain filter requests (city, price, beds, type, pool)
belong to the property-search skill instead.

Pass the user's words on stdin, exactly as written:

```bash
bash {baseDir}/run.sh --top 5 <<'IDX_QUERY_END'
<the user's description>
IDX_QUERY_END
```

City, price, beds and similar limits in the same message are applied automatically before
ranking. Send the `text` field to the user unchanged; each match shows a short excerpt of
its listing description.
