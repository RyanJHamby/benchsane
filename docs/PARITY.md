# Parity: show that a change didn't make things slower

`bench` normally answers "did anything get slower or faster?". A verdict of `no-detectable-difference` only says the
test found nothing, not that nothing changed: with few runs the interval can still hide a 5% regression. Refactors,
dependency bumps, compiler upgrades, ports and rewrites need the opposite claim: "this is as fast as before, give or
take 3%". `--margin` adds that claim, with a stated error rate.

```bash
benchsane bench --tool go --run "go test -bench . -run '^$' > out.txt" --output out.txt \
  --base origin/main --margin 0.03 --fail-unless-parity
```

In the Action:

```yaml
- uses: RyanJHamby/benchsane@v0
  with:
    tool: go
    output-file-path: out.txt
    run: go test -bench . -run '^$' > out.txt
    margin: "0.03"            # every benchmark within ±3%
    fail-unless-parity: true  # fail the job unless that is shown
```

## What it says

Each benchmark gets a parity verdict next to its usual change verdict:

| Parity verdict | Meaning |
|---|---|
| `within` | The benchmark's 95% interval (the same one in the change column) lies inside ±margin. |
| `beyond` | The whole interval lies past one edge: the change is bigger than the margin. |
| `inconclusive` | The interval straddles an edge. More runs, or a quieter machine, would narrow it. |

The suite is `within` only when every benchmark is; otherwise it is `not-shown`, with counts. `--fail-unless-parity`
exits 5 unless the suite is `within`. `--fail-on-regression` is checked first and keeps exit 3.
A base benchmark that wasn't compared also keeps the suite `not-shown`: one the PR removed or renamed, one missing
from some runs, or one that reported zero. Otherwise deleting the slow benchmark would show parity. `bench.json` lists
every name under `coverage` (`compared`, `only_base`, `only_head`, `intermittent`, `nonpositive`), the summary names the
ones left out, and the suite `parity` carries `unmeasured`. New benchmarks that exist only in the PR don't block it.
`bench.json` carries `parity` on each benchmark and for the suite, and `design.margin` (`benchsane schema bench`).

## The test, and its error rate

"Within" is two one-sided tests (TOST, Schuirmann 1987), each an exact sign test at 2.5%, read off the exact sign
interval at 95%. If the true median change is at the margin or past it, a benchmark is called within at most 2.5% of
the time, with no assumption about the shape of the noise. The suite claim is an intersection-union test (Berger 1982):
it needs every benchmark to pass, so its error rate is also at most 2.5%, however many benchmarks there are. No
multiple-comparison correction is needed, and none is applied.

The textbook TOST at 5% uses the 90% interval. We tried that first. On held-out runner data, 30 runs, it called a
true change of exactly the margin "within" 5.1% to 5.7% of the time. That is consistent with its exact size of 4.9%,
but it isn't clearly under 5%, so benchsane uses the 95% interval instead: one interval, one rule, and a boundary error
rate of 2.3% or less on the same data (below).

With fewer than 6 runs no 95% sign interval exists, and parity is always `inconclusive`.

## How much it takes, on GitHub's runners

From the held-out calibration run [49049675601](https://github.com/RyanJHamby/benchsane/actions/runs/49049675601)
(a 0.1 s Python loop, 1000 trials per cell, dataset digest `77ea7fe7…e015a`), scored by `scripts/parity_rates.py`
with `benchsane.bench.parity` unmodified. Brackets are 95% Clopper-Pearson intervals. "True change = margin" shifts
each no-change trial by exactly the margin, keeping the runner's real noise; any "within" there is an error.

| ubuntu-latest | Runs | No change: within | Planted 5% (about 4.6% in wall time): within | True change = margin: within (error) |
|---|---:|---:|---:|---:|
| ±3% | 10 | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ±3% | 30 | 35.4% [32.4, 38.5] | 0.1% [0.0, 0.6] | 1.5% [0.8, 2.5] |
| ±5% | 10 | 14.8% [12.7, 17.2] | 1.3% [0.7, 2.2] | 0.6% [0.2, 1.3] |
| ±5% | 20 | 65.5% [62.5, 68.4] | 3.5% [2.4, 4.8] | 1.8% [1.1, 2.8] |
| ±5% | 30 | 88.5% [86.4, 90.4] | 6.5% [5.1, 8.2] | 2.2% [1.4, 3.3] |

What this says plainly:

- The error rate holds: at most 2.3% in any cell, on every runner label, at every margin from 2% to 10%
  (`scripts/parity_rates.py` prints all 36 rows and exits 1 if any is over 5%).
- On a shared GitHub runner, a single paired run differs by about 3.7% (median absolute log-ratio), so showing ±5%
  takes 20 to 30 runs, and ±3% is out of reach for most suites. That is a property of the runner, not of the test.
  A quieter machine (pinned, idle, bare metal) shows tighter margins in far fewer runs; `benchsane ab --aa` measures yours.
- "Planted 5%: within ±5%" at 30 runs (6.5%) is not an error: the wall-time change of that workload is about 4.6%,
  inside the margin. The boundary column is the error check.
- More runs per CI minute is the lever. See [COST.md](COST.md) and `--budget-minutes`.

## Reproduce

```bash
# DIR holds the run's artifacts unpacked, DIR/<artifact>/<shard>/calibration.json
# (scripts/pin-datasets.sh shows the download; its archives unpack to the same layout)
python3 scripts/parity_rates.py DIR
```

## Raw output: scripts/parity_rates.py on run 49049675601

`python3 scripts/parity_rates.py DIR` on the pinned held-out data, verbatim. `bash scripts/reproduce.sh` reruns it and checks this block.

```
dataset digest 77ea7fe75aedaac75a8bc4fdba1464e39bf5d3c74250798a7ab8ff377a9e015a

| Runner | Runs | Margin | No change: within | Planted 5%: within | Planted 10%: within | True change = margin: within (error, design <= 2.5%) |
|---|---:|---:|---:|---:|---:|---:|
| macos-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 10 | 3% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.1% [0.0, 0.6] |
| macos-latest | 10 | 5% | 1.7% [1.0, 2.7] | 0.3% [0.1, 0.9] | 0.0% [0.0, 0.4] | 0.2% [0.0, 0.7] |
| macos-latest | 10 | 10% | 22.9% [20.3, 25.6] | 13.2% [11.2, 15.5] | 2.6% [1.7, 3.8] | 1.1% [0.6, 2.0] |
| macos-latest | 20 | 2% | 0.2% [0.0, 0.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 20 | 3% | 1.2% [0.6, 2.1] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.3% [0.1, 0.9] |
| macos-latest | 20 | 5% | 15.9% [13.7, 18.3] | 2.2% [1.4, 3.3] | 0.0% [0.0, 0.4] | 1.3% [0.7, 2.2] |
| macos-latest | 20 | 10% | 75.8% [73.0, 78.4] | 49.9% [46.8, 53.0] | 8.4% [6.8, 10.3] | 1.8% [1.1, 2.8] |
| macos-latest | 30 | 2% | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| macos-latest | 30 | 3% | 4.3% [3.1, 5.7] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| macos-latest | 30 | 5% | 34.0% [31.1, 37.0] | 4.0% [2.9, 5.4] | 0.1% [0.0, 0.6] | 1.6% [0.9, 2.6] |
| macos-latest | 30 | 10% | 90.8% [88.8, 92.5] | 67.1% [64.1, 70.0] | 11.1% [9.2, 13.2] | 2.3% [1.5, 3.4] |
| ubuntu-24.04-arm | 10 | 2% | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-24.04-arm | 10 | 3% | 1.4% [0.8, 2.3] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.3% [0.1, 0.9] |
| ubuntu-24.04-arm | 10 | 5% | 13.2% [11.2, 15.5] | 1.7% [1.0, 2.7] | 0.0% [0.0, 0.4] | 0.7% [0.3, 1.4] |
| ubuntu-24.04-arm | 10 | 10% | 69.7% [66.7, 72.5] | 40.6% [37.5, 43.7] | 2.3% [1.5, 3.4] | 0.9% [0.4, 1.7] |
| ubuntu-24.04-arm | 20 | 2% | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.4% [0.1, 1.0] |
| ubuntu-24.04-arm | 20 | 3% | 16.2% [14.0, 18.6] | 0.2% [0.0, 0.7] | 0.0% [0.0, 0.4] | 1.1% [0.6, 2.0] |
| ubuntu-24.04-arm | 20 | 5% | 64.8% [61.7, 67.8] | 4.8% [3.6, 6.3] | 0.0% [0.0, 0.4] | 1.8% [1.1, 2.8] |
| ubuntu-24.04-arm | 20 | 10% | 99.2% [98.4, 99.7] | 84.3% [81.9, 86.5] | 7.4% [5.9, 9.2] | 1.8% [1.1, 2.8] |
| ubuntu-24.04-arm | 30 | 2% | 3.8% [2.7, 5.2] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.8% [0.3, 1.6] |
| ubuntu-24.04-arm | 30 | 3% | 39.6% [36.6, 42.7] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.9% [1.1, 3.0] |
| ubuntu-24.04-arm | 30 | 5% | 88.9% [86.8, 90.8] | 5.9% [4.5, 7.5] | 0.0% [0.0, 0.4] | 2.3% [1.5, 3.4] |
| ubuntu-24.04-arm | 30 | 10% | 100.0% [99.6, 100.0] | 96.6% [95.3, 97.6] | 11.1% [9.2, 13.2] | 2.3% [1.5, 3.4] |
| ubuntu-latest | 10 | 2% | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-latest | 10 | 3% | 0.9% [0.4, 1.7] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] |
| ubuntu-latest | 10 | 5% | 14.8% [12.7, 17.2] | 1.3% [0.7, 2.2] | 0.0% [0.0, 0.4] | 0.6% [0.2, 1.3] |
| ubuntu-latest | 10 | 10% | 70.7% [67.8, 73.5] | 42.5% [39.4, 45.6] | 4.2% [3.0, 5.6] | 1.0% [0.5, 1.8] |
| ubuntu-latest | 20 | 2% | 1.9% [1.1, 3.0] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.5% [0.2, 1.2] |
| ubuntu-latest | 20 | 3% | 17.5% [15.2, 20.0] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.2% [0.6, 2.1] |
| ubuntu-latest | 20 | 5% | 65.5% [62.5, 68.4] | 3.5% [2.4, 4.8] | 0.0% [0.0, 0.4] | 1.8% [1.1, 2.8] |
| ubuntu-latest | 20 | 10% | 98.9% [98.0, 99.4] | 84.1% [81.7, 86.3] | 9.4% [7.7, 11.4] | 1.8% [1.1, 2.8] |
| ubuntu-latest | 30 | 2% | 6.1% [4.7, 7.8] | 0.0% [0.0, 0.4] | 0.0% [0.0, 0.4] | 0.9% [0.4, 1.7] |
| ubuntu-latest | 30 | 3% | 35.4% [32.4, 38.5] | 0.1% [0.0, 0.6] | 0.0% [0.0, 0.4] | 1.5% [0.8, 2.5] |
| ubuntu-latest | 30 | 5% | 88.5% [86.4, 90.4] | 6.5% [5.1, 8.2] | 0.0% [0.0, 0.4] | 2.2% [1.4, 3.3] |
| ubuntu-latest | 30 | 10% | 99.9% [99.4, 100.0] | 95.2% [93.7, 96.4] | 11.3% [9.4, 13.4] | 2.2% [1.4, 3.3] |

worst boundary error rate: 2.30%
macos-latest: median absolute paired log-ratio, no change: 6.28% (30000 pairs)
ubuntu-24.04-arm: median absolute paired log-ratio, no change: 3.68% (30000 pairs)
ubuntu-latest: median absolute paired log-ratio, no change: 3.70% (30000 pairs)

Suites at bench's default run count: share of planted 10% slowdowns that clear Holm's first step (p * m < alpha), exact sign test
macos-latest: 1 benchmark(s), 10 runs: 38.1% [35.1, 41.2]
macos-latest: 10 benchmark(s), 14 runs: 20.8% [18.3, 23.4]
macos-latest: 40 benchmark(s), 16 runs: 15.1% [12.9, 17.5]
ubuntu-24.04-arm: 1 benchmark(s), 10 runs: 81.1% [78.5, 83.5]
ubuntu-24.04-arm: 10 benchmark(s), 14 runs: 65.8% [62.8, 68.7]
ubuntu-24.04-arm: 40 benchmark(s), 16 runs: 59.2% [56.1, 62.3]
ubuntu-latest: 1 benchmark(s), 10 runs: 81.3% [78.7, 83.7]
ubuntu-latest: 10 benchmark(s), 14 runs: 67.9% [64.9, 70.8]
ubuntu-latest: 40 benchmark(s), 16 runs: 62.7% [59.6, 65.7]
```
