# Changelog

All user-visible changes are recorded here. The project follows [Semantic Versioning](https://semver.org/) for the Python API in `benchsane.api` (not yet created), the CLI flags and exit codes, and the JSON schemas. Pre-1.0, minor releases may include breaking changes, and each is listed under "Changed".

## Unreleased

### Added
- Parity verdicts: `bench --margin 0.03` also says, per benchmark and for the suite, whether the change is shown within ±3% (`within`, `beyond` or `inconclusive`). A benchmark is within when its 95% sign interval lies inside the margin: two one-sided sign tests at 2.5% each. The suite is within only if every benchmark is (intersection-union), so the suite claim's error rate stays at or under 2.5% for any suite size. `--fail-unless-parity` exits 5 otherwise; the Action takes `margin` and `fail-unless-parity` and sets a `parity` output. On held-out runner data the boundary error rate was at most 2.3% in all 36 cells (`scripts/parity_rates.py`, docs/PARITY.md).
- `bench --budget-minutes N` spends a time budget instead of a fixed run count: pairs of runs keep starting while the next one fits, up to `--runs` or 200, with a note when the budget fits fewer runs than the default. The Action takes `budget-minutes`. docs/COST.md gives checked short per-run settings for go, criterion, pytest-benchmark, Google Benchmark and Catch2, which buy several times more runs in the same CI time.
- `scripts/method_comparison.py` and a METHODOLOGY section that scores the calibration data with the sign test, Wilcoxon, a t-test, Mann-Whitney and the bootstrap. On this workload all but the bootstrap kept false alarms within 5%, and the sign test had the least power (28.2% vs 45–53% of 5% slowdowns at 10 runs). The section says so and why the sign test stays the default for now.
- `docs/numbers.json` registers every number the docs publish from benchsane's own data, with its dataset digest, script and the output line it comes from. `scripts/reproduce.sh` downloads the calibration run, checks the digest, reruns the scripts and confirms each number; `tests/test_numbers.py` fails when the README, llms.txt or COMPARISON quote a rate that isn't registered, or when the recorded output and the registry disagree. `scripts/methodology_table.py` regenerates the METHODOLOGY calibration table, which now shows the effective planted effect.
- Run records: `bench --out DIR` also writes `manifest.json` (`benchsane.run/v1`), each raw suite output under `blobs/sha256/`, and `SHA256SUMS`. The manifest ties the run to its CI job, commit and tree SHAs, lockfile hashes, cgroup limits, instance type and per-run timestamps and exit codes; environment values are hashed except an allowlist, and credential-like names are kept by name only. `run_id` is the sha256 of the RFC 8785 canonical manifest, shown as `bsr_…` in the summary.
- `benchsane verify DIR` checks a run directory: hashes, run id, raw outputs re-parsed and verdicts recomputed. Exit 1 names each problem. `benchsane schema run` prints the manifest schema.
- `python3 -m benchsane` runs the CLI, so a source checkout works with `PYTHONPATH=src` and nothing installed.
- `scripts/readiness.sh`: the must-pass release checks as code (offline install of the wheel, version pins, PyPI-safe links, try-it twice, bench on a planted slowdown, `verify` on an untouched and a tampered run, every schema, the Action's from-source path, the numbers registry), writing a JSON report. `--published X.Y.Z` checks PyPI, the tag, pip, uvx and the Action's clone line after a release. The release workflow template runs both: the first gates publishing, the second runs after it.
- `--timeout` on `bench` and `check` (default 3600 s per suite or command run) and on `ab` (off by default). A hung run is stopped with its whole process group and the job fails with a message, instead of sitting until the CI job's own limit.
- `evidence verify` also checks the claim sentence: a block whose sentence was edited (a different verdict or interval than its numbers give) fails.

### Fixed
- `bench` no longer drops benchmarks silently. Every name it sees is either compared or listed in `bench.json` `coverage` with the reason (`only_base`: removed or renamed in the PR; `only_head`: new; `intermittent`: missing from some runs; `nonpositive`: a zero or negative value), and the summary names them in a note. With `--margin`, any unmeasured base benchmark keeps the suite `not-shown` (exit 5 under `--fail-unless-parity`): before, a PR that deleted its one slow benchmark was reported as shown at parity for the whole suite. The suite `parity` object gains `unmeasured`.
- `bench` crashed with `ZeroDivisionError` when a benchmark reported 0 (for example a custom metric at zero); that benchmark is now listed under `coverage.nonpositive` and the rest of the suite is judged.
- README links are absolute, so they work on the PyPI project page (36 were relative), with a test. Source files carry SPDX license headers, with a test.
- The README try-it uses a fresh `mktemp -d` directory, so pasting it twice works, and explains why the measured change differs between runs. It says `uvx` and the plugin's MCP server need uv, and that `calibrate --trials 50` takes hours.
- METHODOLOGY labels the 85.6% row "planted 5%" like the calibration page, and says why the wall-time change is about 4.5%.
- Sources: Phoronix Test Suite and AIPerf link to their official repositories, and the Skill-versus-MCP note cites Anthropic's docs instead of aggregator blogs. mew added to the comparison.
- MCP server: refusals (unknown card, no evidence block, a path outside the allowed directories, an unreadable file) now reach the agent with their reason under MCP SDK 2.x, which had replaced them with a bare "Error executing tool". Every tool carries read-only annotations (`readOnlyHint`, not destructive, idempotent, closed world), and `serverInfo.version` is the package version. The `mcp` extra now needs `mcp>=1.10`.
- The Action stops with a clear error on Windows runners instead of failing later.
- GitLab component and Forgejo example no longer `pip install` into the image's system Python, which Debian-based images (including `golang:*`) refuse under PEP 668. They run benchsane from a shallow clone of the release tag; `install` still accepts a pip command for an internal index.
- JSON Schema `$id`s are now URLs that serve the schema file (raw.githubusercontent.com on `main`); they pointed at a GitHub path that returned 404.
- Workflow snippets use `actions/checkout@v7`. SECURITY.md, CHECK.md, the README and both example workflows warn against `pull_request_target`: the Action runs the PR's code.
- Clear one-line errors instead of tracebacks: a command that doesn't exist in the checkout, a directory that isn't a git repository, a base or head ref that isn't in the clone (with a `fetch-depth: 0` / `GIT_DEPTH: 0` / `git fetch --unshallow` hint for shallow clones), and suite output that is valid JSON in the wrong shape.
- Progress on a non-terminal (CI logs) prints about ten lines instead of one carriage-return line per round. `calibrate` prints an estimate of how long it will take.
- Times in summaries use a readable unit (850.5 µs, not 0.0008505 s).
- The default round count is even, and `max-minutes` stops only after a whole base-first/PR-first pair, so counterbalancing is always complete. An odd default rounds up by one (a 2-benchmark suite now gets 12 rounds, not 11).
- `docs/OUTPUT-FORMATS.md` lists what exit code 1 means for each command.
- `googlecpp`: output written with `--benchmark_report_aggregates_only=true` (only mean/median/stddev/cv rows) aborted with "no googlecpp benchmark results found". It now reads each benchmark's median aggregate. Rows with `error_occurred` (skipped benchmarks) are ignored instead of read as 0.
- `benchmarkjs`: lines with text after the sample count, such as `... (96 runs sampled) Time: 10.67us`, are now read; before, a suite that printed them reported no benchmarks.
- `bench` on a src-layout Python project (`src/<package>` plus `pyproject.toml`, `setup.py` or `setup.cfg`) could compare the main checkout's code with itself: an editable install made in the main checkout points every worktree's imports back at the main checkout, so a real slowdown read as no change. `bench` now puts each worktree's `src/` first on `PYTHONPATH` for `setup` and the suite, records `design.python_src_path`, says so in the report, and hints at building in `setup` if the import then fails.

### Changed
- The README and llms.txt now say that a suite catches less per benchmark than a single benchmark does, using held-out rates from `scripts/parity_rates.py` (10% slowdowns at the defaults on ubuntu-latest: 67.9% in a 10-benchmark suite, 62.7% in a 40-benchmark suite). They're registered in numbers.json, and the full output is recorded in PARITY.md.
- Launch numbers now come from the pre-registered held-out calibration run 49049675601 (README, llms.txt, COMPARISON): 10 rounds on ubuntu-latest, 2.4% false alarms [1.5, 3.6], 81.3% of 10% slowdowns caught. The exploratory run's numbers stay registered under `exploratory_` keys and are shown side by side in docs/calibration/README.md. `scripts/reproduce.sh` checks every registered run and that the docs record each script's output verbatim (it found the METHODOLOGY table's rows out of the script's order, now fixed).
- `bench --out` refuses a directory that already holds a run (exit 2). The Action and the GitLab, Forgejo and Jenkins examples clear their run directory first.
- The GitHub Action no longer pip-installs benchsane. It runs from the Action's own checkout (benchsane is standard-library only), so a run downloads nothing: no build backend fetched from PyPI on every run, and it works on air-gapped and GHES runners and on system Pythons that refuse pip installs (PEP 668). Each step runs benchsane from the checkout through a shell function, and nothing is written to `GITHUB_ENV` or `GITHUB_PATH`. It now stops with a clear error when `python3` is older than 3.10.
- Docs say what benchsane does without overclaiming: a fixed, measured false-alarm rate instead of "only real changes"; "migrating is a few lines" instead of "drop-in", with what's missing (history, comments, `jmh`, `benchmarkdotnet`, `julia`, `benchmarkluau`); 119 knowledge cards, 41 source-checked; criterion needs `cargo bench -- --output-format bencher`. The README states the cost (22 to 34 suite runs per job at the defaults, depending on suite size) and the measured detection rates up front.
- `docs/COMPARISON.md` credits prior same-job tools (asv continuous and Quansight's 2021 measurement, cbdr, tango, perfgate, zenbench, the openpgpjs PR-benchmark Action, benchstat, instruction counting) and says what benchsane adds.

## 0.3.0 - 2026-12-18

### Added
- `bench` counterbalances run order: blocks come in pairs, one base-first and one head-first, so carryover from the previous run (caches, JIT, GC, heat) cancels instead of averaging out. `design.order` is `counterbalanced_pairs`.
- `bench` measures order effects per benchmark (exact permutation test) and notes any benchmark that changes when it runs second (`order_effects` in bench.json).
- `bench` snapshots machine state before and after (mean CPU frequency, hottest sensor, governor, turbo, thermal throttle count, load, NVIDIA clocks, temperature, power and clock-limit reasons) in `machine`, and notes any change in the verdict. It also notes per-benchmark drift between halves.
- `bench` also records VM steal time, container CPU-quota throttling, major page faults, swap-ins and the kernel clock source before and after, and says in the verdict when any of them interfered. It notes benchmarks reporting under 0.5 ns per iteration (work optimized away).
- `bench` notes bimodal benchmarks (two clear clusters of runs, a conservative gap test: 0.02–0.5% false positives on unimodal simulated data) and stores the full environment capture in `env`. The summary explains that no-detectable-difference bounds the change by the interval.
- `doctor` checks that the TSC is invariant (`constant_tsc`, `nonstop_tsc`) and measures timer resolution and the cost of one timer read.
- `doctor` detects ARM big.LITTLE cores (by `cpu_capacity`) and Apple Silicon performance and efficiency cores, and reports a macOS CPU speed limit. `bench` records AMD GPU temperature, clocks and power with `rocm-smi`.
- `docs/MACHINE-STATE.md`: every source of machine change (clocks, frequency, heat, cores, VMs, containers, warm-up, layout, GPUs) and whether benchsane cancels it, detects it, or leaves it to you. `docs/USE-CASES.md`: workloads and environments with their coverage. cbdr added to the comparison.
- `bench --cpus 2-5` pins the suite to CPUs (Linux). `doctor` flags hybrid P/E-core CPUs and prints the performance cores to pin to.

- Claude Code plugin: `/plugin marketplace add RyanJHamby/benchsane`, then `/plugin install benchsane@benchsane`, installs the Skill and the MCP server together. Codex setup in the README.
- `docs/CI.md` and `ci/`: a GitLab CI/CD component, a Jenkinsfile and a Forgejo/Gitea workflow, all running `benchsane bench`.
- `docs/COMPARISON.md`: benchsane next to github-action-benchmark, Bencher and CodSpeed, with an FAQ. `llms.txt` summarizes the project for LLMs.
- `scripts/distribute.sh` (maintainer): repository topics, MCP Registry publishing and the GitLab component.
- `tests/test_crosscheck_reference.py`: the sign-test p-values, sign-test intervals, Holm adjustment and minimum block count are checked against SciPy's exact binomial test and quantiles, Holm's 1979 sequential procedure, and a coverage simulation. SciPy joins the `dev` extra.
- README: badges, a one-minute try-it section and a Limits section. `CODE_OF_CONDUCT.md`.
- benchsane benchmarks itself on every PR (`benchmarks/selfbench.py`, workflow in `docs/maintainers/selfbench.workflow.yml`), as a live example of the Action.
- A test that every pinned version (server.json, plugin, docs, CITATION.cff, CI templates) matches the package version.
- Supply chain: OpenSSF Scorecard and zizmor workflows, SHA-pinned actions in the calibration workflow, issue templates (bug, false alarm, feature), a fuller PR template, `CITATION.cff`, a deprecation policy in STABILITY.md and an Action SHA-pin recipe in USING-AT-WORK.md.
- Maintainer scripts: `scripts/release.sh` accepts release candidates (`0.4.0rc1`, published as GitHub pre-releases, floating tags untouched), refuses to tag a commit whose CI isn't green, moves the `v0` and `v0.3` tags only after a successful publish, and rolls them back with `--point`. `scripts/repo-settings.sh` turns on Discussions, private vulnerability reporting, secret scanning, CodeQL and labels. `scripts/metrics.sh` records adoption numbers. Process in `docs/maintainers/RELEASING.md`.

### Fixed
- `bench` crashed with `OverflowError` when a benchmark had more than 1023 non-zero paired differences (`--runs` above 1023): the sign-test p-value divided by a float `2.0 ** n`. It now divides exact integers. Found by the new SciPy cross-check.

### Changed
- The release workflow attests provenance and the SBOM with `actions/attest`, replacing the deprecated `actions/attest-build-provenance` and `actions/attest-sbom`. `scripts/sync-github.sh` copies reviewed workflow files from `docs/maintainers/` into `.github/`.

## 0.2.0 - 2026-12-12

The first release published to PyPI. The `v0.1.0` tag (2026-11-24) marked the knowledge base, `doctor` and `ab`, and was never uploaded, so this release takes the next minor version rather than reuse a tag.

### Added
- `benchsane calibrate --tool go --run CMD --output FILE` (and `bench --aa`, Action `aa: "true"`): runs your own suite against itself, then reports any false alarms and, per benchmark, the smallest change a normal run would catch 80% of the time on this runner. This is the `detectable` field in `bench.json`.
- `docs/METHODOLOGY.md`: the design, interval, test, correction, verdicts, reproducibility, calibration results and known limits, with references. `docs/STABILITY.md`: what is covered by semver, the JSON schema rules, the determinism guarantee and the supported environments.
- `bench.rescore(record)` recomputes verdicts from a saved `bench.json`. The test suite checks it reproduces the record byte for byte.
- Strict type checking (`mypy`, config in pyproject) on the verdict code, property tests (`hypothesis`) for the statistics, a test that runs every command with the network disabled, and a coverage floor.
- The GitHub Action gains a bench mode, a drop-in for github-action-benchmark: keep `tool` and `output-file-path`, move the benchmark command into `run`, and the Action runs `benchsane bench` on the PR's base and head and writes the verdict table to the job summary. Outputs `slower`, `faster`, `report`, `json`. `fail-on-alert` is accepted as a synonym of `fail-on-regression`. Guide: `docs/MIGRATING.md`; example: `docs/action/bench.workflow.yml`.
- `benchsane bench --tool go --run "go test -bench . | tee out.txt" --output out.txt --base origin/main`: runs your existing benchmark suite on base and PR alternately, on the same machine, and gives each benchmark a verdict (slower, faster, below-threshold, no-detectable-difference) from exact sign-test intervals, Holm-corrected across the suite. Same `tool` names and output files as github-action-benchmark. The default run count grows with suite size, because below `bench.min_blocks(m)` runs nothing can be flagged. `--aa` runs base against itself; `--max-minutes` caps the time; `--fail-on-regression` exits 3, as `compare` does. New schema `benchsane.bench/v1`.
- `benchsane.suites`: reads benchmark output in the formats github-action-benchmark supports (`cargo`, `go`, `benchmarkjs`, `pytest`, `googlecpp`, `catch2`, `customSmallerIsBetter`, `customBiggerIsBetter`), with the same tool names. It's checked against that project's own fixtures.
- The GitHub Action gains `mode: claim`: it reads the speed claim from the PR description (or the `claim` input), runs `benchsane check` on the PR's base and head, writes the verdict and evidence block to the job summary, and sets `verdict` and `report` outputs. Example workflow in `docs/action/claim.workflow.yml`. The default `mode: compare` is unchanged.
- `benchsane check --base REF --cmd CMD --claim "2x faster"` (or `--claim-from pr.md`): runs the command on two git refs in temporary worktrees and returns a claim verdict (supported, smaller-than-claimed, not-supported, contradicted, inconclusive, below-detection-floor) with an evidence block. Verdicts against a claim use 99% intervals and are only issued on calibrated hosts. New schema `benchsane.check/v1`. See `docs/CHECK.md`.
- `ab` can run each arm in its own directory (`run_ab(..., cwds=(base_dir, head_dir))`).
- `benchsane claims FILE`: lists the speed claims in a PR body or commit message, with direction and, when the text states a single value, the claimed time ratio. Rule-based (`benchsane.claims`), scored on a hand-labelled corpus of 320 public PR sentences in `tests/data/`.
- `benchsane plan --from FILE --effect 0.05`: how many randomized blocks an `ab` run needs to detect a given change, by simulating from A/A noise you've measured (an `ab --aa` samples.json or a calibration.json) with the same sign-test interval `ab` uses. New schema `benchsane.plan/v1`. The bundled Skill tells agents to size runs this way.
- `benchsane calibrate`: measures this host's A/A false-positive rate and detection power for planted slowdowns, keeps raw paired samples, and can re-score or pool saved runs (`--rescore`). New schema `benchsane.calibration/v1`. See `docs/calibration/`.
- Evidence blocks (draft `benchsane.evidence/v0`): `export --to evidence` writes a claim's numbers, method, sample hash and rerun command as a fenced block for PR bodies; `benchsane evidence verify` checks blocks for consistency and, with `--samples`, recomputes them. See `docs/EVIDENCE.md`.
- `calibrate --ci-method sign` and `stats.ratio_ci(..., method="sign")`: an exact order-statistic (sign-test) interval for the median paired ratio, which never runs narrower than its level. Re-scoring a saved run keeps its method unless you pass a new one. The default is still the percentile bootstrap.
- The bundled Skill now tells agents to measure before claiming a speedup, claim only what the verdict supports, and attach an evidence block. The MCP server gains a read-only `verify_evidence` tool.

### Changed
- The Action's `mode` now defaults to `auto`: bench when `tool` is set, otherwise compare as before. `runs` now defaults to empty (bench picks 10 or more by suite size; claim mode still uses 30).
- `ab` now uses the exact sign-test interval by default (`--ci-method bootstrap` for the old behaviour). Calibration on GitHub runners showed the percentile bootstrap running slightly narrow. Results, comparisons and evidence blocks name the method in `comparison.ci.method` (`sign_test_exact` or `percentile_bootstrap`), and `evidence verify --samples` recomputes with that method. With too few blocks for the requested level, `ab` reports the full range of ratios and warns about the coverage it actually has.
- Renamed the project and package to `benchsane`; environment variables are now `BENCHSANE_KB_PATH` and `BENCHSANE_PAD`; the console scripts are `benchsane` and `benchsane-mcp`; schema ids are `benchsane.<name>/v1`.
- Minimum Python is now 3.10.
- The version now lives only in `src/benchsane/__init__.py`.

### Removed
- A personal tool reference in the bundled Skill.
