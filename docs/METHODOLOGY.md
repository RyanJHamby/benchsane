# Methodology

This page describes exactly how benchsane turns timings into a verdict, what that relies on, and where
it can be wrong. Everything here can be checked against the code (`stats.py`, `bench.py`, `check.py`)
and the tests (`tests/test_properties.py` states the statistical properties as executable checks).

## 1. Design: paired, randomized, interleaved

Comparing a PR's run today with a stored number from last week mixes two things: the code change, and
whatever changed about the machine. benchsane removes the second by measuring both sides together.

- **Same machine, same job.** Base and head are checked out as separate git worktrees and run on the
  same host, so hardware, kernel, toolchain and background load are shared.
- **Blocks.** One block runs each side once. A run is `n` blocks, after warm-up rounds that are thrown away.
- **Randomized order within each block.** The order of base and head in each block is drawn from a
  seeded RNG, and the seed is recorded. A drift over time (thermal state, caches, a neighbour's job)
  hits both sides equally on average, instead of always favouring whichever side runs second.
- **Counterbalanced pairs (`bench`).** Blocks come in pairs: the first block's order is random and the
  second runs the other way round. Carryover from the previous run (warm caches, JIT state, GC heap, heat)
  then adds `+c` to half the log-ratios and `-c` to the other half by design, instead of only on average
  over random orders. It cancels exactly when the carryover is constant, and on average when it varies.
  The median stays near the true effect, and the order effect itself is estimated: half the difference
  between the median log-ratio of head-second and base-second blocks, with an exact permutation test over
  the order labels (Bonferroni across the suite at 1%). A flagged order effect is reported, with the advice
  to warm up more.
- **Machine state before and after (`bench`).** Frequency, temperatures, governor, turbo, throttle count,
  steal time, cgroup throttling, page faults, swap, clock source and GPU state are snapshotted around the
  run, and any change is reported with the verdict. See [MACHINE-STATE.md](MACHINE-STATE.md).
- **Fresh processes.** `ab` and `check` run each measurement as a new process. `bench` runs your suite
  command, which usually does its own in-process repetitions. benchsane then treats each suite run as
  one observation per benchmark.

Each block gives one **paired log-ratio** per benchmark: `d_i = log(head_i / base_i)`. For metrics where
bigger is better (ops/sec), the sign is flipped so that `d_i > 0` always means "the PR is worse". Log-ratios
make the result unit-free and symmetric: a 2x slowdown and a 2x speedup are equal and opposite.

## 2. Interval: exact sign-test interval for the median

The reported change is `exp(median(d))`, and the interval is the **exact distribution-free confidence
interval for the median** found by inverting the sign test.

Sort the `n` log-ratios. The interval runs from the `k`-th smallest to the `k`-th largest, where `k` is the
largest index with `P(Bin(n, 1/2) < k) <= (1 - level) / 2`. Its coverage is exactly
`1 - 2 P(Bin(n, 1/2) < k)`. That is reported as `achieved_level`, and it is always at least the requested level.

Why this, and not a t-interval or a bootstrap:

- **No shape assumption.** Benchmark timings are skewed, heavy-tailed and often bimodal. The sign interval
  needs only that the pairs are independent and that the median is meaningful. It doesn't assume normality
  or symmetry, and it doesn't assume the shape is the same for base and head.
- **Robust to outliers.** One pause from the garbage collector or a neighbouring process moves the median
  by at most one rank.
- **It never runs narrow.** The percentile bootstrap, which benchsane used before, measured false-alarm rates of 1.1%–1.7%
  at a nominal 1% on GitHub runners. The exact interval measured 0.1%–0.7% on the same data (section 6).
- **Cost:** it is wider than parametric intervals at small `n`, and it moves in discrete steps. That is
  why benchsane asks for more blocks than a t-test would.

Below the minimum `n` for the requested level (6 blocks at 95%), no such interval exists. benchsane then
reports the min–max range with its true coverage `1 - 2/2^n` and a warning, rather than an infinite interval.

## 3. Test and correction across a suite (`bench`)

For each benchmark, benchsane runs the two-sided exact sign test of "median log-ratio = 0". Zero differences are
dropped, which is the conventional treatment of ties. A suite of `m` benchmarks gives `m` p-values, which are adjusted
with **Holm's step-down method**. Holm controls the family-wise error rate: the chance of flagging *any*
benchmark when none changed is at most `alpha` (default 5%). It holds under any dependence between
benchmarks, and it is uniformly more powerful than Bonferroni.

The smallest p-value the sign test can produce is `2 / 2^n`, when every block agrees. A change can
therefore only be flagged when `2 / 2^n * m < alpha`. That gives a **minimum block count** that grows with
suite size: 7 blocks for 2 benchmarks, 11 for 40, 14 for 300. benchsane defaults to `max(10, minimum + 4)`, rounded up to an even number so every base-first round has a PR-first partner.
A run below the minimum is labelled as unable to flag anything, rather than reported as "no change".

## 4. Verdicts

`bench`, per benchmark:

| Verdict | Condition |
|---|---|
| slower / faster | Holm-adjusted p < `alpha`, and the median change is at least `min_effect` (default 3% in `bench`, 1% in `compare` and `ab`) |
| below-threshold | Holm-adjusted p < `alpha`, but the change is smaller than `min_effect` |
| no-detectable-difference | Holm-adjusted p ≥ `alpha` |

`check`, for a stated claim, uses a 95% interval to support a claim and a 99% interval to accuse one.
The full table is in [CHECK.md](CHECK.md). Verdicts against a claim are only issued on hosts that have passed
calibration (section 6).

The arithmetic is cross-checked against reference implementations in `tests/test_crosscheck_reference.py`: p-values against SciPy's exact `binomtest`, interval bounds and achieved levels against SciPy's binomial distribution, Holm against the sequential procedure as published, and interval coverage by simulation on a skewed distribution.

## 5. Reproducibility

- Every output records the seed, the block order, the design and **every raw value**.
- `bench.rescore(record)` recomputes all verdicts from a saved record. The result is a pure function of
  the record, and the test suite checks that it reproduces published output byte for byte.
- `benchsane evidence verify --samples` does the same for `ab`/`check` evidence blocks.
- `benchsane calibrate --rescore` re-analyses saved calibration runs under a different method or level.
- No network access, no telemetry, and no runtime dependencies outside the Python standard library. The test
  suite runs every command with sockets disabled (`tests/test_offline.py`).

## 6. Calibration: measured, not assumed

The nominal error rates above hold only if the assumptions in section 7 hold. `benchsane calibrate` measures them
on a real host, using A/A trials (both sides identical: any "slower" call is a false alarm) and planted slowdowns
(a known effect: the share detected is the power). Raw samples are kept, so any method can be re-scored on the same data.

GitHub-hosted runners, calibration run 48699042389 (Dec 2026), 30 blocks per trial, re-scored with
the exact sign interval by `scripts/methodology_table.py` (its output, verbatim). Every number is registered in
[numbers.json](numbers.json), and `scripts/reproduce.sh` regenerates them from the raw data. Details and caveats are in `journal/decisions.md`.

| Runner | A/A false alarms at 99% | Planted 5% slowdown detected at 95% | Smallest change detected 80% of the time (95%) |
|---|---|---|---|
| macos-latest | 6/900 (0.7%) | 39.9% (effective 3.9%) | 7.4% |
| ubuntu-24.04-arm | 5/1000 (0.5%) | 90.1% (effective 4.6%) | 4.1% |
| ubuntu-latest | 1/1000 (0.1%) | 85.6% (effective 4.5%) | 4.3% |

The planted 5% slows the loop; process start-up isn't slowed, so the change in wall time is a little smaller (about 4.5%). The gates were a false-alarm rate at 99% of ≤ 1% and at least 80% power at a 5% planted effect. Both Linux
runner types pass. macOS fails the power gate, so `check` withholds accusing verdicts there unless the
host supplies its own passing calibration. The workload was a CPU-bound loop in a fresh process. Other
workload shapes can behave differently, so calibrate your own runner with your own suite.

### Same data, other tests

How much does the exact sign test cost, and what does it buy? `scripts/method_comparison.py` scores the same trials
from run 48699042389 with four common alternatives: Wilcoxon signed-rank and a t-test on the paired log-ratios,
Mann-Whitney U on the unpaired samples (as asv and benchstat compare), and the percentile bootstrap benchsane used
before. Everything is two-sided at alpha 0.05. Below is its output, verbatim; brackets are 95% Clopper-Pearson intervals.

## macos-latest

| Runs | Method | False alarms, no change | Caught: 5% slowdown | Caught: 10% slowdown |
|---:|---|---:|---:|---:|
| 10 | sign | 1.7% [0.9, 2.7] | 11.3% [9.3, 13.6] | 33.1% [30.0, 36.3] |
| 10 | wilcoxon | 4.1% [2.9, 5.6] | 18.7% [16.2, 21.4] | 52.3% [49.0, 55.6] |
| 10 | t | 3.8% [2.6, 5.2] | 17.8% [15.3, 20.4] | 51.3% [48.0, 54.6] |
| 10 | mannwhitney | 1.7% [0.9, 2.7] | 15.4% [13.1, 18.0] | 45.2% [41.9, 48.5] |
| 10 | bootstrap | 5.8% [4.3, 7.5] | 22.2% [19.5, 25.1] | 55.3% [52.0, 58.6] |
| 30 | sign | 4.9% [3.6, 6.5] | 39.9% [36.7, 43.2] | 83.8% [81.2, 86.1] |
| 30 | wilcoxon | 4.3% [3.1, 5.9] | 47.1% [43.8, 50.4] | 90.9% [88.8, 92.7] |
| 30 | t | 5.2% [3.9, 6.9] | 41.7% [38.4, 45.0] | 88.6% [86.3, 90.6] |
| 30 | mannwhitney | 2.1% [1.3, 3.3] | 36.4% [33.3, 39.7] | 82.7% [80.0, 85.1] |
| 30 | bootstrap | 6.7% [5.1, 8.5] | 47.3% [44.0, 50.7] | 87.1% [84.7, 89.2] |

## ubuntu-24.04-arm

| Runs | Method | False alarms, no change | Caught: 5% slowdown | Caught: 10% slowdown |
|---:|---|---:|---:|---:|
| 10 | sign | 2.0% [1.2, 3.1] | 36.2% [33.2, 39.3] | 81.0% [78.4, 83.4] |
| 10 | wilcoxon | 3.8% [2.7, 5.2] | 54.1% [51.0, 57.2] | 91.6% [89.7, 93.2] |
| 10 | t | 3.9% [2.8, 5.3] | 53.1% [50.0, 56.2] | 93.3% [91.6, 94.8] |
| 10 | mannwhitney | 3.6% [2.5, 4.9] | 63.1% [60.0, 66.1] | 96.1% [94.7, 97.2] |
| 10 | bootstrap | 4.9% [3.6, 6.4] | 57.4% [54.3, 60.5] | 94.1% [92.5, 95.5] |
| 30 | sign | 3.8% [2.7, 5.2] | 90.1% [88.1, 91.9] | 100.0% [99.6, 100.0] |
| 30 | wilcoxon | 4.4% [3.2, 5.9] | 95.8% [94.4, 97.0] | 100.0% [99.6, 100.0] |
| 30 | t | 4.8% [3.6, 6.3] | 93.1% [91.3, 94.6] | 100.0% [99.6, 100.0] |
| 30 | mannwhitney | 4.2% [3.0, 5.6] | 98.4% [97.4, 99.1] | 100.0% [99.6, 100.0] |
| 30 | bootstrap | 5.8% [4.4, 7.4] | 94.2% [92.6, 95.6] | 100.0% [99.6, 100.0] |

## ubuntu-latest

| Runs | Method | False alarms, no change | Caught: 5% slowdown | Caught: 10% slowdown |
|---:|---|---:|---:|---:|
| 10 | sign | 1.5% [0.8, 2.5] | 28.2% [25.4, 31.1] | 75.5% [72.7, 78.1] |
| 10 | wilcoxon | 4.5% [3.3, 6.0] | 45.0% [41.9, 48.1] | 88.6% [86.5, 90.5] |
| 10 | t | 3.6% [2.5, 4.9] | 45.3% [42.2, 48.4] | 89.5% [87.4, 91.3] |
| 10 | mannwhitney | 3.7% [2.6, 5.1] | 52.8% [49.7, 55.9] | 94.4% [92.8, 95.7] |
| 10 | bootstrap | 4.6% [3.4, 6.1] | 49.3% [46.2, 52.4] | 91.4% [89.5, 93.1] |
| 30 | sign | 4.7% [3.5, 6.2] | 85.6% [83.3, 87.7] | 100.0% [99.6, 100.0] |
| 30 | wilcoxon | 4.1% [3.0, 5.5] | 91.6% [89.7, 93.2] | 99.9% [99.4, 100.0] |
| 30 | t | 4.0% [2.9, 5.4] | 87.2% [85.0, 89.2] | 99.7% [99.1, 99.9] |
| 30 | mannwhitney | 3.8% [2.7, 5.2] | 95.0% [93.5, 96.3] | 100.0% [99.6, 100.0] |
| 30 | bootstrap | 6.1% [4.7, 7.8] | 89.0% [86.9, 90.9] | 100.0% [99.6, 100.0] |

Two-sided alpha 0.05; brackets are 95% Clopper-Pearson intervals.

What this shows, plainly:

- **On this workload, every test kept false alarms near 5%.** The bootstrap ran a little over (5.8–6.7% at 30 runs;
  on macOS the whole interval is above 5%). The others stayed within nominal on this run.
- **Held-out check (run 49049675601, pre-registered with these as secondary analyses):** on ubuntu-latest at 10 runs,
  Wilcoxon (5.4%), t (5.5%), Mann-Whitney (5.1%) and the bootstrap (6.5%) all had a false-alarm upper bound above
  5%; the sign test had 2.4% [1.5, 3.6]. They still caught more (54–63% of 5% slowdowns vs 37.8%). Full output:
  [holdout-49049675601.md](calibration/holdout-49049675601.md). This is why the default stays the sign test.
- **The sign test pays for exactness in power.** At 10 runs on ubuntu-latest in this run it caught 28.2% of 5% slowdowns, where
  the others caught 45–53%, and 75.5% of 10% slowdowns against 89–94%. Part of the gap is discreteness: with 10
  pairs, the exact sign test rejects only when 9 or 10 pairs agree, which happens by chance 2.15% of the time, so its
  real false-alarm rate sits well under 5%. At 30 runs the gap narrows to a few points.
- **Even a plain rule catches more on Linux.** Alerting when the median of 10 runs is over 105% of base, in one job, catches
  more 10% slowdowns than the sign test on hosted Linux runners, and breaks down on macOS. [Four runs, both
  rules](calibration/four-runs.md#a-plain-rule-catches-more-on-linux).
- **Why benchsane still uses it.** Its false-alarm bound holds exactly for any distribution of paired differences
  with median zero, with no assumption about shape. Wilcoxon assumes the differences are symmetric, the t-test
  leans on the mean (outliers move it), and Mann-Whitney throws away the pairing, so it doesn't cancel drift that
  both sides share within a block. This workload is a CPU-bound loop with well-behaved noise, which is the case
  where those assumptions hold, so it can't show where they fail. Real suites with outliers, two modes or drift
  can. The real-suite study will score all five methods on that data. If the alternatives hold their false-alarm
  rate there too, a more powerful default is on the table for 0.4, and the change will be listed here.

## 7. Assumptions and known limits

- **Independence of blocks.** The interval assumes the `n` paired differences are independent. Strong
  autocorrelation, such as a slow thermal ramp across the whole run, breaks this. Randomized order protects the
  *point estimate* from drift, but not the *width* of the interval. `ab` reports drift between halves of the run.
- **The median, not the mean.** benchsane answers "is the typical run slower?". A change that only
  affects rare tail events (p99 latency) can leave the median unchanged. Tail metrics need a different
  analysis, which is on the roadmap.
- **Noise you don't randomize away.** Effects that differ between the two worktrees but aren't caused by the code are
  attributed to the code. Examples: different file layout, a cold page cache for one checkout, a build that
  differs because of paths. Use `setup` to build both the same way, and run `--aa` to check.
- **Shared runners.** Cloud VMs with noisy neighbours raise noise and reduce power. They don't break
  the false-alarm guarantee, but the smallest detectable change can be large. A trial pilot on a general
  cloud VM measured a coefficient of variation of about 22%, too noisy to referee small changes. For quant- or
  lab-grade use, run on dedicated or isolated runners with pinned CPUs (`ab --cpus`).
- **Multiple runs of the job.** Holm controls false alarms within one run. Re-running CI until it
  goes green defeats any statistical guarantee.
- **Bimodal results.** When a benchmark's runs fall into two clusters, the sign test stays valid but loses
  power, and the median can sit in either mode. `bench` notes clear cases (a conservative gap test with
  well under 1% false positives on simulated unimodal data); find what selects the mode.
- **Parsers.** `bench` takes each tool's headline number: time per iteration, or ops/sec for benchmark.js.
  A suite whose output format changes between base and head gives only the benchmarks present on both sides.

## References

- Conover, W. J. *Practical Nonparametric Statistics* (3rd ed., 1999): the sign test and distribution-free confidence intervals for quantiles.
- Holm, S. (1979). "A simple sequentially rejective multiple test procedure." *Scandinavian Journal of Statistics* 6(2), 65–70.
- Kalibera, T. and Jones, R. (2013). "Rigorous benchmarking in reasonable time." ISMM.
- Mytkowicz, T. et al. (2009). "Producing wrong data without doing anything obviously wrong!" ASPLOS.
