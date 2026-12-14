---
name: benchsane
description: Use when adding benchmark or performance regression checks to CI (GitHub Actions, GitLab, Jenkins), setting up continuous benchmarking or replacing github-action-benchmark; when benchmarking, profiling, or comparing the performance of programs or hardware; or when reviewing or quoting a performance number, so the measurement is sound and the claim is backed by captured evidence.
---

# Benchmark with benchsane

Use the `benchsane` CLI if it's on PATH. Otherwise use `uvx benchsane ...`, or the benchsane MCP tools if connected.

## Add a benchmark regression check to CI

When the user wants PRs checked for performance regressions (continuous benchmarking, "catch slowdowns in CI", replacing github-action-benchmark):

1. Run `benchsane init-ci --list` (or `uvx benchsane init-ci --list`) in the project root. It reads manifests only and names the harness it found: criterion or `#[bench]`, `go test -bench`, pytest-benchmark, benchmark.js, Google Benchmark, JMH or BenchmarkDotNet. With the MCP server, call `ci_recipe` instead.
2. Run `benchsane init-ci --write` to create `.github/workflows/benchsane.yml` (`--ci gitlab` prints a GitLab component include; `--ecosystem NAME` picks one of several harnesses). It never overwrites an existing file without `--force`.
3. Fill in every line it reports as `TODO` (a benchmark binary or target name). Keep the toolchain step the project's other workflows use, and add build dependencies before the benchsane step.
4. If the project already uses github-action-benchmark, keep its `tool` and `output-file-path` and follow docs/MIGRATING.md instead of starting over.
5. Tell the user what the job costs: about 22 to 34 suite runs per PR at the defaults, capped by `max-minutes`. Suggest `aa: "true"` once to see how noisy their suite is on the runner. Don't quote detection rates for their suite; `benchsane calibrate` measures them.
6. Leave `on: pull_request`. Never switch it to `pull_request_target`: the job runs the PR's code.

## Procedure

1. **State the question.** Decision, workload, baseline, and the smallest effect that matters. Copy `benchsane init`'s plan if the project has none.
2. **Get relevant guidance.** `benchsane kb search --tag <language> --tag <os>`, then `benchsane kb show <id>`. Cards marked unverified come from unsourced knowledge: check commands and thresholds before relying on them, especially when stakes are high.
3. **Check the host.** Run `benchsane doctor`. Tell the user about warnings. Never change system settings (governor, turbo, SMT, ASLR, swap) without being asked; suggest the commands and let the user run them.
4. **Pick the harness.** Whole programs: `benchsane ab`. In-process microbenchmarks: the language's harness (`kb search --tag tools --tag <language>`). Load tests: an open-loop generator.
5. **Measure the noise floor.** `benchsane ab -a '<cmd>' --aa --out bench/runs/<date>-aa`.
6. **Compare.** `benchsane ab -a '<base>' -b '<cand>' --out bench/runs/<date>-<name>`. Add `--env-pad` for effects under about 5%.
7. **Find the limiter.** Watch it during a run with vmstat, pidstat, perf or nvidia-smi. A number you can't explain isn't finished.
8. **Report.** Use the generated report: absolute values and ratio, CI, n, host, commit, warnings.

## Before you claim a speedup

Applies to any "faster", "N% less time" or "Nx" in a commit message, PR description, changelog or reply.

1. Measure it first: steps 5 and 6 above, on the base and the changed code. No run, no claim. Describe the change without a speed claim instead. To size the run, do a short A/A of the base (`benchsane ab -a '<cmd>' --aa --runs 30 --out bench/runs/<date>-aa`), then `benchsane plan --from bench/runs/<date>-aa/samples.json --effect <smallest change you'd claim>` and use the blocks it gives.
2. Claim only what the verdict says. `faster` lets you state the measured change with its interval. `no-detectable-difference` or `below-threshold` means you say exactly that, not "slightly faster".
3. Attach the evidence: `benchsane export bench/runs/<date>-<name>/samples.json --to evidence`, and paste the output under the claim. Keep `samples.json` where a reviewer can get it.
4. Say what the benchmark doesn't cover (other inputs, other machines, production load).

When you review someone else's speed claim, run `benchsane evidence verify <file with the PR text> --samples <samples.json>` (or the `verify_evidence` MCP tool). A claim with no block is unverified, not false.

## Rules

- Never state a number that isn't in a captured run. Never estimate a performance figure and present it as measured.
- Name the host on every number. Don't transfer numbers between machines.
- Report "no detectable difference" as that, not as "no difference".
- Don't drop outliers, narrow the sweep, or rerun until favorable. If you rerun, say so and keep the earlier run.
- `ab` executes the given commands, so only pass commands the user wants run. Results may reveal internal hardware and workload details: don't publish them without asking, and use `--redact-commands` when command lines are sensitive.
- If the repo has its own results or journal convention, follow it and keep benchsane's output alongside it rather than bypassing it.
