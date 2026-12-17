---
name: market-stats
description: California housing market stats for a city or ZIP from IDX MLS sold data - median price, $/sqft, days on market, list-to-close, inventory, monthly trend.
---

# Market stats

Use this for market questions about a city or ZIP: "Is now a good time to buy in San Diego?",
"What's the average price per sq ft in Pasadena?", "Are Irvine condo prices rising?",
"How fast are homes selling in Tustin?". All numbers come from the IDX MLS database;
never use the web for market data.

Pass the user's question on stdin, exactly as written:

```bash
bash {baseDir}/run.sh <<'IDX_QUERY_END'
<the user's question>
IDX_QUERY_END
```

Add `--months 3` (or 6) only when the user asks about a shorter recent period.

Send the `text` field to the user unchanged. It already includes the source line and the
note that this is market data, not financial advice. If the user asks a narrower question
(only the price per sq ft, say), answer it from `summary` and `trend` in one or two lines.

The sold data covers March to September 2026. If asked about earlier years or
year-over-year change, explain that this data only has those months.
