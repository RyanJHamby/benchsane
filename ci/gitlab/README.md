# benchsane for GitLab CI

Benchmark regressions you can trust. On every merge request, this component runs your benchmark suite
on the MR and on its base, alternating on the same runner, and gives each benchmark a verdict from an
exact, distribution-free test corrected for the size of the suite. It fails the job when a benchmark is
slower by more than `min-effect` and passes that test. False alarms are rare, not impossible:
[measured rates](https://github.com/RyanJHamby/benchsane/blob/main/docs/calibration/four-runs.md).

```yaml
include:
  - component: gitlab.com/ryanjhamby/benchsane/benchsane@0.3.2
    inputs:
      tool: go                                   # any --tool name; see the input formats below
      run: go test -bench . -run '^$' > output.txt
      output-file-path: output.txt
      image: golang:1.23                         # your toolchain image, with python3 >= 3.10
```

| Input | Default | Meaning |
|---|---|---|
| `tool` | | Output format of your benchmark (github-action-benchmark names and more: [input formats](https://github.com/RyanJHamby/benchsane/blob/main/docs/INPUT-FORMATS.md)) |
| `run` | | Command that runs the suite and writes `output-file-path` |
| `output-file-path` | | File the command writes, relative to the repository root |
| `image` | `python:3.12` | Job image: your toolchain plus python3 >= 3.10 |
| `setup` | | Command run once per ref before measuring, such as a build |
| `runs` | 10 or more by suite size | Randomized blocks per side |
| `min-effect` | `0.03` | Smallest change that counts |
| `fail-on-regression` | `true` | Fail the job if any benchmark is slower |
| `stage`, `job-name` | `test`, `benchsane` | Where the job goes |
| `install` | shallow clone of the release tag, run with `python3 -m benchsane` (no pip, so PEP 668 images work) | Point at a mirror of the repository, or `pip install --index-url ... benchsane==<version>` |

The report is attached to the job as the `benchsane report` artifact. benchsane is standard-library
Python with no network calls and no telemetry, so it runs on self-managed and air-gapped GitLab.

Source, method and calibration data: https://github.com/RyanJHamby/benchsane
