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
| slower / faster | Holm-adjusted p < `alpha`, and the median change is at least `min_effect` (default 1%) |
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
| ubuntu-latest | 1/1000 (0.1%) | 85.6% (effective 4.5%) | 4.3% |
| ubuntu-24.04-arm | 5/1000 (0.5%) | 90.1% (effective 4.6%) | 4.1% |
| macos-latest | 6/900 (0.7%) | 39.9% (effective 3.9%) | 7.4% |

The planted 5% slows the loop; process start-up isn't slowed, so the change in wall time is a little smaller (about 4.5%). The gates were a false-alarm rate at 99% of ≤ 1% and at least 80% power at a 5% planted effect. Both Linux
runner types pass. macOS fails the power gate, so `check` withholds accusing verdicts there unless the
host supplies its own passing calibration. The workload was a CPU-bound loop in a fresh process. Other
workload shapes can behave differently, so calibrate your own runner with your own suite.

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
