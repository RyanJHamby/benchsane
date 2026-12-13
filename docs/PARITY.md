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
