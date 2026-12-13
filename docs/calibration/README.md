# Calibration

`benchsane calibrate` measures how often `ab`'s paired analysis gives a wrong answer on a given host, instead of assuming the nominal rate.

It runs two kinds of trial, shuffled together, each a full randomized-block run in fresh processes:

- **A/A.** Both arms run the same workload. A trial whose interval excludes 1 is a false positive.
- **Planted slowdown.** The candidate runs the workload (1 + e) times longer. A trial that calls it slower is a detection.

The workload is a Python loop sized to `--target-ms`. Interpreter startup dilutes a planted effect, so the report shows the measured (effective) effect next to the nominal one. The minimum detectable effect is the smallest effective effect detected in at least 80% of trials, interpolated.

Raw paired samples go into `calibration.json`, so the statistic can be changed and re-scored on the same data:

```bash
benchsane calibrate --out cal/2026-12-10-laptop --trials 50     # run
benchsane calibrate --rescore cal/2026-12-10-laptop/calibration.json --levels 0.99 --n-values 10,20
benchsane calibrate --rescore cal/2026-12-10-laptop/calibration.json --ci-method sign
```

Results so far: [two runs side by side](#results-two-runs-side-by-side) below, the [methodology page](../METHODOLOGY.md#6-calibration-measured-not-assumed) has the GitHub-runner false-alarm and power table, and [threshold-vs-paired.md](threshold-vs-paired.md) compares a threshold against a stored value with paired runs, on the same raw data.

## Results: two runs side by side

Both runs used the same workflow and the same analysis scripts. The exploratory run is the data the sign test and
the defaults were chosen on. The held-out run was pre-registered in `journal/decisions.md` before it was
dispatched, scored blind, and is what the README quotes. Linux runners, 1,000 trials per cell. Brackets are 95%
Clopper-Pearson intervals; the threshold rows compare values from different jobs, so they get none.

| | Exploratory, [48699042389](threshold-vs-paired.md) | Held-out, [49049675601](holdout-49049675601.md) |
|---|---:|---:|
| ubuntu-latest, paired 10 runs, false alarms | 1.5% | 2.4% [1.5, 3.6] |
| ubuntu-24.04-arm, paired 10 runs, false alarms | 2.0% | 1.5% [0.8, 2.5] |
| ubuntu-latest, paired 10 runs, 5% slowdowns caught | 28.2% | 37.8% [34.8, 40.9] |
| ubuntu-latest, paired 10 runs, 10% slowdowns caught | 75.5% | 81.3% [78.7, 83.7] |
| ubuntu-24.04-arm, paired 10 runs, 10% slowdowns caught | 81.0% | 81.1% |
| ubuntu-latest, paired 30 runs, 5% / 10% slowdowns caught | 85.6% / 100.0% | 91.4% / 99.9% |
| ubuntu-latest, loop speed, fastest vs slowest job | 2.34x | 1.81x |
| ubuntu-latest, no change, alert at 110% of another job's value | 32.6% | 20.5% |
| ubuntu-24.04-arm, no change, alert at 110% of another job's value | 23.3% | 26.7% |
| ubuntu-latest, 10% slowdowns caught by a 200% threshold | 4.1% | 1.0% |

The runner fleet changed between the two runs: on ubuntu-latest the spread in loop speed across ten jobs went from
2.34x to 1.81x. The threshold rows moved with it (110% fired on 32.6% of unchanged code, then 20.5%), because a
threshold's error rate depends on which machines the two jobs landed on. The paired rows stayed close, because both
sides of every pair ran on the same machine. The held-out run missed one pre-registered bar: three ubuntu-latest
detection rates came out higher than published, and its false-alarm rate (2.4%) sits just above the exploratory
1.5%, which is about what the exact sign test at 10 pairs should give (2.15%). Every value here is registered in
[numbers.json](../numbers.json), and `bash scripts/reproduce.sh` regenerates both runs from the raw data.

## Why it exists

A speed-claim checker is only useful if it almost never calls a real speedup fake. Calibration is how that rate gets measured and published per runner type, rather than asserted.

## Running it on GitHub-hosted runners

[`calibrate.workflow.yml`](calibrate.workflow.yml) is a ready-made manual workflow: ten shards each on Linux x64, Linux arm64 and macOS, so 1,000 A/A trials per runner type at the default 100 per shard. Copy it to `.github/workflows/` to use it. Download the artifacts and pool each runner type's shards with `benchsane calibrate --rescore shard*/calibration.json`.

## Limits

- One workload shape: a CPU-bound loop in a fresh process. Memory-bound, I/O-bound and multi-threaded workloads can behave differently.
- The rates describe this procedure on this host at the time of the run. Runner fleets change; re-run it.
- Percentile bootstrap intervals of medians can be optimistic at small n. That is exactly what the A/A rate at small n will show.
