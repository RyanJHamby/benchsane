# Coming from github-action-benchmark

benchsane reads the same benchmark output files, with the same `tool` names. What changes is how a
regression is judged.

github-action-benchmark compares one run on the PR with a stored value from an earlier run, often on
a different machine, and raises an alert when the ratio passes `alert-threshold` (default 200%). Shared
CI runners vary a lot from run to run, so a threshold either fires on noise or has to be set loose
enough to miss real regressions.

benchsane runs the base commit and the PR on the **same runner, alternating**, several times. Then it asks,
for each benchmark, whether the PR was consistently slower or faster across those paired runs. The
answer comes with an interval, and it is corrected for the number of benchmarks in the suite. A
40-benchmark suite doesn't raise false alarms 40 times as often as one benchmark.

## The change to your workflow

Before:

```yaml
- run: go test -bench . -run '^$' | tee output.txt
- uses: benchmark-action/github-action-benchmark@v1
  with:
    tool: go
    output-file-path: output.txt
    fail-on-alert: true
```

After:

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0            # benchsane needs the base commit too
# ... your toolchain setup, unchanged ...
- uses: RyanJHamby/benchsane@main
  with:
    tool: go
    output-file-path: output.txt
    run: go test -bench . -run '^$' > output.txt   # the command moves into the action
    fail-on-alert: true
```

The benchmark command moves into `run`, because benchsane has to run it itself, once per commit per
round. Set the trigger to `pull_request`. A full example is in [action/bench.workflow.yml](action/bench.workflow.yml).

## Inputs

| github-action-benchmark | benchsane | Notes |
|---|---|---|
| `tool` | `tool` | All twelve: `cargo`, `go`, `benchmarkjs`, `pytest`, `googlecpp`, `catch2`, `julia`, `jmh`, `benchmarkdotnet`, `benchmarkluau`, `customSmallerIsBetter`, `customBiggerIsBetter` ([INPUT-FORMATS.md](INPUT-FORMATS.md) lists where benchsane reads a different number). Rust criterion: `cargo bench -- --output-format bencher` (the libtest bench format; criterion's default output isn't parsed). |
| `output-file-path` | `output-file-path` | Relative to the repository root. |
| (a `run:` step before the action) | `run` | Must write `output-file-path`. |
| `fail-on-alert` | `fail-on-alert` or `fail-on-regression` | Fails the job if any benchmark is reliably slower by at least `min-effect`. |
| `alert-threshold`, `fail-threshold` | `min-effect` (default 0.01) | Not a noise guard: a change smaller than this counts as no real change even when it's consistent. Noise is handled by the paired runs. |
| `comment-on-alert`, `comment-always`, `github-token` | `mode: comment` in a second job; see "PR comments" below | The job that runs PR code never needs a write token. |
| `summary-always` | always on | The verdict table goes to the job summary. |
| `external-data-json-path`, `auto-push`, `gh-pages-branch` | none | No stored history is needed, because both sides are measured in the same job. You can keep github-action-benchmark on `push` to main for its charts. |
| (none) | `setup` | Run once in each checkout before measuring, e.g. a build. |
| (none) | `runs`, `max-minutes` | Rounds of base+PR. The default grows with suite size; see below. |
| (none) | `aa` | Runs the base against itself, to see how noisy your suite is on this runner. |

Outputs: `slower`, `faster`, `report` (Markdown), `json` (every raw value and the design).

## Run time

Each round runs your whole suite twice (base and PR), plus one warm-up round. A suite that takes 30 s
costs about 2 × 30 s × (rounds + 1). The default is 10 rounds, raised for big suites: with the exact
sign test, a benchmark needs enough rounds that "every round agreed" survives the correction for many
benchmarks (12 rounds for 2 benchmarks, 16 for 40). If a run has too few rounds to flag anything, the
summary says so. Use `max-minutes` to cap the time. benchsane never stops below the minimum.

Shorten your suite's own repetition (e.g. `-benchtime`, `--benchmark-min-rounds`) before you cut rounds.
Many short paired rounds beat a few long ones on noisy runners.

## How small a change can your suite catch?

Before you depend on the verdicts, measure your suite against itself on the runner you'll use:

```bash
benchsane calibrate --tool go --run "go test -bench . -run '^$' > output.txt" --output output.txt
```

or, in the Action, `aa: "true"`. Both sides run the same commit, so any "slower" or "faster" is a false alarm.
The summary also estimates, for each benchmark, the smallest change a normal run would catch 80% of
the time, given the noise it just measured. Benchmarks that are too noisy to referee show up here, before
they cost anyone time on a real PR.

## PR comments

benchsane keeps one comment on the PR and edits it on every push, like `comment-always` with a sticky comment. The job that runs the PR's code keeps a read-only token: it uploads the report as an artifact, and a second job, which runs no PR code, posts it with `mode: comment`. [docs/action/bench.workflow.yml](action/bench.workflow.yml) has the whole workflow:

```yaml
      - if: always() && steps.benchsane.outputs.report != ''
        uses: actions/upload-artifact@v7
        with: {name: benchsane-report, path: "${{ steps.benchsane.outputs.report }}"}
  comment:
    needs: bench
    if: always() && github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    permissions: {pull-requests: write}
    steps:
      - uses: actions/download-artifact@v8
        with: {name: benchsane-report}
      - uses: RyanJHamby/benchsane@main
        with: {mode: comment, report-file: summary.md}
```

- One comment per `comment-key` (default `benchsane`). In a matrix, pass the matrix value so each OS or toolchain keeps its own comment.
- Only a comment by `comment-author` (default `github-actions[bot]`, the default token's identity) is edited. If `github-token` is a PAT or an app token, set `comment-author` to that account.
- Commenting never fails the job. A missing permission, a fork PR or an API error prints a warning, and the verdict stays in the job summary and the bench job's exit code.
- `comment-url` is the comment's URL.

## What the verdicts mean

- **slower / faster**: the PR changed this benchmark in every or nearly every round, by at least `min-effect`, after correcting for the suite size.
- **below-threshold**: consistent, but smaller than `min-effect`.
- **no-detectable-difference**: the rounds disagreed. The interval column shows how large a change could still hide in the noise. More rounds narrow it.

Method: paired log-ratios per round, an exact sign-test interval on their median, and a two-sided sign
test with Holm's correction across benchmarks (family-wise false-alarm rate `alpha`, default 5%).
