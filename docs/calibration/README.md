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

Results so far: the [methodology page](../METHODOLOGY.md#6-calibration-measured-not-assumed) has the GitHub-runner false-alarm and power table, and [threshold-vs-paired.md](threshold-vs-paired.md) compares a threshold against a stored value with paired runs, on the same raw data.

## Why it exists

A speed-claim checker is only useful if it almost never calls a real speedup fake. Calibration is how that rate gets measured and published per runner type, rather than asserted.

## Running it on GitHub-hosted runners

[`calibrate.workflow.yml`](calibrate.workflow.yml) is a ready-made manual workflow: ten shards each on Linux x64, Linux arm64 and macOS, so 1,000 A/A trials per runner type at the default 100 per shard. Copy it to `.github/workflows/` to use it. Download the artifacts and pool each runner type's shards with `benchsane calibrate --rescore shard*/calibration.json`.

## Limits

- One workload shape: a CPU-bound loop in a fresh process. Memory-bound, I/O-bound and multi-threaded workloads can behave differently.
- The rates describe this procedure on this host at the time of the run. Runner fleets change; re-run it.
- Percentile bootstrap intervals of medians can be optimistic at small n. That is exactly what the A/A rate at small n will show.
