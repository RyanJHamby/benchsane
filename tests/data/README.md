# Test data

`claims_corpus.jsonl` holds 320 sentences from public GitHub pull-request descriptions. They were found on 2026-12-11 through the GitHub search API with ten queries on speed words such as "faster", "speedup", "reduces latency" and "perf:". Code blocks, tables and lines with links were removed before the corpus was split into sentences. Each row keeps the URL of its pull request.

Labels were written by hand (by Claude, in a cloud session; Ryan is spot-checking them):

- `claim`: `true` if the sentence says something got faster or slower, `false` if not, and `null` when a reader can't tell (for example mixed results, a comparison with another product, or a number with no direction). Rows with `null` are left out of scoring.
- `direction`: `faster` or `slower`.
- `ratio`: the claimed new-over-old time, only when the sentence states one unambiguous value.

Rows 0–199 are `dev`; the extractor was tuned on them. Rows 200–319 are `test`. They were labelled before the extractor was ever run on them, then scored once. One bug found there (`predict\w*` matching "predictions") was fixed afterwards. The journal entry for 2026-12-11 has the numbers.
