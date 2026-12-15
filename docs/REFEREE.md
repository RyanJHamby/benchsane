# Refereeing searched speed claims

An agent that tries many variants and keeps the one that measured fastest will report a speedup even when none of the variants changed anything. Picking the best of N noisy measurements is selection, and the winner's number is biased upward (the winner's curse). `benchsane check` already corrects for this: it re-measures the claim on fresh, interleaved runs that the searcher didn't choose. The referee adds context to that confirmation and keeps a record of the outcome.

## Usage

```bash
benchsane check --base origin/main --cmd "python bench.py" --claim "12% faster" \
  --variants 40 --exploration-runs 10 --agent my-optimizer --outcomes claims.jsonl
benchsane outcomes claims.jsonl
```

- `--variants N`: how many variants the claimant tried before picking this one. `--exploration-runs` is the number of paired runs per variant during the search (default 10).
- The report gains a line like: *"Search: 40 variant(s) tried, 10 run(s) each. On this noise, a search that size with no real change typically reports a … speedup (median). The claimed speedup is bigger than that. Fresh runs confirm it."* The figure depends on the noise this check measured. The JSON output gains a `referee` section (see `benchsane schema check`).
- `--outcomes FILE` appends one `benchsane.claim-outcome/v1` line per check (`benchsane schema claim-outcome`).
- `benchsane outcomes FILE` prints a track record per agent: claims, how many fresh runs confirmed, and how many were no bigger than what the search alone typically produces. Only outcomes from calibrated hosts count.

The verdict is still `check`'s verdict on fresh runs, with its calibrated error rates. The referee never changes it.

## How the search-alone figure is computed

benchsane takes the confirmation's own paired log-ratios and centres them on their median, which removes any real effect. Each value gets a random sign, which is allowed because under no change a pair is as likely to come out either way. From that noise it simulates N variants, each the median of `--exploration-runs` pairs, and keeps the fastest. The reported figure is the median winner over 2000 simulated searches.

It describes the search on this machine's noise. If the search ran somewhere noisier, its winners were inflated more than this.

## How well it matches real searches (exploratory)

`scripts/referee_check.py` checks the figure against real searches on the A/A trials of calibration run [49453479783](https://github.com/RyanJHamby/benchsane/actions/runs/49453479783) (dataset digest `df97480c…edf3a6`; output in [calibration/referee-check-49453479783.txt](calibration/referee-check-49453479783.txt)). Each repetition takes one 30-pair trial as the confirmation and estimates the figure from it. Separately, it runs one real best-of-N search over other trials, with 10 pairs each. There are 300 repetitions per cell.

| label | N | real search winner (median) | estimate from one confirmation (median) |
|---|---|---|---|
| ubuntu-latest | 5 / 20 / 50 | 2.3% / 3.6% / 4.7% | 2.2% / 3.6% / 4.6% |
| ubuntu-24.04-arm | 5 / 20 / 50 | 2.0% / 3.6% / 4.2% | 1.9% / 3.5% / 4.3% |
| macos-latest | 5 / 20 / 50 | 4.2% / 6.5% / 8.8% | 3.7% / 6.5% / 7.8% |

The medians agree within 1.0 point. An upper bound doesn't work: real winners beat the estimate's 95th percentile in 7–27% of repetitions, not 5%. Noise varies more between runs than within one 30-pair confirmation, so one confirmation underestimates the tail. That's why benchsane reports only the median and doesn't call a claim "explained by search" with a confidence level.

These are the Python-loop calibration workload's numbers, not a published rate for any project.
