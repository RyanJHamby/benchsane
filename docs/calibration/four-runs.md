# Four calibration runs on ubuntu-latest

The same workload and scripts, run four times on GitHub's hosted runners between 2026-12-11 and 2026-12-15. The rates move from run to run by more than one run's confidence interval suggests, so the docs quote the range.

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

- **48699042389** is the data the sign test and the defaults were chosen on.
- **49049675601** is the only run pre-registered for these rates, and it was scored blind. Its detection rates at 10 runs are the highest of the four and its 110% false-alarm rate is the lowest, so quoting it alone flattered benchsane's detection and understated the threshold's false alarms.
- **49289597850 and 49453479783** were pre-registered for the [ledger](../LEDGER.md) checks, not for these rates. They were scored for them afterwards, with the scripts unchanged. The last one has 2,000 trials per cell; the others have 1,000 (900 on macOS in the first run, where one job failed).

**Why a run's interval is too narrow.** The 95% intervals treat trials as independent, but the 1,000 or 2,000 trials of a cell come from only 10 jobs, each on one machine. With an unlucky draw of machines, a whole run detects less. The false-alarm rate moves less, because the sign test's bound doesn't depend on how noisy the machine is.

## A plain rule catches more on Linux

The simplest same-job rule runs both versions 10 times in one job and alerts when the new median is over 105% of the old one. `scripts/simple_rule.py` applies it and benchsane's test to the same 10 pairs of every trial. Only "slower" calls count, so benchsane's no-change rates here are about half the two-sided ones above.

| Called slower, 10 pairs in one job | 48699042389 | 49049675601 | 49289597850 | 49453479783 |
|---|---:|---:|---:|---:|
| ubuntu-latest, no change: simple rule | 1.4% | 1.6% | 4.9% | 1.7% |
| ubuntu-latest, no change: benchsane | 0.7% | 1.4% | 0.9% | 1.3% |
| ubuntu-latest, 10% slowdown: simple rule | 94.6% | 95.0% | 90.8% | 95.7% |
| ubuntu-latest, 10% slowdown: benchsane | 75.5% | 81.3% | 66.2% | 77.3% |
| macos-latest, no change: simple rule | 11.1% | 12.6% | 11.3% | 10.0% |
| macos-latest, no change: benchsane | 0.8% | 0.9% | 1.2% | 1.1% |
| macos-latest, 10% slowdown: simple rule | 73.2% | 77.5% | 75.4% | 76.8% |
| macos-latest, 10% slowdown: benchsane | 33.1% | 38.1% | 35.8% | 34.0% |

On Linux the plain rule catches clearly more 10% slowdowns, for more false alarms (up to 4.9% in one run). On macOS, where the noise is larger than the cutoff, it fires on 10% or more of unchanged code. The sign test keeps its false-alarm rate on both without a cutoff matched to the runner; that is what it buys with the detection it gives up. The 105% cutoff was picked after seeing this data, so this comparison is exploratory.

## Raw output

`bash scripts/reproduce.sh` downloads all four runs and checks every value here. The exploratory and held-out runs' `threshold_vs_paired.py` output is on their own pages, and the held-out run's `parity_rates.py` output is in [PARITY.md](../PARITY.md).

## Raw output: scripts/parity_rates.py, run 48699042389

```
dataset digest bd7c90c9382c10ff81baa81ddbd4533fce727fd3f71c7a3c12855142f8bd65e0

| Runner | Runs | Margin | No change: within | Planted 5%: within | Planted 10%: within | True change = margin: within (error, design <= 2.5%) |
|---|---:|---:|---:|---:|---:|---:|
| macos-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 10 | 3% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| macos-latest | 10 | 5% | 2.1% [1.3, 3.3] | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.2% [0.0, 0.8] |
| macos-latest | 10 | 10% | 20.8% [18.2, 23.6] | 13.1% [11.0, 15.5] | 3.3% [2.3, 4.7] | 0.8% [0.3, 1.6] |
| macos-latest | 20 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 20 | 3% | 1.6% [0.9, 2.6] | 0.4% [0.1, 1.1] | 0.0% [0.0, 0.4] | 0.4% [0.1, 1.1] |
| macos-latest | 20 | 5% | 16.0% [13.7, 18.6] | 3.8% [2.6, 5.2] | 0.1% [0.0, 0.6] | 1.1% [0.5, 2.0] |
| macos-latest | 20 | 10% | 72.8% [69.7, 75.7] | 48.9% [45.6, 52.2] | 11.6% [9.5, 13.8] | 2.2% [1.4, 3.4] |
| macos-latest | 30 | 2% | 0.3% [0.1, 1.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 30 | 3% | 3.6% [2.4, 5.0] | 0.4% [0.1, 1.1] | 0.0% [0.0, 0.4] | 0.9% [0.4, 1.7] |
| macos-latest | 30 | 5% | 30.2% [27.2, 33.3] | 8.0% [6.3, 10.0] | 0.3% [0.1, 1.0] | 1.9% [1.1, 3.0] |
| macos-latest | 30 | 10% | 89.0% [86.8, 91.0] | 67.3% [64.2, 70.4] | 18.4% [16.0, 21.1] | 2.2% [1.4, 3.4] |
| ubuntu-24.04-arm | 10 | 2% | 0.2% [0.0, 0.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-24.04-arm | 10 | 3% | 1.9% [1.1, 3.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| ubuntu-24.04-arm | 10 | 5% | 15.5% [13.3, 17.9] | 1.2% [0.6, 2.1] | 0.0% [0.0, 0.4] | 0.6% [0.2, 1.3] |
| ubuntu-24.04-arm | 10 | 10% | 73.1% [70.2, 75.8] | 42.5% [39.4, 45.6] | 3.2% [2.2, 4.5] | 1.1% [0.6, 2.0] |
| ubuntu-24.04-arm | 20 | 2% | 2.3% [1.5, 3.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-24.04-arm | 20 | 3% | 18.5% [16.1, 21.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 2.0% [1.2, 3.1] |
| ubuntu-24.04-arm | 20 | 5% | 68.9% [65.9, 71.8] | 5.3% [4.0, 6.9] | 0.0% [0.0, 0.4] | 2.8% [1.9, 4.0] |
| ubuntu-24.04-arm | 20 | 10% | 99.7% [99.1, 99.9] | 84.5% [82.1, 86.7] | 8.4% [6.8, 10.3] | 2.8% [1.9, 4.0] |
| ubuntu-24.04-arm | 30 | 2% | 6.9% [5.4, 8.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 1.1% [0.6, 2.0] |
| ubuntu-24.04-arm | 30 | 3% | 42.1% [39.0, 45.2] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.8% [1.1, 2.8] |
| ubuntu-24.04-arm | 30 | 5% | 90.1% [88.1, 91.9] | 6.5% [5.1, 8.2] | 0.0% [0.0, 0.4] | 2.2% [1.4, 3.3] |
| ubuntu-24.04-arm | 30 | 10% | 100.0% [99.6, 100.0] | 94.9% [93.3, 96.2] | 10.7% [8.9, 12.8] | 2.2% [1.4, 3.3] |
| ubuntu-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-latest | 10 | 3% | 0.7% [0.3, 1.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.2% [0.0, 0.7] |
| ubuntu-latest | 10 | 5% | 10.8% [8.9, 12.9] | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-latest | 10 | 10% | 65.2% [62.2, 68.2] | 37.8% [34.8, 40.9] | 3.2% [2.2, 4.5] | 0.8% [0.3, 1.6] |
| ubuntu-latest | 20 | 2% | 1.3% [0.7, 2.2] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.3% [0.1, 0.9] |
| ubuntu-latest | 20 | 3% | 13.9% [11.8, 16.2] | 0.2% [0.0, 0.7] | 0.0% [0.0, 0.4] | 0.9% [0.4, 1.7] |
| ubuntu-latest | 20 | 5% | 58.0% [54.9, 61.1] | 4.4% [3.2, 5.9] | 0.0% [0.0, 0.4] | 1.9% [1.1, 3.0] |
| ubuntu-latest | 20 | 10% | 99.1% [98.3, 99.6] | 81.4% [78.8, 83.8] | 8.1% [6.5, 10.0] | 2.0% [1.2, 3.1] |
| ubuntu-latest | 30 | 2% | 3.9% [2.8, 5.3] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.9% [0.4, 1.7] |
| ubuntu-latest | 30 | 3% | 29.4% [26.6, 32.3] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 1.9% [1.1, 3.0] |
| ubuntu-latest | 30 | 5% | 82.9% [80.4, 85.2] | 4.7% [3.5, 6.2] | 0.0% [0.0, 0.4] | 2.3% [1.5, 3.4] |
| ubuntu-latest | 30 | 10% | 100.0% [99.6, 100.0] | 93.8% [92.1, 95.2] | 9.7% [7.9, 11.7] | 2.3% [1.5, 3.4] |

worst boundary error rate: 2.80%
macos-latest: median absolute paired log-ratio, no change: 6.45% (27000 pairs)
ubuntu-24.04-arm: median absolute paired log-ratio, no change: 3.56% (30000 pairs)
ubuntu-latest: median absolute paired log-ratio, no change: 3.89% (30000 pairs)

Suites at bench's default run count: share of planted 10% slowdowns that clear Holm's first step (p * m < alpha), exact sign test
macos-latest: 1 benchmark(s), 10 runs: 33.2% [30.1, 36.4]
macos-latest: 10 benchmark(s), 14 runs: 16.7% [14.3, 19.3]
macos-latest: 40 benchmark(s), 16 runs: 12.7% [10.6, 15.0]
ubuntu-24.04-arm: 1 benchmark(s), 10 runs: 81.0% [78.4, 83.4]
ubuntu-24.04-arm: 10 benchmark(s), 14 runs: 67.6% [64.6, 70.5]
ubuntu-24.04-arm: 40 benchmark(s), 16 runs: 61.3% [58.2, 64.3]
ubuntu-latest: 1 benchmark(s), 10 runs: 75.5% [72.7, 78.1]
ubuntu-latest: 10 benchmark(s), 14 runs: 61.1% [58.0, 64.1]
ubuntu-latest: 40 benchmark(s), 16 runs: 55.2% [52.1, 58.3]
```

## Raw output: scripts/simple_rule.py, run 48699042389

```
Called slower, 10 pairs in one job. Simple rule: median over 105% of base. benchsane: exact sign test.
macos-latest, no change, simple rule: 100/900 = 11.1%
macos-latest, no change, benchsane: 7/900 = 0.8%
macos-latest, planted 5%, simple rule: 347/900 = 38.6%
macos-latest, planted 5%, benchsane: 102/900 = 11.3%
macos-latest, planted 10%, simple rule: 659/900 = 73.2%
macos-latest, planted 10%, benchsane: 298/900 = 33.1%
ubuntu-24.04-arm, no change, simple rule: 15/1000 = 1.5%
ubuntu-24.04-arm, no change, benchsane: 9/1000 = 0.9%
ubuntu-24.04-arm, planted 5%, simple rule: 433/1000 = 43.3%
ubuntu-24.04-arm, planted 5%, benchsane: 362/1000 = 36.2%
ubuntu-24.04-arm, planted 10%, simple rule: 955/1000 = 95.5%
ubuntu-24.04-arm, planted 10%, benchsane: 810/1000 = 81.0%
ubuntu-latest, no change, simple rule: 14/1000 = 1.4%
ubuntu-latest, no change, benchsane: 7/1000 = 0.7%
ubuntu-latest, planted 5%, simple rule: 392/1000 = 39.2%
ubuntu-latest, planted 5%, benchsane: 282/1000 = 28.2%
ubuntu-latest, planted 10%, simple rule: 946/1000 = 94.6%
ubuntu-latest, planted 10%, benchsane: 755/1000 = 75.5%
```

## Raw output: scripts/simple_rule.py, run 49049675601

```
Called slower, 10 pairs in one job. Simple rule: median over 105% of base. benchsane: exact sign test.
macos-latest, no change, simple rule: 126/1000 = 12.6%
macos-latest, no change, benchsane: 9/1000 = 0.9%
macos-latest, planted 5%, simple rule: 434/1000 = 43.4%
macos-latest, planted 5%, benchsane: 111/1000 = 11.1%
macos-latest, planted 10%, simple rule: 775/1000 = 77.5%
macos-latest, planted 10%, benchsane: 381/1000 = 38.1%
ubuntu-24.04-arm, no change, simple rule: 20/1000 = 2.0%
ubuntu-24.04-arm, no change, benchsane: 6/1000 = 0.6%
ubuntu-24.04-arm, planted 5%, simple rule: 422/1000 = 42.2%
ubuntu-24.04-arm, planted 5%, benchsane: 331/1000 = 33.1%
ubuntu-24.04-arm, planted 10%, simple rule: 960/1000 = 96.0%
ubuntu-24.04-arm, planted 10%, benchsane: 811/1000 = 81.1%
ubuntu-latest, no change, simple rule: 16/1000 = 1.6%
ubuntu-latest, no change, benchsane: 14/1000 = 1.4%
ubuntu-latest, planted 5%, simple rule: 440/1000 = 44.0%
ubuntu-latest, planted 5%, benchsane: 378/1000 = 37.8%
ubuntu-latest, planted 10%, simple rule: 950/1000 = 95.0%
ubuntu-latest, planted 10%, benchsane: 813/1000 = 81.3%
```

## Raw output: scripts/threshold_vs_paired.py, run 49289597850

```
## macos-latest: 10 jobs, 1000 A/A trials
Loop iterations that fit in ~100 ms, by job: 512,582 to 1,704,363 (3.33x)
Median time per iteration, by job: spread 19.83x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 44.8%
  alert at 110%: 43.2%
  alert at 120%: 39.7%
  alert at 150%: 32.3%
  alert at 200%: 25.0%
No change, benchsane paired sign test, 10 runs: 23/1000 = 2.3% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 31/1000 = 3.1% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 48.8%
  alert at 110%: 46.1%
  alert at 120%: 42.0%
  alert at 150%: 33.5%
  alert at 200%: 25.9%
Planted 5%, benchsane paired, 10 runs: 105/1000 = 10.5% detected
Planted 5%, benchsane paired, 30 runs: 448/1000 = 44.8% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 52.4%
  alert at 110%: 49.9%
  alert at 120%: 45.2%
  alert at 150%: 35.9%
  alert at 200%: 27.5%
Planted 10%, benchsane paired, 10 runs: 358/1000 = 35.8% detected
Planted 10%, benchsane paired, 30 runs: 887/1000 = 88.7% detected

## ubuntu-24.04-arm: 10 jobs, 1000 A/A trials
Loop iterations that fit in ~100 ms, by job: 757,971 to 1,174,468 (1.55x)
Median time per iteration, by job: spread 1.44x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 17.8%
  alert at 110%: 17.8%
  alert at 120%: 17.8%
  alert at 150%: 0.0%
  alert at 200%: 0.0%
No change, benchsane paired sign test, 10 runs: 34/1000 = 3.4% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 48/1000 = 4.8% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 48.9%
  alert at 110%: 16.0%
  alert at 120%: 15.9%
  alert at 150%: 9.3%
  alert at 200%: 0.0%
Planted 5%, benchsane paired, 10 runs: 356/1000 = 35.6% detected
Planted 5%, benchsane paired, 30 runs: 923/1000 = 92.3% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 83.9%
  alert at 110%: 50.0%
  alert at 120%: 16.0%
  alert at 150%: 16.0%
  alert at 200%: 0.0%
Planted 10%, benchsane paired, 10 runs: 833/1000 = 83.3% detected
Planted 10%, benchsane paired, 30 runs: 1000/1000 = 100.0% detected

## ubuntu-latest: 10 jobs, 1000 A/A trials
Loop iterations that fit in ~100 ms, by job: 749,346 to 1,703,978 (2.27x)
Median time per iteration, by job: spread 2.44x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 41.0%
  alert at 110%: 38.1%
  alert at 120%: 35.6%
  alert at 150%: 22.8%
  alert at 200%: 4.1%
No change, benchsane paired sign test, 10 runs: 19/1000 = 1.9% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 39/1000 = 3.9% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 50.1%
  alert at 110%: 37.9%
  alert at 120%: 33.7%
  alert at 150%: 24.0%
  alert at 200%: 5.3%
Planted 5%, benchsane paired, 10 runs: 270/1000 = 27.0% detected
Planted 5%, benchsane paired, 30 runs: 785/1000 = 78.5% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 62.1%
  alert at 110%: 50.0%
  alert at 120%: 34.6%
  alert at 150%: 25.1%
  alert at 200%: 9.9%
Planted 10%, benchsane paired, 10 runs: 662/1000 = 66.2% detected
Planted 10%, benchsane paired, 30 runs: 976/1000 = 97.6% detected
```

## Raw output: scripts/parity_rates.py, run 49289597850

```
dataset digest dc2eb47140f29ba39d5d2eadd1e78998af11b00f112298639315bcfad3141014

| Runner | Runs | Margin | No change: within | Planted 5%: within | Planted 10%: within | True change = margin: within (error, design <= 2.5%) |
|---|---:|---:|---:|---:|---:|---:|
| macos-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 10 | 3% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 10 | 5% | 1.1% [0.6, 2.0] | 0.3% [0.1, 0.9] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| macos-latest | 10 | 10% | 21.5% [19.0, 24.2] | 16.0% [13.8, 18.4] | 2.3% [1.5, 3.4] | 1.0% [0.5, 1.8] |
| macos-latest | 20 | 2% | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 20 | 3% | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| macos-latest | 20 | 5% | 13.7% [11.6, 16.0] | 2.4% [1.5, 3.6] | 0.0% [0.0, 0.4] | 1.2% [0.6, 2.1] |
| macos-latest | 20 | 10% | 73.6% [70.8, 76.3] | 47.7% [44.6, 50.8] | 8.9% [7.2, 10.8] | 1.9% [1.1, 3.0] |
| macos-latest | 30 | 2% | 0.3% [0.1, 0.9] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| macos-latest | 30 | 3% | 3.5% [2.4, 4.8] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.6% [0.2, 1.3] |
| macos-latest | 30 | 5% | 30.2% [27.4, 33.2] | 3.9% [2.8, 5.3] | 0.0% [0.0, 0.4] | 1.6% [0.9, 2.6] |
| macos-latest | 30 | 10% | 89.2% [87.1, 91.1] | 66.6% [63.6, 69.5] | 13.3% [11.3, 15.6] | 1.9% [1.1, 3.0] |
| ubuntu-24.04-arm | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-24.04-arm | 10 | 3% | 1.1% [0.6, 2.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.4% [0.1, 1.0] |
| ubuntu-24.04-arm | 10 | 5% | 15.3% [13.1, 17.7] | 1.4% [0.8, 2.3] | 0.0% [0.0, 0.4] | 1.0% [0.5, 1.8] |
| ubuntu-24.04-arm | 10 | 10% | 72.8% [69.9, 75.5] | 41.9% [38.8, 45.0] | 3.6% [2.5, 4.9] | 1.5% [0.8, 2.5] |
| ubuntu-24.04-arm | 20 | 2% | 1.6% [0.9, 2.6] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.3% [0.1, 0.9] |
| ubuntu-24.04-arm | 20 | 3% | 17.7% [15.4, 20.2] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 1.3% [0.7, 2.2] |
| ubuntu-24.04-arm | 20 | 5% | 71.9% [69.0, 74.7] | 5.0% [3.7, 6.5] | 0.0% [0.0, 0.4] | 1.7% [1.0, 2.7] |
| ubuntu-24.04-arm | 20 | 10% | 99.8% [99.3, 100.0] | 86.8% [84.5, 88.8] | 8.3% [6.7, 10.2] | 1.7% [1.0, 2.7] |
| ubuntu-24.04-arm | 30 | 2% | 5.4% [4.1, 7.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-24.04-arm | 30 | 3% | 42.7% [39.6, 45.8] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 1.9% [1.1, 3.0] |
| ubuntu-24.04-arm | 30 | 5% | 92.3% [90.5, 93.9] | 5.0% [3.7, 6.5] | 0.0% [0.0, 0.4] | 2.0% [1.2, 3.1] |
| ubuntu-24.04-arm | 30 | 10% | 100.0% [99.6, 100.0] | 97.0% [95.7, 98.0] | 10.6% [8.8, 12.7] | 2.0% [1.2, 3.1] |
| ubuntu-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-latest | 10 | 3% | 0.4% [0.1, 1.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.2% [0.0, 0.7] |
| ubuntu-latest | 10 | 5% | 6.5% [5.1, 8.2] | 0.7% [0.3, 1.4] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-latest | 10 | 10% | 52.9% [49.8, 56.0] | 27.4% [24.7, 30.3] | 2.3% [1.5, 3.4] | 0.8% [0.3, 1.6] |
| ubuntu-latest | 20 | 2% | 1.1% [0.6, 2.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.3% [0.1, 0.9] |
| ubuntu-latest | 20 | 3% | 6.8% [5.3, 8.5] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.1% [0.6, 2.0] |
| ubuntu-latest | 20 | 5% | 46.1% [43.0, 49.2] | 3.2% [2.2, 4.5] | 0.0% [0.0, 0.4] | 1.6% [0.9, 2.6] |
| ubuntu-latest | 20 | 10% | 90.0% [88.0, 91.8] | 69.8% [66.8, 72.6] | 6.5% [5.1, 8.2] | 1.8% [1.1, 2.8] |
| ubuntu-latest | 30 | 2% | 2.3% [1.5, 3.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-latest | 30 | 3% | 17.9% [15.6, 20.4] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.4% [0.8, 2.3] |
| ubuntu-latest | 30 | 5% | 71.1% [68.2, 73.9] | 3.6% [2.5, 4.9] | 0.0% [0.0, 0.4] | 1.7% [1.0, 2.7] |
| ubuntu-latest | 30 | 10% | 94.9% [93.3, 96.2] | 85.8% [83.5, 87.9] | 6.5% [5.1, 8.2] | 2.2% [1.4, 3.3] |

worst boundary error rate: 2.20%
macos-latest: median absolute paired log-ratio, no change: 6.56% (30000 pairs)
ubuntu-24.04-arm: median absolute paired log-ratio, no change: 3.51% (30000 pairs)
ubuntu-latest: median absolute paired log-ratio, no change: 4.37% (30000 pairs)

Suites at bench's default run count: share of planted 10% slowdowns that clear Holm's first step (p * m < alpha), exact sign test
macos-latest: 1 benchmark(s), 10 runs: 35.8% [32.8, 38.9]
macos-latest: 10 benchmark(s), 14 runs: 18.9% [16.5, 21.5]
macos-latest: 40 benchmark(s), 16 runs: 14.0% [11.9, 16.3]
ubuntu-24.04-arm: 1 benchmark(s), 10 runs: 83.3% [80.8, 85.6]
ubuntu-24.04-arm: 10 benchmark(s), 14 runs: 71.7% [68.8, 74.5]
ubuntu-24.04-arm: 40 benchmark(s), 16 runs: 66.1% [63.1, 69.0]
ubuntu-latest: 1 benchmark(s), 10 runs: 66.2% [63.2, 69.1]
ubuntu-latest: 10 benchmark(s), 14 runs: 51.4% [48.3, 54.5]
ubuntu-latest: 40 benchmark(s), 16 runs: 45.9% [42.8, 49.0]
```

## Raw output: scripts/simple_rule.py, run 49289597850

```
Called slower, 10 pairs in one job. Simple rule: median over 105% of base. benchsane: exact sign test.
macos-latest, no change, simple rule: 113/1000 = 11.3%
macos-latest, no change, benchsane: 12/1000 = 1.2%
macos-latest, planted 5%, simple rule: 407/1000 = 40.7%
macos-latest, planted 5%, benchsane: 105/1000 = 10.5%
macos-latest, planted 10%, simple rule: 754/1000 = 75.4%
macos-latest, planted 10%, benchsane: 358/1000 = 35.8%
ubuntu-24.04-arm, no change, simple rule: 17/1000 = 1.7%
ubuntu-24.04-arm, no change, benchsane: 19/1000 = 1.9%
ubuntu-24.04-arm, planted 5%, simple rule: 453/1000 = 45.3%
ubuntu-24.04-arm, planted 5%, benchsane: 356/1000 = 35.6%
ubuntu-24.04-arm, planted 10%, simple rule: 964/1000 = 96.4%
ubuntu-24.04-arm, planted 10%, benchsane: 833/1000 = 83.3%
ubuntu-latest, no change, simple rule: 49/1000 = 4.9%
ubuntu-latest, no change, benchsane: 9/1000 = 0.9%
ubuntu-latest, planted 5%, simple rule: 427/1000 = 42.7%
ubuntu-latest, planted 5%, benchsane: 270/1000 = 27.0%
ubuntu-latest, planted 10%, simple rule: 908/1000 = 90.8%
ubuntu-latest, planted 10%, benchsane: 662/1000 = 66.2%
```

## Raw output: scripts/threshold_vs_paired.py, run 49453479783

```
## macos-latest: 10 jobs, 2000 A/A trials
Loop iterations that fit in ~100 ms, by job: 714,364 to 1,605,233 (2.25x)
Median time per iteration, by job: spread 2.31x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 44.4%
  alert at 110%: 39.4%
  alert at 120%: 30.5%
  alert at 150%: 14.6%
  alert at 200%: 5.3%
No change, benchsane paired sign test, 10 runs: 46/2000 = 2.3% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 81/2000 = 4.0% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 51.6%
  alert at 110%: 45.8%
  alert at 120%: 35.7%
  alert at 150%: 17.0%
  alert at 200%: 6.0%
Planted 5%, benchsane paired, 10 runs: 221/2000 = 11.1% detected
Planted 5%, benchsane paired, 30 runs: 864/2000 = 43.2% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 59.1%
  alert at 110%: 53.2%
  alert at 120%: 42.0%
  alert at 150%: 20.3%
  alert at 200%: 7.4%
Planted 10%, benchsane paired, 10 runs: 679/2000 = 34.0% detected
Planted 10%, benchsane paired, 30 runs: 1751/2000 = 87.5% detected

## ubuntu-24.04-arm: 10 jobs, 2000 A/A trials
Loop iterations that fit in ~100 ms, by job: 788,417 to 1,119,193 (1.42x)
Median time per iteration, by job: spread 1.44x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 10.1%
  alert at 110%: 10.0%
  alert at 120%: 10.0%
  alert at 150%: 0.1%
  alert at 200%: 0.0%
No change, benchsane paired sign test, 10 runs: 48/2000 = 2.4% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 84/2000 = 4.2% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 49.8%
  alert at 110%: 9.1%
  alert at 120%: 9.0%
  alert at 150%: 6.8%
  alert at 200%: 0.0%
Planted 5%, benchsane paired, 10 runs: 726/2000 = 36.3% detected
Planted 5%, benchsane paired, 30 runs: 1859/2000 = 93.0% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 90.9%
  alert at 110%: 49.8%
  alert at 120%: 9.0%
  alert at 150%: 9.0%
  alert at 200%: 0.0%
Planted 10%, benchsane paired, 10 runs: 1664/2000 = 83.2% detected
Planted 10%, benchsane paired, 30 runs: 2000/2000 = 100.0% detected

## ubuntu-latest: 10 jobs, 2000 A/A trials
Loop iterations that fit in ~100 ms, by job: 840,112 to 1,657,607 (1.97x)
Median time per iteration, by job: spread 1.86x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 37.7%
  alert at 110%: 35.8%
  alert at 120%: 32.0%
  alert at 150%: 19.0%
  alert at 200%: 0.0%
No change, benchsane paired sign test, 10 runs: 49/2000 = 2.5% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 84/2000 = 4.2% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 49.5%
  alert at 110%: 34.0%
  alert at 120%: 31.3%
  alert at 150%: 23.3%
  alert at 200%: 0.6%
Planted 5%, benchsane paired, 10 runs: 705/2000 = 35.2% detected
Planted 5%, benchsane paired, 30 runs: 1781/2000 = 89.0% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 65.7%
  alert at 110%: 49.6%
  alert at 120%: 32.1%
  alert at 150%: 24.0%
  alert at 200%: 3.7%
Planted 10%, benchsane paired, 10 runs: 1547/2000 = 77.3% detected
Planted 10%, benchsane paired, 30 runs: 1999/2000 = 100.0% detected
```

## Raw output: scripts/parity_rates.py, run 49453479783

```
dataset digest df97480c91f43eecc3c64fccb5d8be6df238944dddedb5d2a1373a6aa2edf3a6

| Runner | Runs | Margin | No change: within | Planted 5%: within | Planted 10%: within | True change = margin: within (error, design <= 2.5%) |
|---|---:|---:|---:|---:|---:|---:|
| macos-latest | 10 | 2% | 0.0% [0.0, 0.2] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] |
| macos-latest | 10 | 3% | 0.1% [0.0, 0.3] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] |
| macos-latest | 10 | 5% | 1.0% [0.6, 1.5] | 0.4% [0.2, 0.8] | 0.1% [0.0, 0.3] | 0.2% [0.1, 0.6] |
| macos-latest | 10 | 10% | 20.1% [18.3, 21.9] | 12.1% [10.7, 13.6] | 2.6% [2.0, 3.5] | 0.9% [0.5, 1.4] |
| macos-latest | 20 | 2% | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] |
| macos-latest | 20 | 3% | 1.1% [0.7, 1.6] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.2% [0.1, 0.5] |
| macos-latest | 20 | 5% | 13.1% [11.6, 14.6] | 2.6% [1.9, 3.4] | 0.1% [0.0, 0.3] | 1.2% [0.8, 1.8] |
| macos-latest | 20 | 10% | 74.1% [72.1, 76.0] | 48.9% [46.6, 51.1] | 8.1% [6.9, 9.4] | 2.1% [1.5, 2.8] |
| macos-latest | 30 | 2% | 0.1% [0.0, 0.4] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] |
| macos-latest | 30 | 3% | 3.1% [2.4, 4.0] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 0.4% [0.2, 0.8] |
| macos-latest | 30 | 5% | 28.1% [26.1, 30.1] | 5.0% [4.1, 6.0] | 0.0% [0.0, 0.2] | 1.8% [1.3, 2.5] |
| macos-latest | 30 | 10% | 90.4% [89.0, 91.7] | 67.0% [64.9, 69.1] | 10.9% [9.6, 12.3] | 2.3% [1.7, 3.1] |
| ubuntu-24.04-arm | 10 | 2% | 0.1% [0.0, 0.4] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] |
| ubuntu-24.04-arm | 10 | 3% | 1.4% [0.9, 2.0] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.2% [0.1, 0.6] |
| ubuntu-24.04-arm | 10 | 5% | 15.3% [13.7, 17.0] | 1.4% [0.9, 2.0] | 0.0% [0.0, 0.2] | 0.7% [0.4, 1.2] |
| ubuntu-24.04-arm | 10 | 10% | 76.9% [75.0, 78.7] | 45.3% [43.1, 47.5] | 2.9% [2.2, 3.7] | 1.2% [0.8, 1.8] |
| ubuntu-24.04-arm | 20 | 2% | 2.6% [1.9, 3.4] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.5% [0.2, 0.9] |
| ubuntu-24.04-arm | 20 | 3% | 21.3% [19.5, 23.2] | 0.1% [0.0, 0.4] | 0.0% [0.0, 0.2] | 1.9% [1.3, 2.6] |
| ubuntu-24.04-arm | 20 | 5% | 73.4% [71.4, 75.3] | 5.3% [4.4, 6.4] | 0.0% [0.0, 0.2] | 2.2% [1.6, 2.9] |
| ubuntu-24.04-arm | 20 | 10% | 99.7% [99.3, 99.9] | 87.8% [86.2, 89.2] | 7.8% [6.7, 9.1] | 2.2% [1.6, 2.9] |
| ubuntu-24.04-arm | 30 | 2% | 7.3% [6.2, 8.5] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.9% [0.6, 1.5] |
| ubuntu-24.04-arm | 30 | 3% | 45.0% [42.8, 47.2] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 2.1% [1.6, 2.9] |
| ubuntu-24.04-arm | 30 | 5% | 92.8% [91.6, 93.9] | 6.5% [5.4, 7.6] | 0.0% [0.0, 0.2] | 2.2% [1.6, 3.0] |
| ubuntu-24.04-arm | 30 | 10% | 100.0% [99.8, 100.0] | 97.5% [96.7, 98.1] | 10.9% [9.6, 12.3] | 2.2% [1.6, 3.0] |
| ubuntu-latest | 10 | 2% | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.1% [0.0, 0.4] |
| ubuntu-latest | 10 | 3% | 1.4% [0.9, 2.0] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 0.4% [0.2, 0.8] |
| ubuntu-latest | 10 | 5% | 14.2% [12.7, 15.9] | 1.5% [1.0, 2.1] | 0.0% [0.0, 0.2] | 0.9% [0.5, 1.4] |
| ubuntu-latest | 10 | 10% | 69.8% [67.8, 71.9] | 39.9% [37.7, 42.1] | 2.0% [1.4, 2.7] | 1.1% [0.7, 1.7] |
| ubuntu-latest | 20 | 2% | 1.6% [1.1, 2.3] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.2% [0.1, 0.6] |
| ubuntu-latest | 20 | 3% | 15.3% [13.8, 17.0] | 0.1% [0.0, 0.3] | 0.0% [0.0, 0.2] | 0.9% [0.5, 1.4] |
| ubuntu-latest | 20 | 5% | 65.0% [62.9, 67.1] | 4.5% [3.6, 5.4] | 0.0% [0.0, 0.2] | 1.7% [1.1, 2.3] |
| ubuntu-latest | 20 | 10% | 99.2% [98.6, 99.5] | 83.5% [81.7, 85.1] | 6.0% [5.0, 7.1] | 1.7% [1.1, 2.3] |
| ubuntu-latest | 30 | 2% | 5.4% [4.5, 6.5] | 0.0% [0.0, 0.2] | 0.0% [0.0, 0.2] | 0.8% [0.4, 1.2] |
| ubuntu-latest | 30 | 3% | 32.5% [30.4, 34.6] | 0.1% [0.0, 0.4] | 0.0% [0.0, 0.2] | 1.4% [0.9, 2.0] |
| ubuntu-latest | 30 | 5% | 85.6% [84.0, 87.1] | 6.2% [5.2, 7.4] | 0.0% [0.0, 0.2] | 1.7% [1.1, 2.3] |
| ubuntu-latest | 30 | 10% | 100.0% [99.8, 100.0] | 93.7% [92.5, 94.7] | 9.0% [7.8, 10.4] | 1.7% [1.1, 2.3] |

worst boundary error rate: 2.30%
macos-latest: median absolute paired log-ratio, no change: 6.58% (60000 pairs)
ubuntu-24.04-arm: median absolute paired log-ratio, no change: 3.37% (60000 pairs)
ubuntu-latest: median absolute paired log-ratio, no change: 3.75% (60000 pairs)

Suites at bench's default run count: share of planted 10% slowdowns that clear Holm's first step (p * m < alpha), exact sign test
macos-latest: 1 benchmark(s), 10 runs: 34.0% [31.9, 36.1]
macos-latest: 10 benchmark(s), 14 runs: 18.6% [16.9, 20.4]
macos-latest: 40 benchmark(s), 16 runs: 13.3% [11.8, 14.9]
ubuntu-24.04-arm: 1 benchmark(s), 10 runs: 83.2% [81.5, 84.8]
ubuntu-24.04-arm: 10 benchmark(s), 14 runs: 73.2% [71.3, 75.2]
ubuntu-24.04-arm: 40 benchmark(s), 16 runs: 67.5% [65.4, 69.6]
ubuntu-latest: 1 benchmark(s), 10 runs: 77.3% [75.5, 79.2]
ubuntu-latest: 10 benchmark(s), 14 runs: 64.3% [62.2, 66.5]
ubuntu-latest: 40 benchmark(s), 16 runs: 57.7% [55.5, 59.9]
```

## Raw output: scripts/simple_rule.py, run 49453479783

```
Called slower, 10 pairs in one job. Simple rule: median over 105% of base. benchsane: exact sign test.
macos-latest, no change, simple rule: 199/2000 = 10.0%
macos-latest, no change, benchsane: 23/2000 = 1.1%
macos-latest, planted 5%, simple rule: 798/2000 = 39.9%
macos-latest, planted 5%, benchsane: 221/2000 = 11.1%
macos-latest, planted 10%, simple rule: 1536/2000 = 76.8%
macos-latest, planted 10%, benchsane: 679/2000 = 34.0%
ubuntu-24.04-arm, no change, simple rule: 24/2000 = 1.2%
ubuntu-24.04-arm, no change, benchsane: 24/2000 = 1.2%
ubuntu-24.04-arm, planted 5%, simple rule: 850/2000 = 42.5%
ubuntu-24.04-arm, planted 5%, benchsane: 726/2000 = 36.3%
ubuntu-24.04-arm, planted 10%, simple rule: 1914/2000 = 95.7%
ubuntu-24.04-arm, planted 10%, benchsane: 1664/2000 = 83.2%
ubuntu-latest, no change, simple rule: 33/2000 = 1.7%
ubuntu-latest, no change, benchsane: 26/2000 = 1.3%
ubuntu-latest, planted 5%, simple rule: 824/2000 = 41.2%
ubuntu-latest, planted 5%, benchsane: 705/2000 = 35.2%
ubuntu-latest, planted 10%, simple rule: 1913/2000 = 95.7%
ubuntu-latest, planted 10%, benchsane: 1547/2000 = 77.3%
```
