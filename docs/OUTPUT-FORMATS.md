# Output formats

Every benchsane output uses the same vocabulary, so scripts, agents and people read results the same way.

## Outputs

| File or command | Schema id | For |
|---|---|---|
| `samples.json` from `ab` | `benchsane.result/v1` | Full record of a run, including raw samples |
| `env.json`, `capture` | `benchsane.env/v1` | What the run happened on |
| `compare --json` | `benchsane.comparison/v1` | Comparison of two existing result files |
| `doctor --json` | `benchsane.doctor/v1` | Host findings and grade |
| `calibration.json` from `calibrate` | `benchsane.calibration/v1` | False-positive rate and detection power on this host, with raw paired samples |
| `plan --json` | `benchsane.plan/v1` | Blocks needed to detect a given effect, simulated from measured noise |
| `check --json` | `benchsane.check/v1` | A speed claim's verdict on two git refs, with its evidence block |
| `bench.json` from `bench` | `benchsane.bench/v1` | Per-benchmark verdicts for a suite run on base and PR, with every raw value |
| `export --to evidence` | `benchsane.evidence/v0` (draft) | A claim's numbers, method and rerun command, for a PR body. See [EVIDENCE.md](EVIDENCE.md) |
| `report.md` | None (for people) | Result, claim, method, host, warnings, data |

Print a schema with `benchsane schema result` (also `comparison`, `doctor`, `env`, `calibration`, `evidence`, `plan`, `check`, `bench`, `run`). They're JSON Schema draft 2020-12 files, and the test suite validates real output against them.

**Versioning.** Within `v1`, fields may be added but won't be renamed or removed, and meanings won't change. Breaking changes get `v2`. Ignore fields you don't recognize. Until the 1.0 release, a `v1` schema may still change, and any change will be listed in the release notes.

## Labels

| Concept | Label | Notes |
|---|---|---|
| The reference side | `baseline` | The denominator for every change |
| The side being tested | `candidate` | |
| Change | `change_percent` | `(candidate / baseline − 1) × 100`. Positive means a larger value, which for time means slower |
| Ratio | `ratio` | `candidate / baseline`, or the median of paired ratios for `ab` |
| Interval | `ci` | Holds `level`, `method`, and bounds for the ratio and the change |
| Verdict | `verdict` | `faster`, `slower`, `no-detectable-difference` or `below-threshold` |
| Check severity | `level` | `ok`, `info`, `warn` or `fail` |
| Host grade | `grade` | `clean`, `caveated` or `smoke` |
| Timestamps | `created_at`, `captured_at` | ISO 8601 in UTC |

`no-detectable-difference` is deliberately not `no-difference`.

## Metrics

Names and units follow [OpenTelemetry's metric conventions](https://opentelemetry.io/docs/specs/semconv/general/metrics/): hierarchical names, no unit in the name, UCUM units, seconds for durations, and unprefixed bytes.

| Metric | Unit | Better |
|---|---|---|
| `process.wall_time` (primary) | `s` | Lower |
| `process.cpu.user` | `s` | Lower |
| `process.cpu.system` | `s` | Lower |
| `process.memory.max_rss` | `By` | Lower |
| `process.context_switches.voluntary` | `{switch}` | Lower |
| `process.context_switches.involuntary` | `{switch}` | Lower |
| `process.page_faults.major` | `{fault}` | Lower |

Human-readable output scales for reading (`53.56 ms`). JSON and CSV always use the base unit.

## The claim

Each result has a `claim`: one sentence meant to be pasted into a PR, doc or post, with its evidence attached.

```text
Candidate is 12.3% slower than baseline in median process.wall_time (95% CI +10.1% to +14.2%; n=30/30 process runs; <CPU>, <cores> physical cores, Linux <kernel>; host grade clean; <date>; commit <hash>).
```

*The figures above are illustrative, not a measurement.*

Precision follows the interval: one decimal place normally, and two when the interval is narrower than one percentage point. A `smoke`-grade report labels its claim as not for quoting.

## Exports

```bash
benchsane export samples.json --to csv                 # Tidy: one observation per row
benchsane export samples.json --to bmf --name mybench  # Bencher Metric Format
benchsane export samples.json --to github-benchmark    # github-action-benchmark
benchsane export samples.json --to claim               # Just the sentence
```

| Target | Format | Notes |
|---|---|---|
| Spreadsheets, pandas, R | `csv` | Columns: `arm, block, env_pad_bytes, metric, value, unit` |
| [Bencher](https://bencher.dev/docs/reference/bencher-metric-format) | `bmf` | `value` is the median, and the bounds are min and max. BMF has no unit field, so the measure is named `wall-time-seconds` |
| [github-action-benchmark](https://www.github.com/benchmark-action/github-action-benchmark) | `github-benchmark` | Use with `tool: customSmallerIsBetter`. `value` is the median, and `range` is the median absolute deviation |

## Run records

`bench --out DIR` writes a run directory that ties the verdicts to the CI job, the exact inputs and the raw output of every suite run:

```
DIR/
  manifest.json          benchsane.run/v1 (benchsane schema run)
  bench.json             results (benchsane.bench/v1)
  summary.md             ends with the run id
  blobs/sha256/<hex>     each raw suite output file, named by its sha256
  SHA256SUMS             every file above
```

The manifest records the benchsane version and a digest of its installed files; the CI job (GitHub `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT`, `GITHUB_WORKFLOW_REF`, `ImageOS`, `ImageVersion`, `RUNNER_*`; GitLab `CI_PIPELINE_ID`, `CI_JOB_ID`, `CI_RUNNER_ID`; Jenkins `BUILD_URL`); base and head commit and tree SHAs with the sha256 of each lockfile at each ref; the command line; cgroup CPU and memory limits, SMT state and the DMI product name (the instance type on most clouds); and, for every suite run, its phase, block, side, start time, monotonic start and end, exit code and the sha256 of its raw output. Environment variables: a short allowlist that changes what is measured (`RUSTFLAGS`, `CFLAGS`, `GOMAXPROCS`, `OMP_NUM_THREADS`, `PYTHONHASHSEED`, `CUDA_VISIBLE_DEVICES`, …) in clear; every other variable by name and the sha256 of its value; names that look like credentials (`TOKEN`, `SECRET`, `KEY`, `PASS`, …) by name only. Hostnames and usernames are not recorded.

**Run id.** `run_id` is the sha256 of the manifest in RFC 8785 canonical JSON, with the `run_id` field left out. It's shown as `bsr_` plus 12 hex digits. Anyone with the directory can recompute it; changing any recorded byte changes it.

**`benchsane verify DIR`** checks a run without rerunning anything: every file against SHA256SUMS (and no unlisted files), the run id against the manifest, `bench.json` and every blob against the manifest's hashes, each raw output re-parsed to the recorded values, and the verdicts recomputed from the raw values (`rescore`), which must match byte for byte. It exits 0, or 1 and names each problem. Editing a verdict and then redoing every hash still fails, because the verdict no longer follows from the data; editing a raw value fails against the raw output.

`bench` refuses to write into a directory that already holds a run (exit 2).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success, including a run that found regressions when no `--fail*` flag was given |
| 1 | The run couldn't finish or produced nothing to judge (see the table below) |
| 2 | Bad input or usage: a missing flag, an unreadable file, an output directory that already holds results |
| 3 | `bench --fail-on-regression` or `compare --fail-on-regression` found a benchmark slower |
| 4 | `check --fail`: the verdict is against the claim. `evidence verify`: no evidence block found |
| 5 | `bench --margin M --fail-unless-parity`: the suite wasn't shown within ±M (see [PARITY.md](PARITY.md)) |
| 6 | `ledger status --fail-over-budget`: a benchmark's drift since `--since` is over `--budget` (see [LEDGER.md](LEDGER.md)) |
| 7 | `ledger status --fail-over-budget`: the range has merges with no ledger entry (pass `--allow-gaps` to accept) |

Code 1 per command:

| Command | Exits 1 when |
|---|---|
| `bench`, `calibrate --tool` | A suite run or `setup` failed or timed out (`--timeout`, default 3600 s per run), a ref doesn't exist in the clone, the suite's output isn't in the expected shape, or no benchmark appeared in every run |
| `ab` | A command exited non-zero, couldn't be started, or ran past `--timeout` |
| `check` | `--claim-from` has no speed claim, or a command or `setup` failed, couldn't be started or timed out |
| `doctor` | The host was graded `smoke`, or any warning with `--strict` |
| `evidence verify` | A block's numbers, digest or claim sentence don't match its data |
| `verify` | A run directory's hashes, run id, raw outputs or verdicts don't match |
| `claims` | No speed claim found |
| `plan` | No run count reaches the requested power |

A run that aborts prints `Aborted:` and the reason on stderr, so a CI log shows why without rerunning. A ref missing from a shallow clone gets a hint (`fetch-depth: 0` on GitHub, `GIT_DEPTH: 0` on GitLab, or `git fetch --unshallow`).

The meaning of each code is part of the stable interface (see [STABILITY.md](STABILITY.md)). A new failure condition gets a new code rather than reusing one.

Formats not included yet: JUnit, OpenMetrics and OTLP. They're worth adding only when someone needs them. SARIF doesn't suit `doctor`, because its findings describe a machine rather than a location in code.
