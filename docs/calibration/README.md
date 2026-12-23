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

Results so far: [four runs side by side](#results-four-runs-side-by-side) below, the [methodology page](../METHODOLOGY.md#6-calibration-measured-not-assumed) has the GitHub-runner false-alarm and power table, and [threshold-vs-paired.md](threshold-vs-paired.md) compares a threshold against a stored value with paired runs, on the same raw data.

## Results: four runs side by side

All four runs used the same workflow and the same analysis scripts. Only the held-out run was pre-registered for these rates (`journal/decisions.md`) and scored blind. The README quotes the range over the four runs. Raw output and more on each run: [four-runs.md](four-runs.md).

| ubuntu-latest | [48699042389](threshold-vs-paired.md), exploratory | [49049675601](holdout-49049675601.md), held-out | 49289597850 | 49453479783 |
|---|---:|---:|---:|---:|
| 10 runs, false alarms | 1.5% | 2.4% | 1.9% | 2.5% |
| 10 runs, 5% slowdowns caught | 28.2% | 37.8% | 27.0% | 35.2% |
| 10 runs, 10% slowdowns caught | 75.5% | 81.3% | 66.2% | 77.3% |
| 30 runs, 5% slowdowns caught | 85.6% | 91.4% | 78.5% | 89.0% |
| 30 runs, 10% slowdowns caught | 100.0% | 99.9% | 97.6% | 100.0% |
| 10-benchmark suite, 14 runs, 10% slowdowns caught | 61.1% | 67.9% | 51.4% | 64.3% |
| 40-benchmark suite, 16 runs, 10% slowdowns caught | 55.2% | 62.7% | 45.9% | 57.7% |
| Loop speed, fastest vs slowest of 10 jobs | 2.34x | 1.81x | 2.27x | 1.97x |
| No change, alert at 110% of another job's value | 32.6% | 20.5% | 38.1% | 35.8% |
| No change, alert at 200% of another job's value | 2.2% | 0.0% | 4.1% | 0.0% |
| 10% slowdowns caught by a 200% threshold | 4.1% | 1.0% | 9.9% | 3.7% |

A threshold's error rate depends on which machines the two jobs landed on. Pairing cancels that, so false alarms stayed between 1.5% and 2.5% at 10 runs, near the 2.15% the exact sign test gives by design at 10 pairs. Detection still depends on how noisy the machines are, and it moved by up to 15 points between runs.

The held-out run missed one of its pre-registered bars: three ubuntu-latest detection rates came out higher than published. The two later runs came out lower again. Every value here is registered in [numbers.json](../numbers.json), and `bash scripts/reproduce.sh` regenerates all four runs from the raw data.

## Why it exists

A speed-claim checker is only useful if it almost never calls a real speedup fake. Calibration is how that rate gets measured and published per runner type, rather than asserted.

## Running it on GitHub-hosted runners

[`calibrate.workflow.yml`](calibrate.workflow.yml) is a ready-made manual workflow: ten shards each on Linux x64, Linux arm64 and macOS, so 1,000 A/A trials per runner type at the default 100 per shard. Copy it to `.github/workflows/` to use it. Download the artifacts and pool each runner type's shards with `benchsane calibrate --rescore shard*/calibration.json`.

## Limits

- One workload shape: a CPU-bound loop in a fresh process. Memory-bound, I/O-bound and multi-threaded workloads can behave differently.
- The rates describe this procedure on this host at the time of the run. Runner fleets change; re-run it.
- Percentile bootstrap intervals of medians can be optimistic at small n. That is exactly what the A/A rate at small n will show.
