# The regression ledger

A per-PR gate can't see a 0.5% slowdown on a shared CI runner: it's inside one run's noise. Fifty of them add up to about 28%. The ledger records what each merged change did and adds the changes up at release time, so creep that no single gate catches still gets a verdict.

- **One entry per measured merge.** `benchsane bench` compares the merge with its first parent on one runner. `benchsane ledger append` stores the per-benchmark result (median paired log-ratio and its standard error) as a git note on the merged commit, under `refs/notes/benchsane`. There's no server: the notes live in the repository once pushed.
- **One check per release.** `benchsane ledger status --since v1.4.0 --budget 0.02` adds up every entry on first-parent history since the tag. It reports the drift per benchmark with a 95% interval, flags benchmarks that got slower, and with a budget, flags those whose drift is above it. Calls are Holm-corrected across benchmarks.

## Error rates

The method was pre-registered (journal/decisions.md, 2026-12-14 and 2026-12-15) and checked on fresh GitHub-runner data: [calibration/ledger-check2-49453479783.md](calibration/ledger-check2-49453479783.md). Over chains of up to 50 changes on Linux runners, false alarms were 2.0–4.1%, and the over-budget call at a true drift equal to the budget was wrong 1.9–4.2% of the time, both under 5%. The first check, on an earlier run, failed because of a flaw in how its chains were built; that's recorded in [calibration/ledger-49289597850.md](calibration/ledger-49289597850.md).

These rates hold for **one look per release**. If you run `status` after every merge and act on the first alarm, the false-alarm rate over 50 merges goes to about 21% (exploratory simulation, journal 2026-12-14). Look as often as you like, but gate on the release check.

## Usage

```bash
# after each merge to main, on a CI runner
benchsane bench --tool go --run "go test -bench=. -run=^$ ./... > bench.txt" --output bench.txt \
  --base HEAD~1 --head HEAD --out run/
benchsane ledger append run/          # verifies the run directory first
git push origin refs/notes/benchsane

# at release time
git fetch origin refs/notes/benchsane:refs/notes/benchsane
benchsane ledger status --since v1.4.0 --budget 0.02 --fail-over-budget
```

Two merges can finish their jobs at the same time. Don't serialize the append jobs with a concurrency group: GitHub keeps one pending job per group and cancels the rest, which leaves unmeasured merges. Instead, if a push is rejected, fetch the notes again, append, and push again (the Action does this). `append` refuses a commit that already has an entry unless you pass `--force`.

## GitHub Actions

[action/ledger.workflow.yml](action/ledger.workflow.yml) records every push to `main` with no other setup:

- **bench** (read-only token) runs your suite in bench mode. On a push, `base` defaults to the commit `main` was at before the push (`github.event.before`), so a push of several commits becomes one entry spanning all of them, and the chain has no holes. It uploads the run directory (output `run-dir`) as an artifact.
- **record** (`contents: write`, never runs your code) downloads the run directory and uses `mode: ledger-append`. The Action verifies the run, fetches `refs/notes/benchsane`, adds the entry and pushes, retrying up to five times when another merge's job pushed first. A re-run of the same workflow finds the entry and does nothing (`force: true` replaces it). The token is passed to these git calls only, so checkout can keep `persist-credentials: false`.
- **release-check** runs by hand before a release (`workflow_dispatch` with `since`) and uses `mode: ledger-status` with `budget` and `fail-over-budget`. The result goes to the job summary, with outputs `over-budget` and `gaps`.

A push that creates the branch has no earlier commit, so bench mode stops and asks for `base`. A force-push whose earlier commit isn't an ancestor of the new one can't be recorded (`append` refuses it) and shows up as a gap.

## Gaps, spans and history

- **Spanning entries.** An entry's base doesn't have to be the immediate first parent. If several merges land between two measurements, measure the last of them against the head of the previous entry. The entry then covers the whole span, and the chain stays continuous.
- **Gaps.** A merge that was never measured leaves a gap, so the drift covers less than the whole range. `status` lists each gap per benchmark. With `--fail-over-budget` a gap exits 7 unless you pass `--allow-gaps`. Fix a gap by measuring across it (base = last measured head, head = the next measured base) and appending.
- **Overlaps.** An entry whose base reaches back before the last measured point would count the same changes twice. It is left out and listed under `skipped`.
- **Benchmarks added later** start their chain at their first entry. Each benchmark's drift covers only the entries it appears in, and a new benchmark shows a gap from the start of the range.
- **History rewrites.** Only entries on current first-parent history count. Entries on commits that were rewritten away are ignored.

## What the ledger doesn't see

Each entry compares base and head on the same runner, so anything that affects both equally cancels out: a new runner image, a toolchain upgrade, a service both builds call. That's what makes the entries comparable across machines. It also means drift from outside the code never shows up. Pin toolchains, and when the runner image or instance type changes between entries, `status` says how many different environments the entries came from. A change can cost 5% on one CPU and 1% on another.

Real suites are noisier than the Python loop used for calibration, and more benchmarks means less power per benchmark after Holm correction. Expect wide intervals with few entries.

## Exit codes

`ledger status --fail-over-budget`: 6 when a benchmark is over budget, 7 when the range has gaps (without `--allow-gaps`), 0 otherwise. Bad input is 2. See [OUTPUT-FORMATS.md](OUTPUT-FORMATS.md#exit-codes). JSON schemas: `benchsane schema ledger-entry`, `benchsane schema ledger-status`.
