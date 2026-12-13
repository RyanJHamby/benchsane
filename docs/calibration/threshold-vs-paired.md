# Thresholds against a stored value vs paired runs: GitHub-hosted runners

**Exploratory run.** These are the numbers the method and defaults were chosen on. The launch copy now quotes the pre-registered held-out run ([holdout-49049675601.md](holdout-49049675601.md)), and [both runs are side by side here](README.md#results-two-runs-side-by-side). This page re-analyses raw data that already exists: the
calibration workflow run [48699042389](https://github.com/RyanJHamby/benchsane/actions/runs/48699042389)
(Dec 2026). That run had 29 jobs on three runner labels, each job doing 100 A/A trials plus planted slowdowns of a
CPU-bound ~100 ms loop, at 30 interleaved base/head runs per trial.

Reproduce: `bash scripts/reproduce.sh` downloads both runs from the pinned [calibration-data release](https://github.com/RyanJHamby/benchsane/releases/tag/calibration-data), checks their digests against
[numbers.json](../numbers.json), reruns this analysis and the METHODOLOGY table, and confirms every published number. Or download the
artifacts yourself and run `python scripts/threshold_vs_paired.py DIR`. The full output is at the bottom of this page.

## What was compared

- **Threshold against a stored value**, modelled on how github-action-benchmark is usually set up. The PR job's number for a
  benchmark is compared with a number stored from an earlier job on the same runner label, and an alert fires when
  their ratio passes a threshold. Here, each "number" is the median of a trial's 30 runs, and the stored value comes from a
  different job, so a different VM. Each job sizes its loop to ~100 ms, so times are converted to seconds per iteration.
- **Paired** is what `benchsane bench` does for one benchmark. Base and head run interleaved in the same job, and the exact sign test
  is applied at alpha 5%, using the first 10 or all 30 pairs of each trial.

## Results (Linux runners)

| | ubuntu-latest | ubuntu-24.04-arm |
|---|---:|---:|
| Speed spread between jobs (iterations that fit in ~100 ms) | 2.34x | 1.57x |
| **No change.** Alert at 110% against another job's value | 32.6% | 23.3% |
| No change. Alert at 200% (github-action-benchmark's default) | 2.2% | 0.0% |
| No change. benchsane paired, 10 runs | 1.5% | 2.0% |
| **Real 10% slowdown.** Caught by the 200% threshold | 4.1% | 0.0% |
| Real 10% slowdown. Caught by the 110% threshold | 50.0% | 49.8% |
| Real 10% slowdown. Caught by benchsane paired, 10 runs | 75.5% | 81.0% |
| Real 10% slowdown. Caught by benchsane paired, 30 runs | 100% | 100% |

On these runners a threshold has no good setting. Set loose (200%), it almost never fires, including on
a real 10% regression. Set tight (110%), it fires on about a quarter to a third of PRs that changed nothing, and still
catches only about half of real 10% regressions. The cause is visible in the first row: jobs with the same runner label
ran this loop at speeds up to 2.3x apart. Pairing in one job removes that, and the remaining false-alarm rate is the
test's own (under 5%; 1.5–2.0% at 10 runs, because the sign test's steps are discrete).

## Caveats

- One workload: a single-threaded CPU loop in a fresh process. Memory-, I/O- or thread-bound benchmarks
  vary differently between VMs. A framework's in-process repetitions reduce run-to-run noise, but they don't
  reduce the machine-to-machine difference that drives the threshold rows.
- The threshold model compares single stored values. Some setups average several stored runs, which
  narrows the noise but not a persistent difference between machine types. The arm rows show this: about 22% of
  pairs differ by 20–50%, which looks like two CPU types behind one label.
- macOS is left out of the threshold rows. Its measured process startup was as large as the sized loop, so
  times can't be put on one scale across jobs. Its paired results are in the output below. They are weaker
  (39.9% detection of 5% at 30 runs), which is why `check` withholds accusing verdicts on macOS without a local calibration.
- "10% slowdown" is the planted, nominal effect. Process startup dilutes it a little (the calibration report gives effective effects), and that applies equally to both methods.
- One run of the calibration workflow, in one week of December 2026. Runner fleets change. Re-run it.

## Full output

```
Source: /tmp/cal/raw

## macos-latest: 9 jobs, 900 A/A trials
Loop iterations that fit in ~100 ms, by job: 158,419 to 1,785,499 (11.27x)
Measured process startup is as large as the sized loop on this runner, so times can't be put on one scale across jobs; threshold rows skipped.

No change, benchsane paired sign test, 10 runs: 15/900 = 1.7% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 44/900 = 4.9% (two-sided, alpha 5%)

Planted 5%, benchsane paired, 10 runs: 102/900 = 11.3% detected
Planted 5%, benchsane paired, 30 runs: 359/900 = 39.9% detected

Planted 10%, benchsane paired, 10 runs: 298/900 = 33.1% detected
Planted 10%, benchsane paired, 30 runs: 754/900 = 83.8% detected

## ubuntu-24.04-arm: 10 jobs, 1000 A/A trials
Loop iterations that fit in ~100 ms, by job: 766,392 to 1,199,584 (1.57x)
Median time per iteration, by job: spread 1.48x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 23.4%
  alert at 110%: 23.3%
  alert at 120%: 23.3%
  alert at 150%: 1.0%
  alert at 200%: 0.0%
No change, benchsane paired sign test, 10 runs: 20/1000 = 2.0% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 38/1000 = 3.8% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 50.3%
  alert at 110%: 21.1%
  alert at 120%: 20.9%
  alert at 150%: 18.0%
  alert at 200%: 0.0%
Planted 5%, benchsane paired, 10 runs: 362/1000 = 36.2% detected
Planted 5%, benchsane paired, 30 runs: 901/1000 = 90.1% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 78.8%
  alert at 110%: 49.8%
  alert at 120%: 21.1%
  alert at 150%: 21.1%
  alert at 200%: 0.0%
Planted 10%, benchsane paired, 10 runs: 810/1000 = 81.0% detected
Planted 10%, benchsane paired, 30 runs: 1000/1000 = 100.0% detected

## ubuntu-latest: 10 jobs, 1000 A/A trials
Loop iterations that fit in ~100 ms, by job: 681,389 to 1,596,874 (2.34x)
Median time per iteration, by job: spread 2.33x between the fastest and slowest job

No change, threshold on a value stored from another job (false alerts):
  alert at 105%: 38.8%
  alert at 110%: 32.6%
  alert at 120%: 31.1%
  alert at 150%: 16.7%
  alert at 200%: 2.2%
No change, benchsane paired sign test, 10 runs: 15/1000 = 1.5% (two-sided, alpha 5%)
No change, benchsane paired sign test, 30 runs: 47/1000 = 4.7% (two-sided, alpha 5%)

Planted 5% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 50.1%
  alert at 110%: 35.5%
  alert at 120%: 29.0%
  alert at 150%: 15.5%
  alert at 200%: 2.3%
Planted 5%, benchsane paired, 10 runs: 282/1000 = 28.2% detected
Planted 5%, benchsane paired, 30 runs: 856/1000 = 85.6% detected

Planted 10% slowdown, threshold vs another job's stored value (detected):
  alert at 105%: 64.1%
  alert at 110%: 50.0%
  alert at 120%: 29.6%
  alert at 150%: 17.4%
  alert at 200%: 4.1%
Planted 10%, benchsane paired, 10 runs: 755/1000 = 75.5% detected
Planted 10%, benchsane paired, 30 runs: 1000/1000 = 100.0% detected

```
