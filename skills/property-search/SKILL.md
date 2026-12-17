---
name: property-search
description: Search active California MLS listings from a free-text request, or show recent sold homes (comps) for a city. Uses the IDX MLS database.
---

# Property search

Use this for any request to find homes or to see what recently sold in a city.
All data comes from the IDX MLS database; never use the web for listings.

## Find active listings

Pass the user's request on stdin, exactly as written, inside this heredoc:

```bash
bash {baseDir}/run.sh search <<'IDX_QUERY_END'
<the user's request>
IDX_QUERY_END
```

Options (put them after `search`):
- `--page N` for the next page when the user asks for more. Re-send the same request text.
- `--sort price_desc` for priciest first, `--sort newest` for newest listings. Default is cheapest first.
- `--limit N` results per page, default 5, at most 50.

When the user refines an earlier search ("only ones with a pool", "under 900k instead"),
combine it with the earlier request into one full request, for example
"3 bed condos in Irvine under 900k with a pool", and search again.

## Recent sales (comps) for a city

```bash
bash {baseDir}/run.sh comps --months 12 <<'IDX_QUERY_END'
<city name>
IDX_QUERY_END
```

## Replying

The JSON output has a ready-made WhatsApp message in `text`. Send that text as your reply,
unchanged, and add one short line first if `warnings` is not empty.
The other fields (`filters`, `total`, `listings`, `summary`, `sales`) are there if the user asks for details.
