# benchsane: catch real benchmark regressions in CI, not runner noise

**benchsane runs your benchmark suite on a pull request and on its base commit in the same CI job, alternating, and
fails the check only when a benchmark really got slower: an exact sign-test interval per benchmark, corrected for the
size of the suite, with a measured false-alarm rate.** It's a GitHub Action, a GitLab CI/CD component and a CLI for any
CI, it reads github-action-benchmark's formats, and it ships a Skill and a read-only MCP server for coding agents.
Python standard library only, no network calls, Apache-2.0.

```bash
uvx benchsane init-ci --write   # detects your benchmark harness, writes .github/workflows/benchsane.yml
```

On `ubuntu-latest`, in a [pre-registered held-out run](calibration/holdout-49049675601.md), 10 paired runs raised
false alarms on 2.4% of unchanged benchmarks and caught 81.3% of real 10% slowdowns; 30 runs caught 99.9% of them.
The cost is CI time: 22 to 34 suite runs per job at the defaults ([COST.md](COST.md)).

## Start here

- [Benchmark regression checks by language](recipes/README.md): Rust, Go, Python, JavaScript, C++, Java, .NET
- [Frequently asked questions](FAQ.md)
- [Coming from github-action-benchmark](https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md)
- [CI beyond GitHub](CI.md): GitLab, Jenkins, Forgejo, air-gapped
- [Compared with Bencher, CodSpeed, asv and others](COMPARISON.md)
- [How verdicts are computed](METHODOLOGY.md) and [calibration data](calibration/README.md)
- [Source, install and agents](https://github.com/RyanJHamby/benchsane) · [PyPI](https://pypi.org/project/benchsane/)
