# Input formats

`bench --tool NAME` (Action input `tool`, GitLab input `tool`) names the format of the file your benchmark command writes. benchsane reads one number per benchmark from each run of the suite, then pairs the base and PR runs. The first twelve names are github-action-benchmark's own `tool` values, so a workflow can switch without changing them. The rest go beyond it.

Each format is tested against real output: github-action-benchmark's own fixture files (`tests/data/github-action-benchmark/`), checked against that project's snapshot, and files made with each tool (`tests/data/ingest/`, with the commands that made them).

| `--tool` | Produce it with | Value read per benchmark | Better |
|---|---|---|---|
| `cargo` | `cargo bench` (libtest), or criterion with `cargo bench --bench NAME -- --output-format bencher` | `ns/iter` (or the unit printed) | Lower; higher for throughput units ending `/s` |
| `go` | `go test -bench . -run '^$'` | First value/unit pair, normally `ns/op`. `-count N` repeats become their median | Lower; higher for units ending `/s` |
| `benchmarkjs` | benchmark.js console output | `ops/sec` | Higher |
| `pytest` | `pytest --benchmark-json out.json` | Median seconds per round (github-action-benchmark reads ops/sec, a mean) | Lower |
| `googlecpp` | `--benchmark_format=json --benchmark_out=out.json` | `real_time` per repetition, or each run's median aggregate under `--benchmark_report_aggregates_only` | Lower |
| `catch2` | Catch2 v2 or v3 console reporter | Mean | Lower |
| `julia` | `BenchmarkTools.save("out.json", median(run(suite)))` | `time` in ns, groups joined with `/` | Lower |
| `jmh` | `java -jar benchmarks.jar -rf json -rff out.json` | `primaryMetric.score`; `@Param` values are appended to the name the way github-action-benchmark writes them | Higher for throughput units (`ops/…`), lower otherwise. github-action-benchmark treats all JMH results as lower-is-better |
| `benchmarkdotnet` | `--exporters json` (or `JsonExporter`) | `Statistics.Median` in ns (github-action-benchmark reads the mean) | Lower |
| `benchmarkluau` | Luau's `bench.py` output (`SUCCESS: name : 15.041ms +/- …`) | The time and its unit | Lower |
| `customSmallerIsBetter` | A JSON array of `{"name", "unit", "value"}` | `value` | Lower |
| `customBiggerIsBetter` | The same | `value` | Higher |
| `hyperfine` | `hyperfine --export-json out.json 'cmd' …` (1.x and 2.x files) | Median wall time in seconds over that hyperfine run. The name is `--command-name` if given, else the command | Lower |
| `pyperf` | Any pyperf `-o out.json` (`Runner` scripts, `python -m pyperf timeit`) | Median of every value in every run, in the benchmark's unit (seconds unless pyperf says otherwise) | Lower |
| `bmf` | Bencher Metric Format JSON, as Bencher's adapters and `benchsane export --to bmf` write | Each measure's `value`. A benchmark with several measures becomes `name - measure` | Higher for `throughput`, lower for `latency`, `build-time`, `file-size` and any other measure |
| `junit` | JUnit XML: `pytest --junitxml`, Maven Surefire, Gradle, `go-junit-report`, `jest-junit`, `ctest --output-junit` | Each passing test case's `time` in seconds, named `classname::name`. Failed, errored and skipped cases are left out | Lower |
| `csv` | Any CSV with a header row with `name` and `value` columns. Optional `unit` (default `s`) and `direction` (`smaller` or `bigger`, default `smaller`); other columns are ignored | `value` (thousands separators allowed). A name on several rows becomes their median | Set by `direction` |

## Things to know

- **One run of your command is one sample.** Tools that repeat internally (hyperfine, pyperf, JMH, BenchmarkDotNet, Google Benchmark) report a summary of their own repeats, and benchsane pairs those summaries across base and PR runs. Short internal settings buy more paired runs in the same CI time, and paired runs are what catch small changes. See [COST.md](COST.md).
- **JUnit times are coarse.** Many reporters, pytest and Maven Surefire included, round to milliseconds, so a test that takes under about 50 ms reads as a handful of values, or as 0. A zero can't form a ratio, so such tests are listed under "Not compared" instead of judged. Use `junit` for slow tests, such as integration tests and end-to-end flows, not for microbenchmarks.
- **Names must be stable.** A benchmark that is named differently on base and PR, or that appears in only some runs, can't be paired. `bench` lists it in `bench.json` `coverage` and in the summary instead of dropping it.
- **Go's extra metrics** (`B/op`, `allocs/op`, `MB/s`, custom `b.ReportMetric` values) aren't read yet; only the first pair, normally `ns/op`, is. Newer github-action-benchmark versions record each one as its own benchmark.
- An unknown `--tool` name, output with no benchmarks, or output in the wrong shape stops with a one-line error that names the format expected.
