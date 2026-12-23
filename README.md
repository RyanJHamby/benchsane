# benchsane

<!-- mcp-name: dev.ryanjhamby/benchsane -->

[![PyPI](https://img.shields.io/pypi/v/benchsane)](https://pypi.org/project/benchsane/)
[![Python](https://img.shields.io/pypi/pyversions/benchsane)](https://pypi.org/project/benchsane/)
[![CI](https://github.com/RyanJHamby/benchsane/actions/workflows/ci.yml/badge.svg)](https://github.com/RyanJHamby/benchsane/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](https://github.com/RyanJHamby/benchsane/blob/main/LICENSE)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/RyanJHamby/benchsane/badge)](https://scorecard.dev/viewer/?uri=github.com/RyanJHamby/benchsane)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen)](https://github.com/RyanJHamby/benchsane/blob/main/pyproject.toml)

**Benchmark regressions in CI with a known false-alarm rate: run the PR and its base on the same runner, alternating, and flag a change only when it clears a fixed statistical bar.**

Benchmark alerts in CI usually compare the PR's numbers with numbers stored from an earlier job. On shared runners the earlier job often ran on a faster or slower machine, so a threshold either fires on noise or is set loose enough to miss real regressions. benchsane measures both commits in the same job instead, interleaved in random order, and gives each benchmark a verdict from an exact, distribution-free test, corrected for the size of the suite. Pairing in one job isn't new (asv continuous, cbdr and others do it; see [the comparison](https://github.com/RyanJHamby/benchsane/blob/main/docs/COMPARISON.md)); what benchsane adds is that test, github-action-benchmark's formats, published calibration and machine-state checks, with no server. [How the two approaches compare on GitHub's runners](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/threshold-vs-paired.md).

**What it costs and what it catches, at the defaults:** 22 to 34 suite runs per job: 10 to 16 rounds of base and PR (more rounds for suites with more benchmarks, so the Holm-corrected test can still flag something), plus a warm-up round. On `ubuntu-latest`, over [four calibration runs](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/four-runs.md), 10 rounds raised false alarms on 1.5% to 2.5% of unchanged benchmarks and caught 66.2% to 81.3% of real 10% slowdowns and 27.0% to 37.8% of real 5% slowdowns; 30 rounds caught 97.6% to 100% of the 10% slowdowns and 78.5% to 91.4% of the 5% ones. The one run [pre-registered for these rates](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/holdout-49049675601.md) and scored blind had 2.4% false alarms and, at 10 rounds, the best detection of the four (81.3% and 37.8%). Those rates are for a single benchmark. In a suite, Holm's correction raises the bar for each benchmark, so at the default run counts a 10% slowdown in one benchmark was caught 51.4% to 67.9% of the time in a 10-benchmark suite and 45.9% to 62.7% in a 40-benchmark suite. `benchsane calibrate` measures the same for your suite on your runner.

If you use github-action-benchmark, migrating is a few lines: keep your `tool` and `output-file-path`, move the benchmark command into `run`, and fetch full history. It reads all twelve of github-action-benchmark's `tool` formats, plus hyperfine, pyperf, Bencher's BMF, JUnit XML and CSV ([input formats](https://github.com/RyanJHamby/benchsane/blob/main/docs/INPUT-FORMATS.md)). It doesn't keep history. A sticky PR comment is opt-in, posted from a second job that never runs PR code ([recipe](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#pr-comments)). For Rust's criterion, run `cargo bench -- --output-format bencher`.

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- uses: RyanJHamby/benchsane@v0
  with:
    tool: go                          # any github-action-benchmark tool, or hyperfine, pyperf, bmf, junit, csv
    output-file-path: output.txt
    run: go test -bench . -run '^$' > output.txt
```

The job summary gets one row per benchmark: base, PR, change, interval and verdict (slower, faster, or no real change). See [Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md).

**Trust:**
- Every number can be re-checked. Outputs keep every raw value, the seed and the design, and verdicts recompute from them byte for byte.
- [The method](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md) is written down, with its assumptions and limits. False-alarm rates are [measured on real runners](https://github.com/RyanJHamby/benchsane/tree/main/docs/calibration/), not assumed.
- Calibrate your own runner: `benchsane calibrate --tool go --run "..." --output output.txt` runs your suite against itself and reports the smallest change it can catch.
- Standard library only, no network calls, no telemetry. It works air-gapped, on self-hosted and on-prem runners.
- Versioned JSON schemas and a [stability policy](https://github.com/RyanJHamby/benchsane/blob/main/docs/STABILITY.md).

Beyond CI, benchsane is a toolkit for measuring honestly:

- **`doctor`** checks whether this machine is fit to measure on. It's read-only, and every finding links to an explanation.
- **`ab`** compares two commands properly: fresh processes, randomized interleaving, paired analysis, and an A/A mode that measures your noise floor.
- **`check`** tests a speed claim ("2x faster") against measurements on two git refs.
- **`kb`** holds 119 cards (41 checked against cited sources, 78 still unverified) on what goes wrong across languages, compilers, kernels, CPUs, GPUs, clouds and workloads, usable offline.
- **Agents** get the same knowledge as a Skill or a read-only MCP server, so your coding agent stops quoting numbers it shouldn't.

It complements hyperfine, Google Benchmark, JMH, perf, Bencher and CodSpeed rather than replacing them. See [what it builds on](https://github.com/RyanJHamby/benchsane/blob/main/docs/EXISTING-TOOLS.md).

**Curious?** [Check whether your environment variables change a program's speed](https://github.com/RyanJHamby/benchsane/tree/main/examples/layout-bias).

**Status: 0.3.1, early. CI verdicts are calibrated on GitHub's Linux runners; macOS runners are too noisy for small changes.** Each card is `cited` (its main claim was checked against the linked sources) or `unverified` (a lead, written without a checked source). [Verifying a card is a great first contribution](https://github.com/RyanJHamby/benchsane/blob/main/CONTRIBUTING.md).

## Try it in a minute

No install, no config. Compare two commands the way `bench` compares two commits: alternating, in fresh processes, with a paired interval.

```bash
D=$(mktemp -d)                          # a fresh directory each time: benchsane never overwrites a run
uvx benchsane ab -a 'python3 -c "sum(range(10**6))"' -b 'python3 -c "sum(range(2*10**6))"' --out "$D/demo"
cat "$D/demo/report.md"                 # verdict, interval and a quotable claim that carries its evidence
uvx benchsane doctor                    # is this machine fit to measure on?
```

`-b` does twice the summing, but the report shows a change well under +100%: each run also pays Python's start-up time, which is the same for both. That's what a whole-process timing measures. The exact figure differs between machines and between pastes (start-up's share of each run moves with caches and load), which is why the verdict comes with an interval: read the interval, not the point estimate. `uvx` comes with [uv](https://docs.astral.sh/uv/getting-started/installation/); without it, `pip install benchsane` and drop the `uvx`.

## Install

```bash
uvx benchsane doctor                 # Run with no install
pipx install benchsane               # Or install it
uvx benchsane@0.3.1 doctor           # Or pin it, as you should in shared tooling
```

The core uses only the Python 3.10+ standard library, makes no network calls and sends no telemetry.

## Use

```bash
benchsane doctor                      # Is this machine fit to measure on?
benchsane kb search --tag rust --tag linux
benchsane kb show linux.aslr

# Measure the noise floor, then compare
benchsane ab -a './bench_old' --aa --out bench/runs/2026-11-03-aa
benchsane ab -a './bench_old' -b './bench_new' --env-pad --out bench/runs/2026-11-03-new

# Compare existing hyperfine, Google Benchmark, pyperf or plain-number files
benchsane compare old.json new.json --fail-on-regression

# How many blocks do I need to detect a 5% change? Plans from an A/A run or a calibration
benchsane plan --from bench/runs/2026-11-03-aa/samples.json --effect 0.05

# How often is this host's analysis wrong? A/A runs and planted slowdowns.
# trials x 5 kinds (A/A + 4 effects) x 30 pairs: budget hours, not minutes. It prints an estimate first.
benchsane calibrate --out bench/cal/2026-11-03 --trials 50

# Use the results elsewhere
benchsane export bench/runs/2026-11-03-new/samples.json --to csv        # Also: bmf, github-benchmark, claim, evidence

# Run a benchmark suite on base and PR, interleaved, with a verdict per benchmark
benchsane bench --tool pytest --run "pytest bench/ --benchmark-json=out.json" --output out.json --base origin/main

# What can this suite detect on this machine? Runs it against itself
benchsane calibrate --tool pytest --run "pytest bench/ --benchmark-json=out.json" --output out.json

# Check a speed claim against two git refs (see docs/CHECK.md)
benchsane check --base origin/main --cmd './bench_new' --claim "2x faster"

# Check a speed claim's evidence block in a PR body (see docs/EVIDENCE.md)
benchsane evidence verify pr-body.md --samples bench/runs/2026-11-03-new/samples.json
```

`ab` randomizes order inside each block, runs each command in a fresh process, checks exit codes, discards stdout, and pairs samples within blocks so that shared drift cancels out. It writes `samples.json`, `env.json` and `report.md`, and refuses to overwrite an existing run. Each report includes a one-sentence claim that carries its own evidence, so a number doesn't lose its context when it's pasted elsewhere. All JSON output is versioned, and [the formats are documented](https://github.com/RyanJHamby/benchsane/blob/main/docs/OUTPUT-FORMATS.md).

## Connect an agent

benchsane gives coding agents a Skill (how to measure, when not to quote a number) and a read-only MCP server with seven tools: `kb_search`, `kb_get`, `doctor`, `capture_env`, `compare`, `verify_evidence`, `ci_recipe`. None can run a command or change the system.

**Ask your agent to add a regression check.** With the Skill or plugin installed, "add benchmark regression checks to CI" makes the agent run `benchsane init-ci`, which detects the harness (criterion, `go test -bench`, pytest-benchmark, benchmark.js, Google Benchmark, JMH, BenchmarkDotNet) and writes `.github/workflows/benchsane.yml`. Without an agent, run it yourself: `uvx benchsane init-ci --write`.

The MCP server starts through `uvx`, so it needs [uv](https://docs.astral.sh/uv/getting-started/installation/) on the PATH (or install `benchsane[mcp]` with pip and use the `benchsane-mcp` command). The tools are marked read-only, so clients that honour MCP annotations can run them without a prompt.

**Claude Code** (Skill and MCP server together, as a plugin):

```
/plugin marketplace add RyanJHamby/benchsane
/plugin install benchsane@benchsane
```

**Codex:**

```bash
codex mcp add benchsane -- uvx --python 3.12 --from "benchsane[mcp]==0.3.1" benchsane-mcp
benchsane install-skill --dir .agents/skills      # the Skill, for agents that read .agents/skills
```

**Cursor, VS Code, Windsurf, Claude Desktop, Zed and any other MCP client:** add this server (stdio):

```json
{
  "mcpServers": {
    "benchsane": {
      "command": "uvx",
      "args": ["--python", "3.12", "--from", "benchsane[mcp]==0.3.1", "benchsane-mcp"]
    }
  }
}
```

**Skill only** (costs almost no context until it's needed; works with anything that reads `SKILL.md`):

```bash
benchsane install-skill                 # .claude/skills/benchsane
benchsane install-skill --dir .agents/skills
```

MCP Registry name: `dev.ryanjhamby/benchsane`.

## In CI

**Start from your project:** `uvx benchsane init-ci` prints a workflow for the benchmark harness it finds (`--write` saves it, `--ci gitlab` gives the GitLab include). It reads manifest files only and marks anything it can't infer with `TODO`.

**Benchmark suites** (the mode above). Options: `setup` (e.g. a build, run once per commit), `runs`, `max-minutes`, `fail-on-regression` (or `fail-on-alert`), `min-effect`, and `aa: "true"` to measure the suite against itself. Outputs: `slower`, `faster`, `report`, `json`. Full workflow: [docs/action/bench.workflow.yml](https://github.com/RyanJHamby/benchsane/blob/main/docs/action/bench.workflow.yml). Run time is about two suite runs per round, plus one warm-up round: 22 suite runs for a one-benchmark suite, up to 34 for a suite of 26 to 102 benchmarks. Cap it with `max-minutes`, run a subset of benchmarks, or run on a label or nightly. [MIGRATING.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md) explains how many rounds and why.

**Speed claims in PR descriptions.** `mode: claim` runs a command on the PR's base and head and judges the claim. See [docs/action/claim.workflow.yml](https://github.com/RyanJHamby/benchsane/blob/main/docs/action/claim.workflow.yml) and [docs/CHECK.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/CHECK.md). Run both modes on `pull_request`, never `pull_request_target`: they execute the PR's code ([SECURITY.md](https://github.com/RyanJHamby/benchsane/blob/main/SECURITY.md)). Linux and macOS runners only; the Action stops with an error on Windows.

**Two result files you already have:**

```yaml
- uses: RyanJHamby/benchsane@v0
  with:
    baseline: results/base.json
    candidate: results/pr.json
    fail-on-regression: true
```

The Action never needs a write token.

**GitLab, Jenkins, Forgejo, Gitea and air-gapped runners** run the same command. There's a GitLab CI/CD component, a Jenkinsfile and a Forgejo workflow: see [docs/CI.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md). For history and dashboards, pair it with [Bencher](https://github.com/bencherdev/bencher) or [CodSpeed](https://codspeed.io).

## Limits

- **It costs CI time.** Each round runs your suite on both commits, so a job takes about two suite runs per round, for 10 to 16 rounds by default: 22 to 34 suite runs, depending on how many benchmarks the suite has.
- **10 rounds miss some real regressions.** Between 1 in 5 and 1 in 3 real 10% slowdowns and most 5% slowdowns passed at 10 rounds on `ubuntu-latest`, depending on the calibration run; use 30 rounds when small changes matter. A verdict of no real change bounds the change by its interval; it doesn't prove there is none.
- **On Linux runners, a plain rule catches more.** Run both versions 10 times in one job and alert when the new median is over 105% of the old one: on `ubuntu-latest` that caught 90.8% to 95.7% of real 10% slowdowns with 1.4% to 4.9% false alarms, where benchsane at 10 rounds caught 66.2% to 81.3% with 0.7% to 1.4% (counting only "slower" calls). On macOS runners the same rule fired on 10.0% to 12.6% of unchanged code and benchsane on 0.8% to 1.2%, though benchsane caught only 33.1% to 38.1% of the slowdowns there. The cutoff was picked after seeing the data ([details](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/four-runs.md#a-plain-rule-catches-more-on-linux)). benchsane's test needs no cutoff matched to your runner's noise.
- **It judges the median.** A change that only moves rare tail events (p99 latency) can leave the median unchanged. Tail metrics are on the roadmap.
- **It doesn't control the machine.** It detects and reports turbo, throttling, steal time, container throttling, clock-source switches, hybrid cores and GPU clock limits, and pairing cancels most of them; [MACHINE-STATE.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/MACHINE-STATE.md) lists every source and what's yours to fix. GPU timing must be synchronized by your harness.
- **Noisy runners raise the floor.** Shared runners don't break the false-alarm guarantee, but the smallest detectable change gets larger. `benchsane calibrate` tells you how large; dedicated runners do much better. macOS hosted runners are too noisy for small changes.
- **No history or dashboards.** Pair it with Bencher, CodSpeed or github-action-benchmark's charts.
- **Early.** 0.x: JSON schemas are versioned, but the CLI can still change between minor releases ([STABILITY.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/STABILITY.md)). Most knowledge cards are unverified.

The full list, with the assumptions behind each verdict, is in [METHODOLOGY.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md#7-assumptions-and-known-limits).

## Using it inside a company

See [docs/USING-AT-WORK.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/USING-AT-WORK.md). In short: pin a tag, keep results in your own repo, and keep private cards in your own directory via `BENCHSANE_KB_PATH`.

## Docs

- [CI recipes by language](https://github.com/RyanJHamby/benchsane/blob/main/docs/recipes/README.md): Rust, Go, Python, JavaScript, C++, Java, .NET
- [FAQ](https://github.com/RyanJHamby/benchsane/blob/main/docs/FAQ.md): the questions people ask about benchmark regressions in CI
- [Methodology](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md): exactly how verdicts are computed, the assumptions and the limits
- [Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md)
- [CI beyond GitHub](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md): GitLab component, Jenkins, Forgejo, air-gapped
- [Compared with github-action-benchmark, Bencher and CodSpeed](https://github.com/RyanJHamby/benchsane/blob/main/docs/COMPARISON.md), with an FAQ
- [Calibration](https://github.com/RyanJHamby/benchsane/tree/main/docs/calibration/): measured false-alarm rates and power on GitHub runners
- [Machine state](https://github.com/RyanJHamby/benchsane/blob/main/docs/MACHINE-STATE.md): clocks, turbo, thermal, hybrid cores, VMs, containers, GPUs, and what benchsane does about each
- [Use cases](https://github.com/RyanJHamby/benchsane/blob/main/docs/USE-CASES.md): workloads, the hardware they run on, and what's covered
- [Stability](https://github.com/RyanJHamby/benchsane/blob/main/docs/STABILITY.md): what is versioned and how it can change
- [The framework](https://github.com/RyanJHamby/benchsane/blob/main/docs/FRAMEWORK.md): the measurement loop and the full configuration matrix
- [Output formats](https://github.com/RyanJHamby/benchsane/blob/main/docs/OUTPUT-FORMATS.md): schemas, metric names, units and exports
- [Existing tools](https://github.com/RyanJHamby/benchsane/blob/main/docs/EXISTING-TOOLS.md): what to adopt rather than rebuild
- [Roadmap](https://github.com/RyanJHamby/benchsane/blob/main/docs/ROADMAP.md): what isn't covered yet

## Contribute

The most useful contribution is a correction with a source. See [CONTRIBUTING.md](https://github.com/RyanJHamby/benchsane/blob/main/CONTRIBUTING.md).

## How this was built

Claude (Anthropic) drafted the code, cards and docs from Ryan Hamby's prompt on 2026-11-03, and the tests were run in a Linux VM. A separate Claude agent then fact-checked the cards against web sources, and its corrections were applied. Most cards remain `unverified`. No human expert has reviewed them yet, so corrections are very welcome. In December 2026, Claude agents built the CI features (`bench`, `check`, `calibrate` and the Action) under Ryan's direction. Agent changes go through pull requests that Ryan reviews and merges. Calibration ran on GitHub-hosted runners, and the raw data and analysis scripts are linked from [docs/calibration/](https://github.com/RyanJHamby/benchsane/tree/main/docs/calibration/). The only numbers this README quotes are calibration rates, each linked to its raw data and analysis script.

## License

Apache-2.0
