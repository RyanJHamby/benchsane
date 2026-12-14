# Catch performance regressions in CI: Java and Kotlin (JMH)

**To fail a pull request when a JMH benchmark gets slower, without false alarms from runner noise, run the suite on
the PR and on its base commit in the same CI job, alternating, and judge each benchmark on the paired differences.**
[benchsane](https://github.com/RyanJHamby/benchsane) does that as a GitHub Action, a GitLab CI/CD component and a CLI:
it reads JMH output, gives each benchmark a verdict (slower, faster, or no real change) from an exact sign-test
interval corrected for the size of the suite, and fails the check only on a real slowdown.

Comparing against numbers stored from an earlier job, as threshold alerts do, mixes in the difference between two
runner machines; [the calibration](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/threshold-vs-paired.md) measures how often that fires on
unchanged code.

## Quickest path

In the repository root:

```bash
uvx benchsane init-ci --write    # detects JMH and writes .github/workflows/benchsane.yml
```

It reads manifest files only and prints anything it couldn't infer as `TODO`. Coding agents with the benchsane
[Skill or MCP server](https://github.com/RyanJHamby/benchsane/blob/main/README.md#connect-an-agent) do the same when asked to "add benchmark regression checks to CI".

## The workflow

```yaml
# benchsane: benchmark regression check (java-jmh). Written by `benchsane init-ci` 0.3.0.
# On each PR it runs the suite on the PR's base and head, alternating on one runner, and writes a
# verdict per benchmark (slower, faster, or no real change) to the job summary.
# Detected from: pom.xml references JMH. Evidence: Parser tested on JMH JSON; no field test of this workflow yet.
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
      - uses: actions/setup-java@v6
        with:
          distribution: temurin
          java-version: "21"
      - uses: RyanJHamby/benchsane@v0
        with:
          tool: jmh
          output-file-path: "output.json"
          run: "java -jar target/benchmarks.jar -wi 1 -i 3 -f 1 -rf json -rff output.json"
          setup: "mvn -q -B -DskipTests package"   # runs once in each checkout (base and PR)
          max-minutes: "30"           # stop starting new rounds after this long
          fail-on-regression: "true"  # fail the check when a benchmark got slower
# Note: target/benchmarks.jar is the JMH archetype's name; change it if your build names the jar differently.
```

The job summary gets one row per benchmark: base, PR, change, interval and verdict.

Notes:
- target/benchmarks.jar is the JMH archetype's name; change it if your build names the jar differently.
- Evidence: Parser tested on JMH JSON; no field test of this workflow yet.

## Cost

Each round runs the suite on both commits: 22 to 34 suite runs per job at the defaults, more rounds for bigger suites.
`max-minutes` caps it. Short per-run settings, as above, buy more rounds in the same time: see [COST.md](https://github.com/RyanJHamby/benchsane/blob/main/docs/COST.md).
To see how small a change your suite can catch on your runner, run it once with `aa: "true"` or
`benchsane calibrate`.

## GitLab, Jenkins and other CI

GitLab (`uvx benchsane init-ci --ci gitlab` prints this):

```yaml
# benchsane: benchmark regression check (java-jmh) on merge request pipelines.
# Detected from: pom.xml references JMH. Evidence: Parser tested on JMH JSON; no field test of this workflow yet.
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.0
    inputs:
      tool: jmh
      run: "java -jar target/benchmarks.jar -wi 1 -i 3 -f 1 -rf json -rff output.json"
      output-file-path: "output.json"
      image: maven:3-eclipse-temurin-21   # needs your toolchain and python3 >= 3.10
      setup: "mvn -q -B -DskipTests package"
# Note: target/benchmarks.jar is the JMH archetype's name; change it if your build names the jar differently.
```

Anywhere else, run the CLI in the job and treat exit code 3 as a failed check:

```bash
benchsane bench --tool jmh --run "java -jar target/benchmarks.jar -wi 1 -i 3 -f 1 -rf json -rff output.json" --output output.json \
  --setup "mvn -q -B -DskipTests package" \
  --base origin/main --fail-on-regression
```

See [CI beyond GitHub](https://github.com/RyanJHamby/benchsane/blob/main/docs/CI.md) for Jenkins, Forgejo and air-gapped runners.

## Already using github-action-benchmark?

Keep your `tool` and `output-file-path`, move the benchmark command into `run`, and fetch full history:
[Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md).

## Other languages

[Rust (criterion)](rust-criterion.md) · [Rust (#[bench] on nightly)](rust-libtest.md) · [Go (go test -bench)](go.md) · [Python (pytest-benchmark)](python-pytest-benchmark.md) · [JavaScript and TypeScript (benchmark.js)](javascript-benchmarkjs.md) · [C++ (Google Benchmark)](cpp-google-benchmark.md) · [.NET (BenchmarkDotNet)](dotnet-benchmarkdotnet.md)

[All questions answered in the FAQ](../FAQ.md) · [How verdicts are computed](https://github.com/RyanJHamby/benchsane/blob/main/docs/METHODOLOGY.md) · [Compared with other tools](https://github.com/RyanJHamby/benchsane/blob/main/docs/COMPARISON.md)

<!-- Generated by scripts/gen_recipes.py from src/benchsane/cisetup.py (the first line must stay the H1: the docs
site takes the page title from it). Edit those, then rerun it. -->
