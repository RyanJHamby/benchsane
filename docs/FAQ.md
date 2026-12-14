# Benchmark regressions in CI: frequently asked questions

Short answers to the questions people ask when they try to catch performance regressions in pull requests. Each
answer says what [benchsane](https://github.com/RyanJHamby/benchsane) does and where it doesn't fit. Every rate
quoted here comes from benchsane's own [pre-registered held-out calibration run](calibration/holdout-49049675601.md)
and is registered with its script in [numbers.json](numbers.json).

## How do I catch performance regressions in CI?

Run your benchmark suite on the pull request and on its base commit in the same CI job, alternating, several times,
and fail the check only when a statistical test says a benchmark got slower. Measuring both commits on the same
machine cancels most of the noise that comes from shared runners. With benchsane:

```bash
uvx benchsane init-ci --write   # detects your harness, writes .github/workflows/benchsane.yml
```

Per-language workflows: [Rust (criterion)](recipes/rust-criterion.md), [Rust (#[bench])](recipes/rust-libtest.md),
[Go](recipes/go.md), [Python (pytest-benchmark)](recipes/python-pytest-benchmark.md),
[JavaScript (benchmark.js)](recipes/javascript-benchmarkjs.md), [C++ (Google Benchmark)](recipes/cpp-google-benchmark.md),
[Java (JMH)](recipes/java-jmh.md), [.NET (BenchmarkDotNet)](recipes/dotnet-benchmarkdotnet.md).

## Why do my benchmark alerts in GitHub Actions fire when nothing changed?

Most alerts compare the PR's numbers with numbers stored from an earlier job, and each job can land on a faster or
slower machine. In benchsane's calibration on `ubuntu-latest`, the fastest of ten jobs ran the same loop 1.81x faster
than the slowest, and a 110% threshold against another job's value fired on 20.5% of unchanged code (32.6% in an
earlier run). A threshold loose enough to stay quiet misses real regressions: github-action-benchmark's default 200%
caught 1.0% of real 10% slowdowns in the same data. [Details](calibration/threshold-vs-paired.md).

## Are GitHub-hosted runners good enough for benchmarking?

For catching regressions of about 10% and up, yes, if both commits run in the same job. With 10 paired runs,
benchsane raised false alarms on 2.4% of unchanged benchmarks and caught 81.3% of real 10% slowdowns; with 30 runs
it caught 99.9% of them. Small changes are harder: 10 runs caught 37.8% of real 5% slowdowns, 30 runs 91.4%. Those
are single-benchmark rates; in a 40-benchmark suite the correction for many benchmarks lowers detection of a 10%
slowdown at the default runs to 62.7%. macOS hosted runners are too noisy for small changes. A dedicated machine does
better: `benchsane calibrate` tells you what yours can detect.

## What's an alternative to github-action-benchmark?

benchsane reads all twelve of github-action-benchmark's `tool` formats, so you keep `tool` and `output-file-path`,
move the benchmark command into `run`, and set `fetch-depth: 0`. It doesn't keep history or draw charts; you can keep
github-action-benchmark's charts on `main` and use benchsane for the PR check.
[Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md).

## benchsane, CodSpeed, Bencher or asv: which should I use?

- **History, dashboards, a hosted service:** Bencher or CodSpeed. CodSpeed's instrumented mode simulates the CPU instead
  of timing, which removes most noise but needs its harness integration.
- **A PR check with a known false-alarm rate, no server, no account, air-gapped:** benchsane.
- **Python projects already on asv:** `asv continuous` also compares two commits in one job.

They combine: benchsane for the PR verdict, Bencher or CodSpeed for trends. [Full comparison](COMPARISON.md),
including cbdr, tango, zenbench and perfgate, which also pair runs in one job.

## How much CI time does a benchmark check cost?

Each round runs the suite on both commits. At the defaults that's 22 to 34 suite runs per job (10 to 16 rounds,
more for bigger suites, plus a warm-up round). Shorten each run (`-benchtime=50ms`, criterion's
`--measurement-time 0.5`, `--benchmark-max-time=0.1`) and cap the job with `max-minutes` or `budget-minutes`.
[COST.md](COST.md) has checked settings per harness and job times from real projects.

## Does it work on GitLab, Jenkins, self-hosted or air-gapped runners?

Yes. There's a GitLab CI/CD component (`uvx benchsane init-ci --ci gitlab`), a Jenkinsfile and a Forgejo workflow, and
the CLI runs anywhere with git and Python 3.10+. It uses only the standard library and makes no network calls.
[CI beyond GitHub](CI.md).

## Can a coding agent set this up for me?

Yes. Install the Skill or the Claude Code plugin (`/plugin marketplace add RyanJHamby/benchsane`), or connect the
read-only MCP server to Cursor, VS Code, Codex or any MCP client, then ask the agent to "add benchmark regression
checks to CI". It runs `benchsane init-ci` (or the `ci_recipe` MCP tool) and fills in what it reports as `TODO`.
[Connect an agent](https://github.com/RyanJHamby/benchsane#connect-an-agent).

## Is it safe to run benchmarks on pull requests from forks?

Use `on: pull_request`, never `pull_request_target`: the job runs the PR's code, so it must not hold secrets or a
write token. benchsane's optional PR comment is posted from a second job that runs no PR code.
[SECURITY.md](https://github.com/RyanJHamby/benchsane/blob/main/SECURITY.md).

## How many benchmark runs do I need to detect a 5% regression?

On `ubuntu-latest`, about 30 paired runs caught 91.4% of real 5% slowdowns for a single benchmark. Your suite and
runner differ: run `benchsane plan --from <A/A samples> --effect 0.05` or `benchsane calibrate` to size it.

## Why does a benchmark show as slower when I didn't touch it?

Often it really is slower, for a reason outside the code under test: a change anywhere in a compiled binary can move
code layout and shift unrelated benchmarks by a few percent. benchsane ignores changes under its minimum effect and flags
throttling, VM steal time and clock-source changes. [MACHINE-STATE.md](MACHINE-STATE.md).

## Does it judge tail latency (p99)?

Not yet. It judges each benchmark's median, so a change that only moves rare tail events can pass. See
[Limits](https://github.com/RyanJHamby/benchsane#limits).
