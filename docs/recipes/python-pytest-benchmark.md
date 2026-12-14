# Catch performance regressions in CI: Python (pytest-benchmark)

**To fail a pull request when a pytest-benchmark benchmark gets slower, without false alarms from runner noise, run the suite on
the PR and its base commit in the same CI job, alternating, and judge each benchmark on the paired differences.**
[benchsane](https://github.com/RyanJHamby/benchsane) does that as a GitHub Action, a GitLab component and a CLI: it reads
pytest-benchmark output and gives each benchmark a verdict (slower, faster, or no real change) from an exact sign-test interval
corrected for the size of the suite. Threshold alerts against an earlier job's numbers mix in the difference between two
runner machines; [the calibration](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/threshold-vs-paired.md) measures how often that fires.

`uvx benchsane init-ci --write` in the repository root detects pytest-benchmark and writes the workflow below (anything it
can't infer is marked `TODO`). Coding agents with the benchsane [Skill or MCP server](https://github.com/RyanJHamby/benchsane/blob/main/README.md#connect-an-agent)
do the same when asked to "add benchmark regression checks to CI".

```yaml
# benchsane: benchmark regression check (python-pytest-benchmark). Written by `benchsane init-ci` 0.3.0.
# On each PR it runs the suite on the PR's base and head, alternating on one runner, and writes a
# verdict per benchmark (slower, faster, or no real change) to the job summary.
# Detected from: pytest-benchmark in the project files, with uv.lock or dependency groups. Evidence: pytest-benchmark field tests (modern-di, mathics-core forks): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time
# pull_request, never pull_request_target: this job runs the PR's code, so it must not see secrets.
name: benchsane
on:
  pull_request:
permissions:
  contents: read
jobs:
  bench:
    runs-on: ubuntu-latest   # calibrated on GitHub's Linux runners; macOS runners are too noisy for small changes
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0   # the base commit must be reachable
      - uses: astral-sh/setup-uv@v7
      - uses: RyanJHamby/benchsane@v0
        with:
          tool: pytest
          output-file-path: "output.json"
          run: "uv run --no-sync pytest --benchmark-only --benchmark-json=output.json --benchmark-max-time=0.1 -q"
          setup: "uv sync --all-extras"   # runs once in each checkout (base and PR)
          max-minutes: "30"           # stop starting new rounds after this long
          fail-on-regression: "true"  # fail the check when a benchmark got slower
# Note: setup builds the environment inside each worktree; an env in the main checkout would test the wrong code.
```

- Evidence: pytest-benchmark field tests (modern-di, mathics-core forks): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time
- Cost: 22 to 34 suite runs per job at the defaults, capped by `max-minutes`; short per-run settings buy more rounds
  ([COST.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/COST.md)). Run once with `aa: "true"` to see how small a change your suite can catch.
- Coming from github-action-benchmark: keep `tool` and `output-file-path` ([MIGRATING.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md)).

## GitLab and other CI

```yaml
# benchsane: benchmark regression check (python-pytest-benchmark) on merge request pipelines.
# Detected from: pytest-benchmark in the project files, with uv.lock or dependency groups. Evidence: pytest-benchmark field tests (modern-di, mathics-core forks): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.0
    inputs:
      tool: pytest
      run: "uv run --no-sync pytest --benchmark-only --benchmark-json=output.json --benchmark-max-time=0.1 -q"
      output-file-path: "output.json"
      image: python:3.12   # needs your toolchain and python3 >= 3.10
      setup: "uv sync --all-extras"
# Note: setup builds the environment inside each worktree; an env in the main checkout would test the wrong code.
```

Anywhere else ([Jenkins, Forgejo, air-gapped](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md)), run this and treat exit code 3 as a failed check:

```bash
benchsane bench --tool pytest --run "uv run --no-sync pytest --benchmark-only --benchmark-json=output.json --benchmark-max-time=0.1 -q" --output output.json \
  --setup "uv sync --all-extras" \
  --base origin/main --fail-on-regression
```

Other languages: [Rust (criterion)](rust-criterion.md) · [Rust (#[bench] on nightly)](rust-libtest.md) · [Go (go test -bench)](go.md) · [JavaScript and TypeScript (benchmark.js)](javascript-benchmarkjs.md) · [C++ (Google Benchmark)](cpp-google-benchmark.md) · [Java and Kotlin (JMH)](java-jmh.md) · [.NET (BenchmarkDotNet)](dotnet-benchmarkdotnet.md). See also the [FAQ](../FAQ.md).

<!-- Generated by scripts/gen_recipes.py from src/benchsane/cisetup.py; the H1 must stay the first line (the docs site
takes the page title from it). Edit those, then rerun it. -->
