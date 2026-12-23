# What a bench job costs, and how to get more out of the same CI minutes

`bench` runs your whole suite on base and PR, alternating, 10 to 16 times each plus a warm-up round: 22 to 34 suite
runs per job at the defaults. What a job can detect depends mostly on how many runs it gets. On `ubuntu-latest`, over
[four calibration runs](calibration/four-runs.md), 10 runs caught 27.0% to 37.8% of 5% slowdowns and 30 runs caught
78.5% to 91.4%, with false alarms under 5% at both.

Most suites spend far longer per run than this needs. Each run gives benchsane one number per benchmark, and the
statistics come from the pairing across runs, not from inside one run. So the usual advice flips: make each suite run
short, and spend the time on more runs.

## 1. Shorten each suite run

Defaults are tuned for a single run that has to be precise on its own. Under `bench`, cut them. The flags below were
checked against the tool versions named, and leave the output format benchsane parses unchanged.

| `--tool` | Default per benchmark | Short setting for `bench` | Checked with |
|---|---|---|---|
| `go` | `-benchtime=1s` | `go test -bench . -run '^$' -benchtime=50ms` | go1.24.7 (`go help testflag`, and run) |
| `cargo` (criterion) | 3 s warm-up + 5 s measuring | `cargo bench --bench NAME -- --warm-up-time 0.1 --measurement-time 0.5 --output-format bencher` | criterion 0.5, run |
| `pytest` (pytest-benchmark) | up to `--benchmark-max-time=1.0` s | `--benchmark-max-time=0.1 --benchmark-json=out.json` | pytest-benchmark 5.3.1 `--help` |
| `googlecpp` | `--benchmark_min_time=0.5s` | `--benchmark_min_time=0.05s --benchmark_format=json` | google-benchmark 1.9.5 Python bindings, run (0.85 s default vs 0.11 s for one benchmark) |
| `catch2` | `--benchmark-samples 100` | `--benchmark-samples 20` | Catch2 docs (command-line.md), not run |
| `benchmarkjs` | `maxTime` 5 s per benchmark | set `maxTime` lower in the suite's options | not checked here |

Two traps:

- **criterion:** pass `--bench NAME`. A plain `cargo bench -- --warm-up-time …` also hands the flags to the library's
  unit-test harness, which stops with `Unrecognized option: 'warm-up-time'`.
- **Too short is noisier.** A run that lasts a few milliseconds measures timer and start-up jitter. In the check below,
  10 ms per benchmark was 4 to 6 times noisier than 50 ms; 50 ms was as quiet as 1 s.

Build once, in `--setup`, so runs don't pay for compiling: for Go, `--setup "go test -c -o bench.test"` and
`--run "./bench.test -test.bench . -test.run '^$' -test.benchtime 50ms > out.txt"`.

## 2. Give it a time budget instead of a run count

```bash
benchsane bench --tool go --run "go test -bench . -run '^$' -benchtime=50ms > out.txt" --output out.txt \
  --base origin/main --budget-minutes 5
```

`--budget-minutes` keeps adding pairs of runs (one base-first, one PR-first) while the next pair is expected to finish
inside the budget, judged from the slowest pair so far, up to `--runs` or 200. The budget counts the whole job:
checkouts, `--setup`, warm-up and measuring. If the budget fits fewer runs than the default for your suite size, the
summary says so. `bench.json` records `design.budget_minutes` and `design.measure_seconds`. In the Action: `budget-minutes: "5"`.

`--max-minutes` is different: it is a ceiling on a fixed run count, for jobs that must not run long.

## What it bought on one suite

A hands-on check, not a calibration: three Go benchmarks (sort, strings.Join, sha256), the PR sorting twice, on a
4-vCPU cloud container (Intel Xeon @ 2.30GHz, a noisy shared host). Same seed, about the same wall time.

| Setup | Runs | Wall time | Sort | Join | Sha |
|---|---:|---:|---:|---:|---:|
| Defaults (`-benchtime=1s`, 12 runs) | 12 | 105 s | +0.3% to +6.0% | −2.4% to +3.5% | −1.5% to +0.9% |
| `-benchtime=50ms --budget-minutes 1.5` | 104 | 90 s | +4.3% to +6.8% | −0.2% to +3.6% | −0.9% to +0.3% |

The 95% intervals were 1.6 to 2.2 times narrower in less time. Both runs flagged the sort change; only the short-run
setup pinned it down to +4.3% to +6.8%. In an A/A on the same host (20 pairs per setting), the median absolute paired
change was 3.1/4.2/1.1% at 1 s, 2.7/4.5/1.0% at 50 ms and 18.9/15.7/2.7% at 10 ms per benchmark (sort/join/sha). This
is one host and one suite: run `benchsane bench --aa` with both settings on your runner before relying on it.

## 3. For suites, expect less per benchmark than the single-benchmark numbers

The calibration numbers above are for one benchmark. With many benchmarks, Holm's correction asks more of each one,
so the same runs catch less per benchmark. Re-scoring the same trials at Holm's strictest step (the bar the
most significant benchmark has to clear, `scripts/parity_rates.py` prints it), `ubuntu-latest` caught 10% slowdowns 66.2% to 81.3% of the time alone (10 runs), 51.4% to 67.9% in a
10-benchmark suite (14 runs, the default for 10) and 45.9% to 62.7% in a 40-benchmark suite (16 runs, the default for 40). More runs per minute,
as above, is how to win that back. `benchsane bench --aa` reports what your suite can detect on your runner.

## 4. Quieter machines

Self-hosted or bare-metal runners, `--cpus` pinning, and a fixed CPU frequency cut per-run noise, which is worth more
than any number of extra runs on a noisy VM. See [MACHINE-STATE.md](MACHINE-STATE.md) and `benchsane doctor`.
