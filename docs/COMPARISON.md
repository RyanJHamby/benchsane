# benchsane compared with other benchmark regression tools

Short answers to "which tool should I use to catch performance regressions in CI?". Each row describes
what the tool's own documentation says it does, as of December 2026. Corrections with a source are welcome.

| | benchsane | github-action-benchmark | Bencher | CodSpeed |
|---|---|---|---|---|
| What a PR is compared against | The PR's base commit, measured in the **same job on the same machine**, interleaved in random order | A value stored from an earlier run, usually on a different runner | The history of earlier runs of the same benchmark on a branch | Earlier runs, measured with CPU simulation or on CodSpeed's own runners |
| How a regression is decided | Exact sign-test interval per benchmark, Holm-corrected across the suite, with a minimum effect | Ratio over a threshold (`alert-threshold`, default 200%) | A threshold test you pick: percentage, z-score, t-test, log-normal, IQR, delta IQR or static | CodSpeed's service |
| Runs on | Any CI that can run Python 3.10+; GitHub Action included | GitHub Actions | Any CI; hosted or self-hosted server | CI with the hosted service |
| Needs a server or account | No | No (stores data in a branch) | Yes (hosted or your own) | Yes |
| Network access during a run | None | Pushes to the data branch | Uploads results | Uploads results |
| Keeps history and dashboards | No | Yes (charts on GitHub Pages) | Yes | Yes |
| Reads `cargo`, `go`, `pytest`, `benchmarkjs`, `googlecpp`, `catch2`, custom JSON | Yes, same `tool` names as github-action-benchmark | Yes | Yes, through adapters | Through its own language integrations |

Also worth knowing: [cbdr](https://github.com/asayers/cbdr) by asayers takes the same paired approach (it
samples two builds alternately and estimates the difference in means) and its README is an excellent
explanation of why comparing against a stored run fails. benchsane differs in the test (exact sign test on
medians, no normality assumption), the suite-wide correction, the github-action-benchmark formats and Action,
and the machine-state checks.

## When to use which

- **You want PR checks that don't fire on runner noise, with nothing to host:** benchsane. It measures base and PR in the same job, so a faster or slower runner affects both sides equally. [Measured false-alarm and detection rates on GitHub runners](calibration/threshold-vs-paired.md).
- **You want long-term history and dashboards:** Bencher or CodSpeed, or github-action-benchmark's charts. benchsane doesn't store history; pair it with one of them.
- **You need stable numbers for very small CPU-bound changes:** CodSpeed's CPU simulation doesn't depend on runner speed. It leaves out system calls, so I/O-heavy code is better measured by wall time.
- **You already use github-action-benchmark:** keep your `tool` and `output-file-path` and switch the action. See [MIGRATING.md](MIGRATING.md). You can keep github-action-benchmark for the charts and use benchsane for the PR verdict.
- **You're on GitLab, Jenkins, Forgejo or an air-gapped network:** benchsane is a standard-library Python CLI with no network calls; the CI step is `benchsane bench ...`. See [the CI guide](CI.md).

## Frequently asked

**Why do threshold alerts fire on noise in GitHub Actions?** Hosted runners vary from job to job. In our calibration, two `ubuntu-latest` jobs differed 2.34x in loop speed, and a 110% threshold against another job's value fired on 32.6% of unchanged code. [Details](calibration/threshold-vs-paired.md).

**How does benchsane avoid that?** It runs the base and the PR alternately in the same job, several times, and judges each benchmark on the paired differences. Shared slowdowns cancel out. With 10 paired runs it raised false alarms on 1.5% of unchanged benchmarks and caught 75.5% of real 10% slowdowns on the same runners.

**Is a benchmark regression a statistical question?** Yes: "is the PR slower, or did it run on a slower moment?". benchsane answers with an interval and a family-wise error rate across the whole suite. [Methodology](METHODOLOGY.md).

**How do I know what my own runner can detect?** `benchsane calibrate --tool go --run "..." --output out.txt` runs your suite against itself and reports the smallest change it would catch.

**Does it work with AI coding agents?** Yes. It ships a Skill and a read-only MCP server, so agents check a machine before measuring and back speed claims with evidence. See the README's "Connect an agent".

## Sources

- github-action-benchmark: [README](https://github.com/benchmark-action/github-action-benchmark) (`alert-threshold`, data branch).
- Bencher: [Thresholds and alerts](https://bencher.dev/docs/explanation/thresholds), [self-hosting](https://bencher.dev/docs/).
- cbdr: [README](https://github.com/asayers/cbdr).
- CodSpeed: [CPU simulation](https://codspeed.io/docs/instruments/cpu), [walltime and macro runners](https://codspeed.io/docs/instruments/walltime).
