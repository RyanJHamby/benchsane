# Ingest fixtures

Real outputs from each tool, made on 2026-12-13 in a Linux container, except where noted. Host-identifying metadata (hostname, interpreter paths, boot time, build flags) was removed; nothing else was edited.

| File | Tool | How it was made |
|---|---|---|
| `hyperfine2.json` | hyperfine 2.0.0 | `hyperfine -N --runs 5 --warmup 1 --export-json hyperfine2.json -n noop 'python3 -c pass' 'python3 -c "sum(range(10**5))"'` |
| `hyperfine1.json` | hyperfine 1.19.0 | The same command with hyperfine 1.19.0 (`cargo install hyperfine --version 1.19.0`) |
| `pyperf_suite.json` | pyperf 2.11.0 | `python pyperf_bm_suite.py.txt --fast -q -o pyperf_suite.json` (two `Runner.timeit` benchmarks) |
| `pyperf_timeit.json` | pyperf 2.11.0 | `python -m pyperf timeit -q --fast -o pyperf_timeit.json "sum(range(1000))"` |
| `junit_pytest.xml` | pytest 9 `--junitxml` | `pytest --junitxml=junit_pytest.xml junit_test_j.py.txt` (renamed to `test_j.py` to run): two passing tests, one in a class, one failing, one skipped |
| `bencher_bmf.json` | Bencher Metric Format | The multi-measure example from Bencher's BMF reference (https://bencher.dev/docs/reference/bencher-metric-format/) |
| `results.csv` | benchsane `csv` | Hand-written to exercise the optional columns, a quoted thousands separator and a repeated name |
