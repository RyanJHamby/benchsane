# Catch performance regressions in CI: .NET (BenchmarkDotNet)

**To fail a pull request when a BenchmarkDotNet benchmark gets slower, without false alarms from runner noise, run the suite on
the PR and on its base commit in the same CI job, alternating, and judge each benchmark on the paired differences.**
[benchsane](https://github.com/RyanJHamby/benchsane) does that as a GitHub Action, a GitLab CI/CD component and a CLI:
it reads BenchmarkDotNet output, gives each benchmark a verdict (slower, faster, or no real change) from an exact sign-test
interval corrected for the size of the suite, and fails the check only on a real slowdown.

Comparing against numbers stored from an earlier job, as threshold alerts do, mixes in the difference between two
runner machines; [the calibration](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/threshold-vs-paired.md) measures how often that fires on
unchanged code.

## Quickest path

In the repository root:

```bash
uvx benchsane init-ci --write    # detects BenchmarkDotNet and writes .github/workflows/benchsane.yml
```

It reads manifest files only and prints anything it couldn't infer as `TODO`. Coding agents with the benchsane
[Skill or MCP server](https://github.com/RyanJHamby/benchsane/blob/main/README.md#connect-an-agent) do the same when asked to "add benchmark regression checks to CI".

## The workflow

```yaml
# benchsane: benchmark regression check (dotnet-benchmarkdotnet). Written by `benchsane init-ci` 0.3.0.
# On each PR it runs the suite on the PR's base and head, alternating on one runner, and writes a
# verdict per benchmark (slower, faster, or no real change) to the job summary.
# Detected from: a .csproj references BenchmarkDotNet. Evidence: Parser tested on BenchmarkDotNet JSON; no field test of this workflow yet.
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
      - uses: actions/setup-dotnet@v6
        with:
          dotnet-version: "8.0.x"
      - uses: RyanJHamby/benchsane@v0
        with:
          tool: benchmarkdotnet
          output-file-path: "bdn/results/TODO_Namespace.Class-report-full-compressed.json"
          run: "dotnet run -c Release --project Bench/Bench.csproj -- --filter '*' --job short --exporters json --artifacts bdn"
          max-minutes: "30"           # stop starting new rounds after this long
          fail-on-regression: "true"  # fail the check when a benchmark got slower
# Note: BenchmarkDotNet writes one JSON per benchmark class under bdn/results/: point output at one, or filter to one class per job.
```

**Fill in before committing:** `output: bdn/results/TODO_Namespace.Class-report-full-compressed.json`

The job summary gets one row per benchmark: base, PR, change, interval and verdict.

Notes:
- BenchmarkDotNet writes one JSON per benchmark class under bdn/results/: point output at one, or filter to one class per job.
- Evidence: Parser tested on BenchmarkDotNet JSON; no field test of this workflow yet.

## Cost

Each round runs the suite on both commits: 22 to 34 suite runs per job at the defaults, more rounds for bigger suites.
`max-minutes` caps it. Short per-run settings, as above, buy more rounds in the same time: see [COST.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/COST.md).
To see how small a change your suite can catch on your runner, run it once with `aa: "true"` or
`benchsane calibrate`.

## GitLab, Jenkins and other CI

GitLab (`uvx benchsane init-ci --ci gitlab` prints this):

```yaml
# benchsane: benchmark regression check (dotnet-benchmarkdotnet) on merge request pipelines.
# Detected from: a .csproj references BenchmarkDotNet. Evidence: Parser tested on BenchmarkDotNet JSON; no field test of this workflow yet.
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.0
    inputs:
      tool: benchmarkdotnet
      run: "dotnet run -c Release --project Bench/Bench.csproj -- --filter '*' --job short --exporters json --artifacts bdn"
      output-file-path: "bdn/results/TODO_Namespace.Class-report-full-compressed.json"
      image: mcr.microsoft.com/dotnet/sdk:8.0   # needs your toolchain and python3 >= 3.10
# Note: BenchmarkDotNet writes one JSON per benchmark class under bdn/results/: point output at one, or filter to one class per job.
```

Anywhere else, run the CLI in the job and treat exit code 3 as a failed check:

```bash
benchsane bench --tool benchmarkdotnet --run "dotnet run -c Release --project Bench/Bench.csproj -- --filter '*' --job short --exporters json --artifacts bdn" --output bdn/results/TODO_Namespace.Class-report-full-compressed.json \
  --base origin/main --fail-on-regression
```

See [CI beyond GitHub](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md) for Jenkins, Forgejo and air-gapped runners.

## Already using github-action-benchmark?

Keep your `tool` and `output-file-path`, move the benchmark command into `run`, and fetch full history:
[Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md).

## Other languages

[Rust (criterion)](rust-criterion.md) · [Rust (#[bench] on nightly)](rust-libtest.md) · [Go (go test -bench)](go.md) · [Python (pytest-benchmark)](python-pytest-benchmark.md) · [JavaScript and TypeScript (benchmark.js)](javascript-benchmarkjs.md) · [C++ (Google Benchmark)](cpp-google-benchmark.md) · [Java and Kotlin (JMH)](java-jmh.md)

[All questions answered in the FAQ](../FAQ.md) · [How verdicts are computed](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md) · [Compared with other tools](https://github.com/RyanJHamby/benchsane/blob/main/docs/COMPARISON.md)

<!-- Generated by scripts/gen_recipes.py from src/benchsane/cisetup.py (the first line must stay the H1: the docs
site takes the page title from it). Edit those, then rerun it. -->
