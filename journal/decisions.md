# benchsane: engineering journal

Dated notes on what was tried, what happened, and why each call was made, including dead ends.
Entry format matches `pow log` (`## date (at sha)`). Lives outside docs/ on purpose: docs/ ships in the sdist.

## 2026-11-08 12:20 EST (at a6ceb90)

Dropped spec ab-maxrss-units. Observed on macOS 26.6.2 arm64 (one-off script, not a pow run capture): a child allocating ~200 MB reports ru_maxrss in bytes, so _maxrss_bytes is already correct on Darwin and a test would pass today. Updated the memory.measure card instead. Linux KiB unit still unchecked on real Linux.

## 2026-11-08 12:20 EST (at a6ceb90)

Decision: acceptance commands must be 'uv run --extra dev pytest ...' (plus '--extra mcp' for MCP tests). Plain 'uv run pytest' does not install the dev extra and fails at import, so the spec template example is wrong for this repo.

## 2026-11-08 12:20 EST (at a6ceb90)

Decision (Ryan): MCP compare is scoped by directory: realpath inside the server cwd or BENCHSANE_ALLOWED_DIRS, else refused before any file is opened. CLI unchanged. Found that MCP SDK 2.x masks tool errors as 'Error executing tool compare' (1.x may echo file-derived text) and the server stderr log can contain file-derived strings; left as a follow-up. Specs drafted: ab-platform-guard, ab-restore-affinity, mcp-compare-read-scope (tests xfail strict until agent PRs).

## 2026-11-08 12:20 EST (at a6ceb90)

Did not run pow init: it would write .github/, AGENTS.md, CLAUDE.md (protected by the autopilot constitution) and append to README.md (published README must not mention pow). pow log hardcodes docs/journal.md, which ships in the sdist, so this journal lives in journal/ and entries are appended by hand in the same format. pow check will not see it.

## 2026-11-08 12:30 EST (at a6ceb90)

Found by a planted-value check (not a pow run capture): capture() records RUSTFLAGS/CFLAGS/CXXFLAGS/LDFLAGS/JAVA_TOOL_OPTIONS verbatim, so paths and -Dpassword=... leak despite the 'no env values' docstring. Decision (Ryan): hash+length by default, include_flag_values=True to opt in. Spec privacy-env-hash-default drafted (tier 3); CLI flag and os.cmdline/doctor-details leaks are follow-ups.

## 2026-11-08 12:54 EST (at b79a92c)

PRs #5-#9 merged, main CI green on the last merge. Filed issues #10-#13 (one per spec) by hand after the auto-mode classifier blocked gh issue create from my session; created the four spec:* labels. Specs set to ready. No agent-ready labels yet; issue #4 (charter) still needs Ryan.

## 2026-11-08 13:34 EST (at 8c13a3b)

First agent run (issue #10, Sonnet medium) ended with 5 turns, ~9s, ~$0.06, no commits and no error; the empty branch was auto-deleted. Output is hidden unless AUTOPILOT_DEBUG=true, and the empty run used tier B's 1/day cap, so the debug rerun was gated. Did #10 by hand (PR #15, merged, main CI green incl. Linux and 3.10 cells). Cause of the silent exit is still unknown. #11 waits for the cap reset; set AUTOPILOT_DEBUG=true before it runs.

## 2026-11-08 14:03 EST (at a262ab6)

test_detects_injected_slowdown failed twice in CI on macOS cells (3.10 and 3.13) at 20ms vs 120ms, 12 runs: 'no-detectable-difference' where 'slower' was expected. Local: 0/25 failures on this idle Mac (one-off loop, not a pow run capture). Reading of stats.ratio_ci: the paired CI is a bootstrap of the median of 12 log-ratios, so about 3 inverted pairs flip the verdict. A model with synthetic stalls (not a runner measurement) put 20v120ms/12 runs at 4-11% failure for stall chance 20-30% per run, versus ~0-0.7% at 20v250ms/12 and ~0% at 24 runs. Changed the test to 20v250ms with 24 runs (about 8s locally). Not verified on the CI runner; judge by CI history. Whether ratio_ci should be more stall-robust is an open design question for M1/M4, not decided.

## 2026-11-08 14:40 EST (at 6434bfc)

Agent runs on #10 and #11 both stopped after 5 turns (~$0.06): with AUTOPILOT_DEBUG on, the #11 transcript shows every Bash call failing with 'Sandbox is required but failed to initialize: socat not installed'; the agent read the constitution and implementer.md, refused to bypass the sandbox, and reported it. #10 had the same shape but hidden output, so same cause is inferred. The kit's current exec workflow installs bubblewrap/socat/ripgrep and does uv sync; this repo's copy-mode agent-exec.yml predates that (123 lines differ), and ap upgrade refuses copy-mode repos. ap init (central mode) dry-run would rewrite 8 workflows and remove the 4 local .autopilot/*.py scripts, but refuses because the kit's personal-material check matches the file name journal.md (decisions.md passes). Renamed to decisions.md. Also found: gate.py imports a charter module copy-mode repos lack once weekly_lines_budget is set (disabled in PR #19).

## 2026-11-09 11:24 EST (at d5723b2)

Autopilot converted to central mode. PR #23 pinned the kit to RyanJHamby/autopilot, which has no callable reusable workflows, so the callers failed at startup; PR #24 repinned to the published RyanJHamby/autopilot-kit. Before that, allow_new_dependencies: false made guard.py import a charter module this copy-mode repo lacked and crash on every agent/* PR (disabled in #22). The ruleset requires `guard / guard`, which only central mode produces, and code-owner review on every path; PRs authored under Ryan's token need --admin, PRs authored by the Actions agent can be approved by him.

First agent-built PRs, figures read from the exec run logs (single runs, not a baseline): #11 -> PR #25, total_cost_usd 0.142, 14 turns, 68 s; #13 -> PR #28, total_cost_usd 0.220, 24 turns, 109 s. Both merged after review with guard and the 10-cell matrix green; acceptance commands re-run on main (15 and 18 passed).

Privacy note for #13: free-form flag vars are stored as the first 12 hex characters of a SHA-256 plus length. That hides the value from a reader but is not strong redaction: short or low-entropy flags can be guessed and checked against the hash. The agent also dropped "Picked up " lines from tool version output, since a JVM echoes JAVA_TOOL_OPTIONS there; seen as a known JVM behaviour, not observed on this machine.

## 2026-12-10 01:30 UTC (at c8f2977)

Started the speed-claim-verifier track (plan: calibration gate first, then evidence blocks, agent self-check, PR Action, public index). Built `benchsane calibrate` (PR #51) and draft evidence blocks (PR #52). Written by Claude in a cloud session; Ryan hasn't reviewed either yet.

Pilot (one run in the Claude cloud VM, 4 vCPU, not a GitHub runner, raw data not committed): the first attempt sized a 50 ms target to about 300 ms because a 200k-iteration probe barely outlasted ~20 ms of interpreter startup while tests ran alongside. Fixed by growing the probe until the loop is at least half the target. Second pilot, 10 trials x 20 blocks, 30 ms target: per-arm CV was about 22%, so even a 20% nominal (about 10% effective) planted slowdown was detected in only 1 of 10 trials. Reading: that VM is far too noisy to referee claims, which is exactly what calibration is for; it says nothing yet about GitHub runners. Next: Ryan copies docs/calibration/calibrate.workflow.yml into .github/workflows and runs it; decide the statistic only after those data.

## 2026-12-11 05:15 UTC (at main)

First calibration on GitHub-hosted runners: Actions run 48699042389, 10 shards x 100 trials per kind, 30 blocks, 100 ms Python-loop target, planted 1/2/5/10%. Counts below were pooled from each job's printed report (job logs), because this session's network blocks the artifact host; raw calibration.json files are in the run's artifacts. macOS: 9 of 10 shards had finished.

At n=30, A/A false positives at the 99% level: ubuntu-latest 11/1000 (1.1%), ubuntu-24.04-arm 15/1000 (1.5%), macos-latest 15/900 (1.7%). At 95%: 6.4%, 5.6%, 6.7%, all above the nominal 5%, so the percentile bootstrap of the median of paired log-ratios runs slightly narrow, as suspected on 2026-11-08. Planted 5% detected at 95%: 89.0%, 93.5%, 46.7%; at 99%: 74.8%, 83.4%, 27.8%. ubuntu-latest drew five different CPU models across shards; macOS drew virtual M1 and M2 Pro.

Gate reading: neither runner type meets "FPR at 99% <= 1%"; Linux meets "5% detected >= 80% at n=30" at the 95% level; macOS fails both. Decision pending Ryan: try a more conservative interval and re-score the same raw data before any claim verdicts ship, and restrict claim verdicts to Linux runners for now.

## 2026-12-11 14:15 UTC (at 2de3e33)

Ryan allowed the artifact host and the raw files from run 48699042389 downloaded: 29 of 30 shards (macos-latest shard 5 has no artifact). Re-scoring the pooled raw trials with the current percentile bootstrap gives A/A false positives at 99% of 1.3% (ubuntu-latest), 1.4% (arm) and 1.8% (macOS), close to the log-derived 1.1/1.5/1.7%; the small shifts come from bootstrap seeds, which restart in each shard but not in a pooled re-score.

Tried an exact sign-test interval for the median paired log-ratio (order statistics, no bootstrap, coverage at least the nominal level for independent pairs) on the same raw data, n=30. A/A false positives at 99%: ubuntu-latest 1/1000 (0.1%), ubuntu-24.04-arm 5/1000 (0.5%), macos-latest 6/900 (0.7%); at 95%: 4.7%, 3.8%, 4.9%, so it no longer runs narrow. Planted 5% (about 4.5% effective) detected at 95%: 85.6%, 90.1%, 39.9%; at 99%: 60.9%, 72.6%, 16.7%. Minimum detectable effect at 80% power, 95% level: 4.3%, 4.1%, 7.4%.

Gate reading with the sign interval: both Linux runner types meet "FPR at 99% <= 1%" (Wilson upper bounds 0.6% and 1.2%; arm's bound straddles the gate) and "planted 5% detected >= 80% at n=30" at the 95% level. macOS still fails power. The price is power at 99%, so the plan's split fits: claim support ("faster", "slower") at 95%, the accusing verdicts ("not-supported", "contradicted") at 99%.

Added the sign interval as an opt-in method (calibrate --ci-method sign, ratio_ci method="sign"); ab and evidence blocks still use the bootstrap. Proposed next: make sign the default for ab's paired comparison and record the method in evidence blocks, Linux-only claim verdicts, then claims.py. Not decided yet; Ryan to review.

## 2026-12-11 15:00 UTC (stacked on agent/sign-interval)

Ryan set a launch date of Dec 28; the dated plan is in the plan doc. First item: `ab` now defaults to the sign-test interval, based on the pooled re-score above. I kept the bootstrap for unpaired `compare`, because the sign test needs pairs. Below 6 blocks a 95% sign interval doesn't exist, so `ab` reports the min-to-max range with its real coverage (87.5% at 4 blocks) and a warning, rather than an infinite interval that JSON can't hold. Evidence blocks already carried `ci.method`; verify now recomputes with whichever method the block names. The Linux-only rule for claim verdicts goes into `benchsane check`, which doesn't exist yet.

## 2026-12-11 15:45 UTC (stacked on agent/sign-default)

Built `benchsane plan`: resample measured A/A paired log-ratios, add the target effect, apply the sign interval, count slower calls. Before trusting it, I checked it against the planted trials of run 48699042389 at n=30, using each runner's measured effective effect. When each A/A trial was centred on its own median first, simulated power came out 3-7 points too high (ubuntu-latest 88.6% vs 85.6% measured, arm 94.0% vs 90.1%, macOS 43.6% vs 39.9%). Pooling and centring once was closer: 87.8%, 92.1% and 40.9%, still 1-2 points high. Resampling within whole trials came out too low (79.7%, 83.6%). I shipped the pooled version. Plans can still be slightly optimistic, so treat the answer as a minimum. Power isn't monotone in n because the sign interval moves in steps, so plan only accepts an n once the next grid point also meets the target. These are single re-analyses of one run, not pow captures, and the scripts weren't committed.

## 2026-12-11 17:00 UTC (stacked on agent/plan)

Claim extraction (`benchsane claims`, `benchsane/claims.py`): rule-based, built to be cautious. A sentence counts only when it says something got faster or slower. A magnitude is kept only when the sentence states one unambiguous value. Ranges, lower bounds ("over 600x"), lists of numbers, and percents on unnamed metrics all give a direction with no magnitude.

Corpus: 320 sentences from public PR bodies found through GitHub search (see tests/data/README.md). I labelled them, and Ryan should spot-check them. I tuned on rows 0-199 (dev). Rows 200-319 (test) were labelled before I ran the extractor on them.

Test-split result, scored once: precision 0.962, recall 0.735, direction correct 25/25, magnitude correct 3/4, plus one magnitude read where the label has none (a sentence giving two run results). That run showed `predict\w*` in the speculation filter matching "predictions". After fixing it: precision 0.964, recall 0.794. Dev after tuning: precision 1.00, recall 0.86.

Most claims in the wild have no single number: 7 of 57 dev claims and 4 of 34 test claims do. So `check` must give direction-only verdicts for most claims and keep "smaller-than-claimed" for the minority. Only 3 dev claims say "slower", so slower-claim recall is barely tested. The pytest floors (dev P>=0.95 R>=0.82, test P>=0.90 R>=0.75) sit just under these numbers to catch regressions.

## 2026-12-11 18:00 UTC (stacked on agent/claims)

`benchsane check` is the core of the launch. It checks out base and head as detached worktrees in a temp dir, runs the same command in each through `ab` (which can now take a cwd per arm), and computes 95% and 99% sign intervals. `judge()` applies the verdict table from the plan doc. One choice the plan left open: `supported` also needs the claimed size to be inside the 99% interval, so a "10x faster" claim backed by a measured 2x reads `smaller-than-claimed`, not `supported`.

Verdicts against a claim are withheld (reported as inconclusive, with the withheld verdict named) unless the host is Linux or a calibration file shows FPR at 99% <= 1%. That follows the Dec 11 gate reading: both Linux runner types pass, macOS doesn't. A direction-only claim can never be `smaller-than-claimed` or `not-supported`, only supported, contradicted or inconclusive. The end-to-end test uses a temp repo whose head sleeps 20 ms against the base's 60 ms. That's a functional test, not a calibration.

## 2026-12-11 18:40 UTC (stacked on agent/check)

Action `mode: claim`. It writes to the job summary and an output file only. It doesn't post comments itself, so the Action never needs a write token. Posting is a documented step the repo owner adds on `pull_request`. The PR body is untrusted, so it goes event JSON -> file -> `benchsane claims`/`check --claim-from`, and never into a shell string. The test puts `$(touch /tmp/pwned)` in a body to check that. Agents can't edit `.github/`, so the example workflow lives in `docs/action/`. Ryan copies it to dogfood. tests/test_action.py runs the step script itself, read out of action.yml, against a temp repo.

## 2026-12-11 19:00 UTC (agent/check)

The end-to-end check test failed on the macOS CI cell: 60 vs 20 ms sleeps at 10 blocks came back `inconclusive`, so at least two pairs had flipped. The sign interval at n=10 needs 9 of 10 pairs in one direction. I widened the gap to 150 vs 10 ms at 12 blocks, rather than loosening the assertion. It fits the calibration reading that macOS runners are noisy.

## 2026-12-12 (agent/bench, on agent/suite-parsers)

`benchsane bench` is the core of the drop-in Action. It reuses `check`'s worktrees (now a context manager) and the suite parsers. It runs each block as base and head in random order, keeps only benchmarks present in every block so pairs stay aligned, and gives each benchmark a sign-test interval and a two-sided sign-test p-value, Holm-corrected across the suite.

The first CLI test failed in an informative way. At 6 runs with 2 benchmarks, nothing could be flagged even for a 2x change, because the smallest possible sign-test p is 2/2^n, so Holm needs 2/2^n * m < alpha. At my planned default of 10 runs, any suite over 25 benchmarks could never flag a regression, which would have made the Action look broken on exactly the large suites it is meant for. So the default run count is now max(10, floor + 4), with floor = min_blocks(m). That gives 11 runs for 2 benchmarks and 15 for 40. The count is picked after the first block, once the suite size is known. A run below the floor says so in the output instead of quietly reporting "no change". The time budget never stops before the floor. A noise-only simulation (40 benchmarks, 5% lognormal noise, 50 suites) flagged at most 5 of 50 suites in the test, as Holm should. That's a unit test, not a calibration on real runners. The real-runner launch numbers are step 5.

## 2026-12-12 (agent/action-bench, on agent/bench)

Action bench mode. The drop-in promise means a github-action-benchmark user changes as little as possible. So `mode` defaults to `auto` and routes on whether `tool` is set, `tool` and `output-file-path` keep their names, and `fail-on-alert` is accepted. The one unavoidable change is that the benchmark command moves into `run`, because benchsane has to run it on both commits. `alert-threshold` doesn't map: it is a noise guard, and noise is handled by pairing, so the closest input is `min-effect`, which is a size floor, not a noise guard. MIGRATING.md says so plainly rather than aliasing it.

No write token, same as claim mode. A PR comment would mean the job running untrusted PR code holds `pull-requests: write`. The safe pattern is a second job that posts an uploaded report, and Ryan hasn't decided on comments yet (pending, ~Dec 16), so the doc describes the pattern and promises a recipe before 0.1.0. The example workflow says `pull_request`, not `pull_request_target`.

## 2026-12-12 (agent/trust-core and agent/methodology)

Ryan raised the bar to "professional grade": something a lab, quant shop or market maker could trust in CI and on-prem. We agreed 0.1.0 ships Dec 28 and the announcement moves to Jan 13. First the trust work that is cheap and checkable.

Typing: `mypy --strict` passes on stats, bench, suites and check. The rest of the package isn't typed yet. I didn't want a big annotation sweep over modules that aren't on the verdict path inside the diff cap.

Property tests: the claims a reviewer would make about the sign interval, written as hypothesis properties. Achieved coverage equals the exact binomial coverage. The interval is the tightest one that meets the level. It is location- and scale-equivariant. It widens with level. Holm is monotone, order-invariant and never worse than Bonferroni. Swapping base and head mirrors the verdict. Units don't matter. An uncalibrated host never accuses. All passed first time, which is reassuring but also means none of them caught a bug yet.

Coverage: 82.6% line+branch for the package (stats 99%, bench 98%, check 98% line). The floor is set at 82, not a round 85, because a gate you have to lower on day one is worse than an honest one.

Offline: every command runs in a child interpreter with socket connect and DNS patched to raise. A static check also confirms that no core module imports a network library.

Exit codes: `bench --fail-on-regression` now returns 3, the same as `compare`, instead of 4 (4 already means "verdict against the claim" in check). That was caught while writing STABILITY.md, which is the point of writing it before the freeze.

The uv.lock refresh for the new dev dependencies is 800 lines on its own, so it is left out of these branches to stay under the guard's size cap.

## 2026-12-12 (agent/suite-calibrate)

"Calibrate your own runner" for suites: `calibrate --tool ...` is `bench --aa` plus a per-benchmark detectable change. The A/A pairs, centred, are the noise model. Each simulated comparison resamples the planned number of blocks, adds an effect, and counts a detection when the sign test passes Holm's first step (p·m < alpha). That is exactly the bar when one benchmark in the suite changed. The same draws are reused across effects, so power is monotone in the effect and bisection works.

A test checks the reported threshold against an independent normal simulation: about 80% detection is expected, and the band allowed is 65–95%. Resampling 40 pairs isn't the true distribution, and with 10–15 A/A pairs it will be rougher still, which the summary says. This is an estimate to guide people, not a calibration in the sense of the Dec 11 runs, which counted false alarms over 1,000 trials.
## 2026-12-12 (PR 67, macOS cell)

`test_check`'s end-to-end test failed on macOS for the second time: at 150 vs 10 ms, the 95% upper bound came out at 0.59 against an assertion of < 0.5. The upper bound at 12 blocks is the third-largest pair ratio, so it takes just three slow head runs (interpreter startup on macOS runners swings by tens of ms) to cross it. That's a real property of a noisy host, not a bug in the interval. I widened the planted gap to 300 vs 10 ms in both this test and the Action test, keeping the assertion as it was.

## 2026-12-12 (agent/launch-numbers)

Launch numbers come from re-analysing run 48699042389, with no new hardware runs. Each calibration shard is a separate job, so a separate VM. That lets the data model what github-action-benchmark users actually do: compare the PR's number with a value stored from another job. The finding is stronger than I expected. Each job sizes its loop to ~100 ms, and on ubuntu-latest the iteration count needed varied 2.34x across ten jobs. So "the same runner" is not the same speed. With nothing changed, a 110% threshold against another job fired 32.6% of the time (arm: 23.3%). The 200% default caught 4.1% of real 10% slowdowns (arm: 0%). Paired, 10 runs: 1.5%/2.0% false alarms and 75.5%/81.0% detection; 30 runs: 100%.

macOS couldn't be put on a per-iteration scale: measured startup was about the same size as the sized loop, so some per-iteration times came out negative. I dropped macOS from the threshold rows rather than invent a correction. The script and its full output are committed. The raw artifacts are not, because of their size, but the run id is public.

## 2026-12-12 (agent/release-0.2.0)

While preparing the release notes I found that a `v0.1.0` tag and GitHub release already exist, from 2026-11-24 (the knowledge base, doctor and ab), and that nothing named benchsane is on PyPI (the API returns 404). Re-pointing a published tag would break anyone who pinned it and undercuts the "signed, reproducible releases" story. So the Dec 28 release is 0.2.0, and the version, server.json, the pins in the docs, SECURITY.md and the release workflow comments are bumped to match. The CHANGELOG's Unreleased entries become the 0.2.0 section (Ryan chose to release on 2026-12-12 and keep the public announcement on Jan 13).

## 2026-12-12 (agent/hermetic-git-tests)

Ryan's run of maintainer-setup.sh hung for over 20 minutes on the local pytest step on his Mac. Cause: the tests build throwaway repos and run `git tag base`, and they inherited his global git config. With tag signing on (and an SSH or 1Password signing agent), git waited on a prompt nobody could see, because the test captures output. I reproduced it here by pointing GIT_CONFIG_GLOBAL at a config with tag.gpgSign and commit.gpgSign set. tests/conftest.py now gives every test an empty global config (and no system config, no terminal prompt, a no-op editor). Under that same hostile config, the full suite passes: 191. The script also shows pytest output now instead of piping it through `tail`, and SKIP_LOCAL_TESTS=1 skips the local run.

## 2026-12-12 (agent/coverage-linux-only)

On Ryan's Mac the suite passed (191) but coverage was 78.4%, against 83% on Linux. Nothing is missing on macOS. doctor.py (33% there) and capture.py read /proc, /sys and Linux tools, so those branches can't run on a Mac. The 82 floor was measured on Linux. The setup script would also have added `--cov` to every CI cell, including macOS, which would have turned CI red. Now the floor applies on Linux only, in CI (`${{ runner.os == 'Linux' && '--cov ...' }}`) and in the local check (`uname -s`). The test run itself is the same everywhere. I didn't lower the floor.

## 2026-12-13 (pre-registration: held-out calibration run)

The rates the README quotes come from run 48699042389, the same data the sign test was chosen on. Before Dec 19 they get a held-out check. This entry is committed and pushed before the run is dispatched, so its timestamp shows the plan was fixed first.

- **Code:** the calibrate workflow (`.github/workflows/calibrate.yml`) on `main` at 169c5f9, dispatched once with the default `trials: 100`: 3 runner labels (ubuntu-latest, ubuntu-24.04-arm, macos-latest) × 10 shards, 100 A/A trials and 100 trials per planted effect (1, 2, 5, 10%) per shard, 30 interleaved base/head runs per trial. Raw data collection (`calibrate.run_trial`) is unchanged since 48699042389.
- **Analysis, frozen:** `scripts/threshold_vs_paired.py` as it is at 169c5f9, unmodified, run on the downloaded artifacts: exact two-sided sign test at alpha 0.05 on the first 10 and all 30 pairs, and the threshold rows exactly as published. No reruns, and no shards dropped except ones with no artifact, which are reported.
- **Intervals:** each rate gets a two-sided 95% Clopper-Pearson interval.
- **Pass bars:** (1) on both Linux labels, the upper bound of the paired 10-run false-alarm rate is at most 5%; (2) each published Linux number (false alarms 1.5% / 2.0%; 10% slowdowns caught at 10 runs 75.5% / 81.0%; 5% slowdowns caught at 10 runs 28.2% on ubuntu-latest; 30 runs 100% and 85.6%; threshold rows 32.6% / 23.3% at 110%, 2.2% / 0.0% and 4.1% / 0.0% at 200%) lies inside the held-out interval.
- **If a bar fails:** the docs quote the held-out value with its interval, the old number is labelled exploratory, and the miss is recorded here. If bar 1 fails, launch copy stops claiming a 5% false-alarm rate until the cause is understood.
- macOS stays out of the threshold rows, as published.
- **Correction, 2026-12-13 01:13 UTC (after dispatch):** `main` moved to 0c9e2be (PR 93) between writing this and dispatching, so run [49049675601](https://github.com/RyanJHamby/benchsane/actions/runs/49049675601) (dispatched 01:10:44 UTC, 11 s after this entry was pushed) ran at 0c9e2be. The only differences from 169c5f9 in code that the run or the analysis uses: `ab._run_once` gained a timeout and clearer start-up errors (off when no timeout is given, which is how `calibrate` calls it) and `bench.py` gained timeouts, even default round counts and unit formatting. `sign_p`, `calibrate.py`, the workflow and `scripts/threshold_vs_paired.py` are unchanged. The analysis and pass bars above stand as written.

## 2026-12-13 (agent/numbers-registry)

The METHODOLOGY table had no committed script. `scripts/methodology_table.py` pools each runner label's shards from run 48699042389 and scores them with `calibrate.score` (exact sign interval, 30 blocks, levels 95% and 99%). Its output matched the published table to the last digit (0.1/0.5/0.7% false alarms, 85.6/90.1/39.9% power, 4.3/4.1/7.4% detectable), so the table is now that output verbatim, with the effective planted effect added (4.5% on ubuntu-latest, which is why the old label said ~4.5%). `scripts/reproduce.sh` with no arguments downloaded the 29 artifacts, matched the dataset digest bd7c90c9…65e0, and reproduced all 23 registered numbers and the recorded threshold-vs-paired output.

## 2026-12-13 (amendment to the held-out pre-registration, before any held-out data was downloaded)

Committed while run 49049675601 is still running and before any of its artifacts were downloaded or looked at.

- **Secondary analyses added:** Wilcoxon signed-rank and a one-sample t-test on the paired log-ratios, and Mann-Whitney U on the unpaired samples, scored by `scripts/method_comparison.py` exactly as committed in 5d9b4ab (PR 99). They get the same pass bars as the primary analysis: on both Linux labels, the 10-run false-alarm rate's Clopper-Pearson 95% upper bound is at most 5%. Their power at 10 runs on 5% and 10% slowdowns is reported with intervals next to the sign test's. These analyses don't change the method the held-out run tests: the sign test stays primary.
- **Why:** run 48699042389 showed these tests with more power at 10 runs (ubuntu-latest, 5% slowdowns: 45–53% vs 28.2%) and false alarms within 5%. That came from the same data that picked the sign test, so only held-out data can confirm it.
- **Blind scoring:** the primary analysis is also run through `scripts/blind_score.py` (this commit): trials are shuffled under random ids with runner and kind removed, called, and only then joined to the key. On run 48699042389 it reproduced every published sign-test rate exactly. The frozen `scripts/threshold_vs_paired.py` still produces the threshold rows; those compare values from different jobs, so they get no exact interval and are compared by value, reported as such.

## 2026-12-13 (held-out result, run 49049675601)

Scored at 04:15 UTC, as pre-registered and amended. The full scorecard and raw outputs are in docs/calibration/holdout-49049675601.md.

- **Bar 1 passed.** The paired 10-run false-alarm upper bound is 3.6% on ubuntu-latest and 2.5% on arm. The 5% false-alarm claim stands.
- **Bar 2 failed on ubuntu-latest, 4 of 7 numbers.** Three published detection rates were too low: 28.2% → 37.8% [34.8, 40.9] for 5% at 10 runs, 75.5% → 81.3% for 10% at 10 runs, and 85.6% → 91.4% for 5% at 30 runs. The published false-alarm rate of 1.5% sits just below the held-out interval [1.54, 3.6]. All arm numbers are inside. Following the plan, the docs will quote the held-out values with intervals and label the run-48699042389 values exploratory. That edit waits for the open docs PRs (96, 98, 99) so it doesn't conflict with them.
- **Threshold rows, by value:** 110% against another job's value fired 20.5% / 26.7% (published 32.6% / 23.3%). The 200% default caught 1.0% / 0.0% of 10% slowdowns. The direction is the same, and the size depends on the run.
- **Secondary methods fail bar 1 on ubuntu-latest** (Wilcoxon 5.4%, t 5.5%, Mann-Whitney 5.1%, bootstrap 6.5%; each upper bound is above 5%). The sign test stays the default on held-out evidence, not only on priors.
- **Correction before scoring:** blind_score.py's Clopper-Pearson continued fraction had swapped odd and even terms, which made intervals about 0.04 points too narrow at n = 1000. It is replaced by exact binomial tails, with a test against scipy values. The calls are unchanged. The bug was found because its intervals disagreed with method_comparison.py's scipy ones on the same counts.

## 2026-12-13 (launch numbers move to the held-out run)

As the pre-registration required after bar 2 missed, the README, llms.txt and COMPARISON now quote the held-out run with intervals, and the exploratory values are labelled as such. The red-team thread suggested showing both runs side by side instead of only replacing them: the threshold rows moved a lot (110%: 32.6% to 20.5%) while the job-to-job speed spread fell from 2.34x to 1.81x. That movement is the argument for pairing, so hiding it would be the wrong call. numbers.json now registers both runs (keys prefixed `exploratory_` and `holdout_`), each run says where its script outputs are recorded, and reproduce.sh checks each run and that every recorded output is verbatim. That stricter check found the METHODOLOGY table's rows in a different order from the script's output (a merge had reordered them). The rows now follow the script.

## 2026-12-13 (agent/parity-verdict: parity and time budget, and what the held-out data says about power)

Re-scored held-out run 49049675601 (digest 77ea7fe7…e015a) to find where benchsane's value is limited. Exploratory, on data already used for the held-out check; nothing here changes a published number or the default method.

- **Per-pair noise is the binding limit, not the test.** On GitHub's Linux runners a paired run differs by a median 3.7% with no change (macOS 6.3%). At matched false-alarm rates, Wilcoxon, a sign-flip permutation test on the mean, and a 20% trimmed mean caught 39.8–42.9% of 5% slowdowns at 10 runs against the sign test's 37.8%. Their larger advantage at nominal 5% comes from using the alpha the sign test leaves unused at small n (its exact size at 10 pairs is 2.15%). Min-of-2 or min-of-3 per block at the same total runs changed 5% detection by -5 to +4 points on Linux (and cost up to 10 on macOS).
- **Sequential stopping doesn't cut cost here.** Looks at 10/20/30 runs with a weighted Bonferroni split (0.2/0.3/0.5) reached 84% power on 5% slowdowns on ubuntu-latest at 23 runs on average, but unchanged benchmarks, the common case, ran to 30, more than today's 10. Equivalence stopping at ±2% almost never fired. Not built.
- **More runs per CI minute is the lever.** 10 → 30 runs takes 5% detection from 37.8% to 91.4%. Short per-run settings make runs cheaper: on a Go suite in a 4-vCPU cloud container, -benchtime=50ms was about as quiet per pair as 1 s, and 104 runs at 50 ms took 90 s against 105 s for 12 default runs, with 1.6–2.2x narrower intervals. Built `--budget-minutes` and docs/COST.md.
- **Parity:** the textbook TOST (90% interval) called a true change of exactly the margin "within" 5.1–5.7% of the time at 30 runs (exact size 4.9%). Switched to the 95% interval before opening the PR: boundary error at most 2.3% in every cell. `scripts/parity_rates.py` checks it and exits 1 over 5%.

## 2026-12-14 (pre-registration: the regression ledger's cumulative-drift test)

Committed before the calibration run that checks it is dispatched. Exploratory work on held-out run 49049675601 picked this method, so that run can't confirm it; a fresh run does.

- **Method, frozen:** `src/benchsane/ledger.py` and `scripts/ledger_check.py` as committed in this change. Per merged change and benchmark: d = median paired log-ratio (positive = worse), s = standard deviation of 2000 bootstrap medians (seed 1). Over K changes: D = sum d, S = sqrt(sum s^2). Slower when the one-sided normal test of D <= 0 rejects at alpha 0.05; over budget B when the one-sided test of D <= log(1 + B) rejects at 0.05.
- **One look:** the gate is a single check per release, not a check after every merge. On the exploratory data, checking after every merge raised false alarms over 50 merges to 21.2%, so continuous monitoring is out of scope until it has an anytime-valid design of its own.
- **Data:** a fresh dispatch of the calibrate workflow on `main` with the default `trials: 100` (3 runner labels × 10 shards; 100 A/A trials and 100 per planted effect per shard; 30 paired runs per trial). Each trial stands in for one merged change.
- **Scoring:** `python3 scripts/ledger_check.py DIR` on the unpacked artifacts, unmodified; n in {10, 16, 30}, K in {10, 20, 50}, 4000 chains per cell with fixed seeds.
- **Pass bars (Linux labels only):** (1) the A/A "slower" rate is at most 5% in every cell; (2) at a true cumulative drift equal to the budget (2% and 5%), "over budget" is at most 5% in every cell. The script exits 1 if either fails. Power is reported without a bar. macOS is reported, not barred.
- **Caveats stated in advance:** chains resample 1000 trials per label, so cell rates aren't independent draws; the script also prints disjoint-chain counts. The workload is benchsane's Python loop, not a real suite; real-suite A/A chains are a separate check.
- **If a bar fails:** no ledger number is published, and the failure and its cause are recorded here before any change to the method.
- **Dispatched:** run [49289597850](https://github.com/RyanJHamby/benchsane/actions/runs/49289597850) at 2026-12-14T12:47:06Z on `main` at d01170b, after the entry above was pushed (0df6dbe, 12:46 UTC). No artifact will be downloaded before scoring with the frozen script.

## 2026-12-14 (result: the ledger's pre-registered check failed)

- Scored run [49289597850](https://github.com/RyanJHamby/benchsane/actions/runs/49289597850) (finished 15:48:49Z, all 30 jobs) with `scripts/ledger_check.py` unmodified. Dataset digest `dc2eb471…41014`. **Bars: FAIL.** A/A "slower" was 5.1–5.7% in 4 of 18 Linux cells (arm n=10 K=50, arm n=16 K=10 and K=50, ubuntu-latest n=10 K=50), and "over budget" at the boundary was 5.2–5.7% in 3 of those cells (5 cell-budget pairs). Details: docs/calibration/ledger-49289597850.md.
- Per the pre-registration, no ledger rate is published and the method stays frozen.
- Cause, found afterwards (exploratory): the bootstrap SE is conservative (spread ratio 0.80–0.93), but the Linux A/A pools have a mean of +0.06% to +0.13% per change (z up to +1.7). A sum over K changes grows that by K while its noise grows by √K. Subtracting each pool's mean (diagnosis only) brings every cell to 4.0% or below.
- Next: a cumulative gate needs a per-change tolerance or a measured A/A control before it can claim 5%. That is a new pre-registration and a new run, not a tweak to this one.

## 2026-12-15 (pre-registration: ledger check 2)

Committed and pushed before the calibration run that scores it is dispatched.

- **Why a second check.** Check 1 failed on run 49289597850 because the Linux A/A pools leaned +0.06 to +0.13% per change. That lean is chance, not runner bias: in the calibrate workflow both arms run the same command and each pair's order is shuffled, so a trial and its mirror (every log-ratio negated) are equally likely and the true mean is zero. The pool means also change sign across runs: ubuntu-latest at n=10 is +0.131% (z +1.4), -0.039% (z -0.6) and -0.061% (z -0.9) on runs 49289597850, 48699042389 and 49049675601. Check 1 drew K of 1000 trials as they were, so a chance pool mean m moved a K-change sum by K*m. Re-sampling chance pools from the symmetrized data of run 49289597850 (exploratory, 200 pools per cell) put check 1's per-cell chance of reading over 5% at 0-20% when the method's own rate is 2-4%.
- **Options considered.** A per-change tolerance would make the test blind to slow creep to fix a lean that has a known mean of zero. An A/A control at each release needs many more A/A pairs than changes to estimate a bias K times over. A cap on K doesn't help: arm n=16 K=10 was also over 5%. None of the three fixes the cause, which is in the checker, not the method.
- **Method: unchanged.** `src/benchsane/ledger.py` as in the 2026-12-14 entry. No tolerance, no K cap.
- **Checker: `scripts/ledger_check2.py`.** Same cells (n in {10, 16, 30}, K in {10, 20, 50}), 4000 chains per cell, alpha 0.05 and the same two bars. The only change: each A/A trial picked into a chain gets an independent random sign. Planted 1% chains are not flipped and have no bar. Exploratory runs of check 2 on the three earlier datasets all pass (Linux max 4.1%, 4.7%, 4.2%). Those outputs are committed in docs/calibration/ledger-check2-exploratory-*.txt and are not evidence for the claim.
- **Data:** a fresh dispatch of the calibrate workflow on `main` with `trials: 200` (2000 A/A trials per runner label, twice check 1's pool).
- **Scoring:** `python3 -I scripts/ledger_check2.py DIR` on the unpacked artifacts, unmodified. Check 1 (`scripts/ledger_check.py`) is also run on the same data and reported without a bar.
- **Pass bars (Linux only), unchanged:** (1) A/A "slower" at most 5% in every cell; (2) at a true drift equal to the budget (2% and 5%), "over budget" at most 5% in every cell. macOS is reported without a bar.
- **If a bar fails:** no ledger rate is published, and the failure is recorded here. There is no third try on this design without a new entry explaining why.

- **Dispatched:** run [49453479783](https://github.com/RyanJHamby/benchsane/actions/runs/49453479783) at 2026-12-15T03:15:16Z on `main` at 24a6666 with `trials: 200`, after the entry above was pushed (55b60ff, 03:15:07 UTC). No artifact will be downloaded before scoring with the unmodified checker.

## 2026-12-15 (result: ledger check 2 passed)

- Scored run [49453479783](https://github.com/RyanJHamby/benchsane/actions/runs/49453479783) (finished 08:57:19Z, all 30 jobs, 2000 A/A trials per label) with `scripts/ledger_check2.py` unmodified. Dataset digest `df97480c…edf3a6`. **Bars: PASS.** A/A "slower" was 2.4–3.8% (ubuntu-latest) and 2.0–4.1% (arm); "over budget" at the boundary was 2.4–3.7% and 1.9–4.2%. Check 1 on the same data, reported only, also passes: Linux max 4.6% for A/A "slower" and 5.0% for "over budget", which is at the bar, not above it.
- Planted-1% chains over 50 changes: 83.2–100% caught on ubuntu-latest and 95.6–100% on arm, rising with n. Details: docs/calibration/ledger-check2-49453479783.md.
- The ledger's error rates can now be quoted from this run with its caveats (one look per release, Python-loop workload, pooled chains). Check 1's failure on run 49289597850 stays on record.

## 2026-12-23 (published rates move from one run to the range over four)

- **What was wrong.** The README quoted held-out run 49049675601 alone: 81.3% of 10% slowdowns caught at 10 runs, and 20.5% false alarms for a 110% threshold. Scoring the two ledger runs with the same unmodified scripts gave 66.2% and 77.3% caught, and 38.1% and 35.8% for the threshold. The held-out run was the most favourable of the four on detection and the least harsh on thresholds.
- **Why one run misled.** Its intervals treat 1,000 trials as independent, but they come from 10 jobs. Variation between draws of machines is larger than those intervals.
- **Change.** User-facing docs give the range over all four runs and name the held-out value as one of them. Nothing about the method, defaults or verdicts changes.
- **A plain rule beats the sign test on Linux** (`scripts/simple_rule.py`): median over 105% of base, 10 pairs in one job. It caught 90.8% to 95.7% of 10% slowdowns on ubuntu-latest with 1.4% to 4.9% false alarms. On macOS it fired on 10.0% to 12.6% of unchanged code. The cutoff was picked after seeing the data, so this is exploratory; the README and COMPARISON say so.
