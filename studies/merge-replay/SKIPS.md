# Projects left out, and parts of suites used

The draw had 287 repositories. 244 fail a written rule, 12 could not be used, and 31 are in the study with the 10 pilot projects.

## Eligible, but not used

| Project | Reason |
|---|---|
| aws/shim-loggers-for-containerd | needs containerd and logging services; its setup failed without them |
| stac-utils/titiler-pgstac | needs a Postgres database |
| redis/redis-om-python | needs a Redis server |
| BeryJu/gravity | needs an etcd server |
| huggingface/hf-hub | times downloads from huggingface.co |
| raxe-ai/raxe-ce | its benchmarks need an outside service |
| xqlsystems/xarray-sql | one side took over 25 minutes to build |
| Pometry/Raphtory | the two targets tried took 107 and 131 seconds a run with the short settings |
| TinyTinni/ValveFileVDF | sets a fixed 5,000 iterations, so the short settings have no effect: 70 seconds a run |
| groonga/groonga | not tried: needs a full server build and its own test runner |
| pikasTech/PikaPython | not tried: needs a system copy of google-benchmark and its own build scripts |
| benchmark-action/github-action-benchmark | not tried: this is the action itself, and its benchmarks are examples |

## Only part of the suite is used

The exact command for every project is in `scripts/merge_replay_projects.json`. The part was picked by run time and what it needs
installed, before any comparison was run.

| Project | Part used |
|---|---|
| watchman | 3 of 13 packages: stringscore, postalpool, norm |
| go-ipam | the service test package, not the root package |
| gocloak | the benchmarks module, not the root package |
| ferret | 4 packages: vm, parser, formatter, compiler optimization |
| ev-node | BenchmarkProduceBlock only |
| openfga | 8 packages without a datastore or server |
| go-algorand | BenchmarkUintMath in data/transactions/logic |
| halo2 | 4 of 9 targets: arithmetic, hashtocurve, fft, dev_lookup |
| partiql | 6 targets, without graph, JSON and VM scan |
| jagua-rs | ci_bench, 1 of 3 targets |
| orchard | 2 of 5 targets: note_decryption, merkle_crh |
| plexosdb | without the xlarge_300k case, as in its own CI |
| TenSEAL | test names matching bfv or ckks_plain |
| tensordict | the nn and tensorclass folders (124 benchmarks); the whole suite takes 184 seconds |

## Left out by rule

| Rule | Repositories |
|---|---|
| Under 20 stars | 86 |
| Not pushed since 2026-06-01 | 78 |
| Output format not go, cargo, pytest or googlecpp | 56 |
| Under 8 first-parent commits in 2026 | 5 |
| No longer uses github-action-benchmark | 1 |
| In the December fork test | 8 |
| Already in the pilot, so run and reported separately | 10 |

## Dropped after the trial run on GitHub

None yet: the trial has not run.
