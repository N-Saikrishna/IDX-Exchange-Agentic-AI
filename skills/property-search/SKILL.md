---
name: property-search
description: Find active California MLS listings in a multi-turn chat (remembers the search), or show recent sold homes for a city. Uses the IDX MLS database.
---

# Property search

Use this for every message about finding homes, including follow-ups to an earlier
search: budget or type answers, "only with a pool", "what about Tustin instead",
"show me more", "go back", "start over". All data comes from the IDX MLS database;
never use the web for listings.

## Home search conversation

Send the user's message on stdin, exactly as written, with their id. The script
remembers each user's search, so do not rewrite or combine messages yourself.

```bash
bash {baseDir}/run.sh chat --user <sender id> <<'IDX_QUERY_END'
<the user's message, exactly as written>
IDX_QUERY_END
```

`<sender id>` is the sender's phone number in digits (for example 15551234567).
If you do not know it, leave `--user` out. Never ask the user for their number.

The JSON output:
- `handled: true`: send `reply` to the user unchanged. It is either a short follow-up
  question or ready-made listing cards.
- `handled: false`: the message was not a search (a greeting, thanks, a general question).
  Answer it yourself, briefly.

## List of recent individual sales (comps) for a city

Use this only when the user wants to see specific recent sales. For market questions
(prices, trends, is it a good time to buy) use the market-stats skill instead.

```bash
bash {baseDir}/run.sh comps --months 12 <<'IDX_QUERY_END'
<city name>
IDX_QUERY_END
```

Send the `text` field to the user unchanged.
