# Catch performance regressions in CI: Rust (#[bench] on nightly)

**To fail a pull request when a #[bench] on nightly benchmark gets slower, without false alarms from runner noise, run the suite on
the PR and on its base commit in the same CI job, alternating, and judge each benchmark on the paired differences.**
[benchsane](https://github.com/RyanJHamby/benchsane) does that as a GitHub Action, a GitLab CI/CD component and a CLI:
it reads cargo bench with the built-in #[bench] harness output, gives each benchmark a verdict (slower, faster, or no real change) from an exact sign-test
interval corrected for the size of the suite, and fails the check only on a real slowdown.

Comparing against numbers stored from an earlier job, as threshold alerts do, mixes in the difference between two
runner machines; [the calibration](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/threshold-vs-paired.md) measures how often that fires on
unchanged code.

## Quickest path

In the repository root:

```bash
uvx benchsane init-ci --write    # detects #[bench] on nightly and writes .github/workflows/benchsane.yml
```

It reads manifest files only and prints anything it couldn't infer as `TODO`. Coding agents with the benchsane
[Skill or MCP server](https://github.com/RyanJHamby/benchsane/blob/main/README.md#connect-an-agent) do the same when asked to "add benchmark regression checks to CI".

## The workflow

```yaml
# benchsane: benchmark regression check (rust-libtest). Written by `benchsane init-ci` 0.3.0.
# On each PR it runs the suite on the PR's base and head, alternating on one runner, and writes a
# verdict per benchmark (slower, faster, or no real change) to the job summary.
# Detected from: benches/*.rs use #![feature(test)] (#[bench] on nightly). Evidence: libtest field test (rust-phf fork): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time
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
      - run: rustup default nightly   # not `rustup override`: benchsane builds in worktrees elsewhere
      - uses: RyanJHamby/benchsane@v0
        with:
          tool: cargo
          output-file-path: "output.txt"
          run: "cargo bench > output.txt"
          setup: "cargo bench --no-run"   # runs once in each checkout (base and PR)
          max-minutes: "30"           # stop starting new rounds after this long
          fail-on-regression: "true"  # fail the check when a benchmark got slower
```

The job summary gets one row per benchmark: base, PR, change, interval and verdict.

Notes:
- Evidence: libtest field test (rust-phf fork): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time

## Cost

Each round runs the suite on both commits: 22 to 34 suite runs per job at the defaults, more rounds for bigger suites.
`max-minutes` caps it. Short per-run settings, as above, buy more rounds in the same time: see [COST.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/COST.md).
To see how small a change your suite can catch on your runner, run it once with `aa: "true"` or
`benchsane calibrate`.

## GitLab, Jenkins and other CI

GitLab (`uvx benchsane init-ci --ci gitlab` prints this):

```yaml
# benchsane: benchmark regression check (rust-libtest) on merge request pipelines.
# Detected from: benches/*.rs use #![feature(test)] (#[bench] on nightly). Evidence: libtest field test (rust-phf fork): https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.0
    inputs:
      tool: cargo
      run: "cargo bench > output.txt"
      output-file-path: "output.txt"
      image: rustlang/rust:nightly   # needs your toolchain and python3 >= 3.10
      setup: "cargo bench --no-run"
```

Anywhere else, run the CLI in the job and treat exit code 3 as a failed check:

```bash
benchsane bench --tool cargo --run "cargo bench > output.txt" --output output.txt \
  --setup "cargo bench --no-run" \
  --base origin/main --fail-on-regression
```

See [CI beyond GitHub](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md) for Jenkins, Forgejo and air-gapped runners.

## Already using github-action-benchmark?

Keep your `tool` and `output-file-path`, move the benchmark command into `run`, and fetch full history:
[Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md).

## Other languages

[Rust (criterion)](rust-criterion.md) · [Go (go test -bench)](go.md) · [Python (pytest-benchmark)](python-pytest-benchmark.md) · [JavaScript and TypeScript (benchmark.js)](javascript-benchmarkjs.md) · [C++ (Google Benchmark)](cpp-google-benchmark.md) · [Java and Kotlin (JMH)](java-jmh.md) · [.NET (BenchmarkDotNet)](dotnet-benchmarkdotnet.md)

[All questions answered in the FAQ](../FAQ.md) · [How verdicts are computed](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md) · [Compared with other tools](https://github.com/RyanJHamby/benchsane/blob/main/docs/COMPARISON.md)

<!-- Generated by scripts/gen_recipes.py from src/benchsane/cisetup.py (the first line must stay the H1: the docs
site takes the page title from it). Edit those, then rerun it. -->
