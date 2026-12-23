# benchsane compared with other benchmark regression tools

Short answers to "which tool should I use to catch performance regressions in CI?". Each row describes
what the tool's own documentation says it does, as of December 2026. Corrections with a source are welcome. Last checked 2026-12-13.

| | benchsane | github-action-benchmark | Bencher | CodSpeed |
|---|---|---|---|---|
| What a PR is compared against | The PR's base commit, measured in the **same job on the same machine**, interleaved in random order | A value stored from an earlier run, usually on a different runner | The history of earlier runs of the same benchmark on a branch | Earlier runs, measured with CPU simulation or on CodSpeed's own runners |
| How a regression is decided | Exact sign-test interval per benchmark, Holm-corrected across the suite, with a minimum effect | Ratio over a threshold (`alert-threshold`, default 200%) | A threshold test you pick: percentage, z-score, t-test, log-normal, IQR, delta IQR or static | CodSpeed's service |
| Runs on | Any CI that can run Python 3.10+; GitHub Action included | GitHub Actions | Any CI; hosted or self-hosted server | CI with the hosted service |
| Needs a server or account | No | No (stores data in a branch) | Yes (hosted or your own) | Yes |
| Network access during a run | None | Pushes to the data branch | Uploads results | Uploads results |
| Keeps history and dashboards | No | Yes (charts on GitHub Pages) | Yes | Yes |
| Reads github-action-benchmark's 12 output formats (`cargo`, `go`, `pytest`, `jmh`, `benchmarkdotnet`, …) | Yes, same `tool` names, plus hyperfine, pyperf, BMF, JUnit XML and CSV | Yes | Yes, through adapters | Through its own language integrations |

## Same-job comparison isn't new

Measuring the base and the PR side by side on one machine is an old idea, and several tools already do it.
benchsane builds on them:

- **[asv continuous](https://asv.readthedocs.io/)** (airspeed velocity, Python) runs two commits in the same job,
  interleaved. Quansight [measured it on GitHub Actions in August 2021](https://labs.quansight.org/blog/github-actions-benchmarks)
  and found 3.7% false positives (4 of 108) with asv's default interleaved passes, against 10 to 12.5% without
  interleaving. That post is the clearest early evidence that pairing works on hosted runners.
- **[cbdr](https://github.com/asayers/cbdr)** samples two builds alternately and estimates the difference in means. Its
  README explains well why comparing against a stored run fails.
- **[tango](https://docs.rs/crate/tango-bench/latest)** (Rust) runs the baseline and candidate functions interleaved in one
  process ("paired benchmarking").
- **[perfgate](https://docs.rs/perfgate-app)** has a paired mode that alternates baseline and candidate commands and
  tests the differences (a Welch t-test, per its source comments).
- **[zenbench](https://docs.rs/crate/zenbench)** (Rust) shuffles benchmarks within each round and compares paired
  round differences with a bootstrap interval and a Wilcoxon signed-rank test; it has a self-compare mode for CI.
- **[openpgpjs/github-action-pull-request-benchmark](https://github.com/openpgpjs/github-action-pull-request-benchmark)**,
  a fork of github-action-benchmark, compares the PR with its base measured in the same workflow, using a ratio
  threshold.
- **[benchstat](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat)** (Go) compares two sets of runs with a
  Mann-Whitney test; it doesn't run anything itself.
- **[mew](https://mew.readthedocs.io/)** (Python, on Google Benchmark) runs micro-benchmarks and gates on a percent
  threshold between saved result files, flagging rows whose coefficient of variation is above 25% as too noisy.
- **Instruction counting** ([iai-callgrind](https://crates.io/crates/iai-callgrind), CodSpeed's CPU simulation)
  avoids wall-clock noise altogether, at the cost of not seeing I/O, syscalls and real cache or thread effects.

What benchsane adds, taken together: it is language-agnostic and reads github-action-benchmark's output formats and
inputs; it decides with an exact, distribution-free sign test per benchmark and controls the false-alarm rate across
the whole suite (Holm); it publishes calibration data from GitHub's runners with the raw data and scripts; it
counterbalances run order and checks the machine (frequency, heat, throttling, VM steal, clock source) for
interference; and it needs no server, account or network. If one of the tools above fits your stack, it may well be
the better choice: tango and zenbench, for instance, measure inside one process with less overhead.

## When to use which

- **You want PR checks with a known false-alarm rate, with nothing to host:** benchsane. It measures base and PR in the same job, so a faster or slower runner affects both sides equally. The cost is CI time: 22 to 34 suite runs per job at the defaults, depending on suite size. [Measured false-alarm and detection rates on GitHub runners](calibration/threshold-vs-paired.md).
- **You want long-term history and dashboards:** Bencher or CodSpeed, or github-action-benchmark's charts. benchsane doesn't store history; pair it with one of them.
- **You need stable numbers for very small CPU-bound changes:** CodSpeed's CPU simulation doesn't depend on runner speed. It leaves out system calls, so I/O-heavy code is better measured by wall time.
- **You already use github-action-benchmark:** keep your `tool` and `output-file-path`, move the benchmark command into `run`, and add `fetch-depth: 0`. benchsane reads all twelve of its `tool` formats, plus hyperfine, pyperf, BMF, JUnit XML and CSV ([INPUT-FORMATS.md](INPUT-FORMATS.md)). It keeps no history. A sticky PR comment is opt-in, from a second job that runs no PR code ([recipe](MIGRATING.md#pr-comments)). See [MIGRATING.md](MIGRATING.md). You can keep github-action-benchmark for the charts and use benchsane for the PR verdict.
- **You're on GitLab, Jenkins, Forgejo or an air-gapped network:** benchsane is a standard-library Python CLI with no network calls; the CI step is `benchsane bench ...`. See [the CI guide](CI.md).

## Frequently asked

**Why do threshold alerts fire on noise in GitHub Actions?** Hosted runners vary from job to job. In four calibration runs, across 10 `ubuntu-latest` jobs each, the fastest ran the same loop 1.81x to 2.34x faster than the slowest, and a 110% threshold against another job's value fired on 20.5% to 38.1% of unchanged code. That the rate itself moves between runs is the point: a threshold's false-alarm rate depends on which machines you happened to get. [All four runs](calibration/four-runs.md).

**How does benchsane avoid that?** It runs the base and the PR alternately in the same job, several times, and judges each benchmark on the paired differences. Shared slowdowns cancel out. Over the same four runs, with 10 paired runs it raised false alarms on 1.5% to 2.5% of unchanged benchmarks and caught 66.2% to 81.3% of real 10% slowdowns and 27.0% to 37.8% of real 5% slowdowns. At 30 runs it caught 97.6% to 100% of the 10% slowdowns and 78.5% to 91.4% of the 5% ones. github-action-benchmark's default 200% threshold raised false alarms on 0.0% to 4.1% and caught 1.0% to 9.9% of the 10% slowdowns.

**Do I need benchsane's test for that?** Not always. On Linux runners, running both versions 10 times in one job and alerting when the new median is over 105% of the old one caught more 10% slowdowns than benchsane did, for more false alarms. On macOS runners the same rule fired on 10.0% to 12.6% of unchanged code. [Numbers and caveats](calibration/four-runs.md#a-plain-rule-catches-more-on-linux).

**What does it cost?** CI time. Each round runs the suite once on each commit, so the default 10 to 16 rounds (more for suites with more benchmarks) plus a warm-up round is 22 to 34 suite runs per job. `max-minutes` caps it; running only a subset of benchmarks, or running on a label or nightly, keeps it affordable.

**Is a benchmark regression a statistical question?** Yes: "is the PR slower, or did it run on a slower moment?". benchsane answers with an interval and a family-wise error rate across the whole suite. [Methodology](METHODOLOGY.md).

**How do I know what my own runner can detect?** `benchsane calibrate --tool go --run "..." --output out.txt` runs your suite against itself and reports the smallest change it would catch.

**Does it work with AI coding agents?** Yes. It ships a Skill and a read-only MCP server, so agents check a machine before measuring and back speed claims with evidence. See the README's "Connect an agent".

## Sources

- github-action-benchmark: [README](https://github.com/benchmark-action/github-action-benchmark) (`alert-threshold`, data branch).
- Bencher: [Thresholds and alerts](https://bencher.dev/docs/explanation/thresholds), [self-hosting](https://bencher.dev/docs/).
- cbdr: [README](https://github.com/asayers/cbdr).
- asv on GitHub Actions: [Quansight Labs, Aug 2021](https://labs.quansight.org/blog/github-actions-benchmarks).
- tango: [docs.rs](https://docs.rs/crate/tango-bench/latest); perfgate: [paired mode source](https://docs.rs/perfgate-app/0.15.0/src/perfgate_app/paired.rs.html); zenbench: [METHODOLOGY](https://docs.rs/crate/zenbench/0.1.0/source/METHODOLOGY.md).
- mew: [comparisons and regression gating](https://mew.readthedocs.io/en/latest/guide/regressions.html), [PyPI](https://pypi.org/project/mew-bench/).
- openpgpjs action: [README](https://github.com/openpgpjs/github-action-pull-request-benchmark).
- CodSpeed: [CPU simulation](https://codspeed.io/docs/instruments/cpu), [walltime and macro runners](https://codspeed.io/docs/instruments/walltime).
