# Evidence blocks (draft v0)

An evidence block is a small JSON record of one speed comparison: the numbers behind a claim, how they were measured, and how to rerun them. It's meant to travel inside a pull request, so a reviewer, a bot or another agent can check a claim like "2x faster" without taking it on trust.

**Status: draft.** Fields may change before v1. Other tools are welcome to write and read this format; please open an issue if something is missing for your use.

## Making one

```bash
benchsane ab -a './bench_old' -b './bench_new' --out bench/runs/2026-12-10-parse
benchsane export bench/runs/2026-12-10-parse/samples.json --to evidence
```

The output is Markdown to paste into a PR: one readable sentence, then the JSON in a fenced block tagged `benchsane-evidence`.

````markdown
**Speed evidence (benchsane 0.1.0):** Candidate is N% faster than baseline in median process.wall_time (95% CI ...; n=30/30 process runs; <CPU>, ...).

```benchsane-evidence
{ "schema": "benchsane.evidence/v0", ... }
```
````

*No figures above are measurements.*

## Checking one

```bash
benchsane evidence verify pr-body.md                         # consistency only
benchsane evidence verify pr-body.md --samples samples.json  # also recompute from the raw data
```

Exit code 0 means every block passed, 1 means at least one has a problem, and 4 means no block was found.

**Without the samples**, it checks that the block is well formed and internally consistent: the ratio lies inside its own interval, `change_percent` matches the ratio, and the verdict follows from the interval and threshold.

**With the samples**, it also checks that `samples.json` hashes to `samples_sha256`, and recomputes the ratio and interval from the raw data with the method the block names (`comparison.ci.method`: `sign_test_exact` or `percentile_bootstrap`).

Problems mean the block shouldn't be trusted as written. Warnings are caveats to state alongside the claim: few blocks, a host that isn't graded clean, a dirty working tree, or redacted commands that nobody else can rerun.

Neither check proves the benchmark represents real use. A block says what was measured, not whether it was the right thing to measure.

## Fields

Schema: `benchsane schema evidence` (JSON Schema draft 2020-12).

| Field | Meaning |
|---|---|
| `schema` | `benchsane.evidence/v0` |
| `tool`, `created_at` | What wrote the block, and when (UTC) |
| `claim` | The one-sentence claim from `ab`, with its evidence inline |
| `comparison` | Metric, unit, direction (v0: `lower_is_better` only), statistic, `ratio` (candidate / baseline), `change_percent`, `ci` (level, method, ratio bounds), `min_effect`, `verdict`, and sample counts. Same meanings as in [OUTPUT-FORMATS.md](OUTPUT-FORMATS.md) |
| `design` | Randomized blocks: count, warmup rounds, seed, environment padding, and `ab` or `aa` mode |
| `commands` | Baseline and candidate commands, or `<redacted>` |
| `refs` | Commit and dirty flag of the working tree, when known |
| `host` | CPU model, core counts, OS, kernel, architecture, host grade and capture time. No hostname, username or paths |
| `samples_sha256` | SHA-256 of the raw samples as canonical JSON (sorted keys, no whitespace) |
| `rerun` | One command that repeats the measurement with the same seed, or `null` if commands were redacted |

## Design choices

- **A fenced block, not a link.** PR bodies get copied, quoted and archived; a link to a CI artifact expires. The block keeps the claim and its evidence together.
- **A hash, not the samples.** Raw samples are too big for a PR body. The hash lets anyone who has `samples.json` prove it's the data behind the block.
- **Checkable without running.** Re-running needs the code, a runner and minutes of time. Consistency checks are free, so a bot can apply them to every PR.
- **Same vocabulary as the rest of benchsane.** No new names for ratio, interval or verdict.
