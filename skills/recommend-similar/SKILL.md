---
name: recommend-similar
description: Recommend active MLS listings similar to one the user likes, scored on features and description, with each price checked against recent sales.
---

# Similar-home recommendations

Use this when the user wants homes like a specific listing: "show me homes like the 2nd one",
"anything similar to MLS# 1173107924", "more like 402 Virginia". The listing can be named by
its position in the user's last results, its MLS number, or its street address.

```bash
bash {baseDir}/run.sh --user <sender id> <<'IDX_QUERY_END'
<the user's message, exactly as written>
IDX_QUERY_END
```

Use the same `--user` as the property-search skill (the sender's phone digits); leave it out
if unknown. Send the `text` field to the user unchanged. Each match shows a score out of 100
and whether its price is above, below, or in line with recent comparable sales.
