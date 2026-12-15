# benchsane in any CI: GitHub, GitLab, Jenkins, Forgejo, Gitea, air-gapped

Every integration runs the same command. It checks out the base and the PR in temporary worktrees,
runs your suite on both in random alternating order on the same machine, and writes a verdict per benchmark:

```bash
benchsane bench --tool go --run "go test -bench . -run '^$' > output.txt" --output output.txt \
  --base <base commit> --head HEAD --out benchsane-run --fail-on-regression
```

- Needs `git` with enough history to reach the base commit (`fetch-depth: 0`, `GIT_DEPTH: 0`), and Python 3.10+.
- Writes `benchsane-run/summary.md` (a Markdown table to post or archive) and `benchsane-run/bench.json` (every raw value, the seed and the design).
- Exit codes: 0 no regression, 3 a benchmark got slower and `--fail-on-regression` was set, 5 parity wasn't shown with `--margin` and `--fail-unless-parity`, 2 a usage error.
- To cap CI time, give a budget instead of a run count: `--budget-minutes 10`. Short per-run benchmark settings buy more runs in it; see [COST.md](COST.md).
- `--tool` takes every github-action-benchmark name (`cargo`, `go`, `benchmarkjs`, `pytest`, `googlecpp`, `catch2`, `julia`, `jmh`, `benchmarkdotnet`, `benchmarkluau`, `customSmallerIsBetter`, `customBiggerIsBetter`) plus `hyperfine`, `pyperf`, `bmf` (Bencher Metric Format), `junit` and `csv`. [INPUT-FORMATS.md](INPUT-FORMATS.md) says what each reads.
- No network access, no telemetry, standard library only. On an air-gapped network, install the wheel from your internal index or copy it in: `pip install benchsane-0.3.0-py3-none-any.whl`.

## GitHub Actions

Use the Action. See the [README](../README.md#in-ci) and [MIGRATING.md](MIGRATING.md).

To record every merge to `main` in the [regression ledger](LEDGER.md) and check the drift at release time, use [action/ledger.workflow.yml](action/ledger.workflow.yml).

PR comments: `mode: comment` keeps one comment on the PR, posted from a second job that runs no PR code. See [MIGRATING.md](MIGRATING.md#pr-comments).

## GitLab CI (GitLab.com and self-managed)

As a CI/CD component:

```yaml
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.0
    inputs:
      tool: go
      run: go test -bench . -run '^$' > output.txt
      output-file-path: output.txt
      image: golang:1.23        # any image with your toolchain and python3 >= 3.10
```

It runs on merge request pipelines, compares against the merge request's diff base, fails on regressions by default, and keeps the report as an artifact. On self-managed GitLab without access to GitLab.com, copy [`ci/gitlab/templates/benchsane.yml`](../ci/gitlab/templates/benchsane.yml) into a component project on your instance, or include it with `include: local:`. Inputs: `tool`, `run`, `output-file-path`, `image`, `setup`, `runs`, `min-effect`, `fail-on-regression`, `stage`, `job-name`, `install`.

## Jenkins

[`ci/jenkins/Jenkinsfile`](../ci/jenkins/Jenkinsfile) is a multibranch pipeline stage that runs on change requests, compares against the merge base with `CHANGE_TARGET`, and archives the report. Give it a dedicated agent: a quiet machine can detect smaller changes. `benchsane calibrate` tells you how small.

## Forgejo and Gitea Actions

[`ci/forgejo/benchsane.yml`](../ci/forgejo/benchsane.yml) calls the CLI directly, so it doesn't depend on GitHub-only runner features.

## Anything else (Buildkite, CircleCI, Azure Pipelines, TeamCity, Drone, a cron job)

Run the command above with the PR's base commit as `--base`. Treat exit code 3 as a failed check, and publish `summary.md` wherever your CI shows reports.

## How small a change can this runner catch?

```bash
benchsane calibrate --tool go --run "go test -bench . -run '^$' > output.txt" --output output.txt
```

It runs your suite against itself and reports, per benchmark, the smallest change a normal run would catch 80% of the time. Run it once on each runner type you use.
