---
name: property-query-parser
disable-model-invocation: true
description: Turn a free-text California home search (city, price, beds, baths, type, pool, view, HOA) into structured rets_property filters.
---

# Property query parser

Use this when the user describes homes they want to find, for example
"3 bed condos in Irvine under 1.5M with a pool".

Run the parser with the `exec` tool. Pass the user's words on stdin, exactly as
written, inside this heredoc (do not put them on the command line):

```bash
bash {baseDir}/run.sh <<'IDX_QUERY_END'
<the user's request>
IDX_QUERY_END
```

The output is JSON:

- `filters`: the parsed filters, for example `{"city": "Irvine", "min_beds": 3, "max_price": 1500000}`.
  Possible keys: city, zip, min_price, max_price, min_beds, min_baths, min_sqft,
  property_type, pool, view, max_hoa, min_year_built.
- `db_filters`: the same filters as rets_property column conditions.
- `warnings`: problems to mention to the user, such as a city with no listings.

Reply briefly with the filters you understood, in plain words, and point out any warnings.
If the request has no usable filters, ask what city and budget they have in mind.
For actual listing results use the property-search skill; this one only parses.
