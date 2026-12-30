# Does benchsane give useful verdicts on other projects' real merges?

Written 2026-12-30, before any scored run. The commit that adds this file is the timestamp. Changes made later go at the
bottom, with the reason. Whatever comes out gets reported. No upstream project is contacted: their code is cloned read-only.

## Projects

- Source: 287 repositories whose workflows use github-action-benchmark, from GitHub code search on 2026-12-12.
- Kept if: not a fork or archived, pushed since 2026-06-01, 20 or more stars, not in the December fork test, not in the
  pilot, still using the action with `go`, `cargo`, `pytest` or `googlecpp` output, and 8 or more first-parent commits in 2026.
  That leaves 43. 40 were tried on a cloud machine, and 31 are used.
- Dropped: suites that need a database, container or remote service; ones that contact an outside
  service; one side taking over 15 minutes to build; a suite run over 60 seconds on a GitHub runner after the short settings
  below. `SKIPS.md` lists every one with its reason, including the three that were not tried.
- Where a project's whole suite is over 60 seconds, some of its packages or benchmark targets are used instead. SKIPS.md names them.
- So any result covers active projects with quick Go, Rust, Python or C++ suites, not projects in general.
- The ten pilot projects run too, but they shaped the settings. They are reported separately and are not in the main result.

## Runs

- Per project: 4 identical-code comparisons, the newest 8 first-parent commits that touch library source, and the newest 2
  release-to-release steps. `merge_replay.py pick` chooses them by rule, and `jobs.json` pins them.
  That is 432 comparisons in the 31 new projects (124, 248 and 60) and 140 in the pilot projects.
- First, one identical-code comparison per project checks that the setup works. It uses seed 99 and is not scored. A project
  that fails or is too slow there can be fixed or dropped, and the change is written down before the scored runs start.
- One comparison per GitHub-hosted `ubuntu-latest` machine. benchsane runs from this commit with its default settings,
  including its default number of runs. The CPU model is in each result.
- Per-run settings are shorter than most projects' own CI: 50 ms a benchmark in Go, 0.1 s warm-up and 0.3 s measuring in
  criterion, 0.1 s in pytest-benchmark. Other project flags stay as they are.
- A comparison that errors is counted as failed and reported. It is retried once only if the runner or network failed.

## Repeats

- Every alert, slower or faster, identical-code ones included, is repeated twice on new machines with new seeds.
- 20 merges drawn at random from those with no alert are also repeated twice, to look for misses.
- Every alert in a pytest suite is run twice more with `--benchmark-disable-gc`, to check for garbage-collection effects.

## What counts as what

An alert **repeats** when the same benchmark gets the same verdict in both repeats. A repeat in the same direction but under
benchsane's 3% bar does not count, and is listed. Then each alerting merge gets one label:

1. **Confirmed:** repeats, and the diff touches code that the benchmark runs in a way that explains the direction.
2. **Not reproduced.**
3. **Repeats, but not the code:** garbage collection, code layout, or a benchmark whose own work changed.
4. **Unclear.**

Everything except "confirmed" counts against benchsane. Effect sizes come from the repeats, never from the first run.
Confirming is a judgement made by reading the diff, so each one gets a written reason.

## Measures, on the new projects

1. **Main:** the share of merges with a "slower" alert whose alert is confirmed.
2. Identical-code runs with any alert, with a 95% interval, and the number of projects that had one. Runs in one project are not
   independent, so the interval is also given by resampling projects.
3. Merges with any alert, and with a "slower" alert.
4. Sensitivity: in each project's identical-code runs, one benchmark at a time is made 5% or 10% slower in the data, and
   benchsane is scored again. Reported per project beside every "nothing found". It is a simulation: a real slowdown can change
   the noise too.
5. The same runs under two simpler rules, slower only: the head's median over 105% and over 110% of the base's.
6. Failed comparisons, by cause.

Release-to-release steps are reported separately, as exploratory. Dependencies and toolchains can change between releases, so
a slowdown there may not come from the project's own code.

## Predictions

1. Identical-code runs with an alert: under 5%.
2. Merges with a "slower" alert: between 2% and 10%.
3. Under half of the "slower" alerts are confirmed.
4. The 105% rule fires on more identical-code runs than benchsane does.
5. Mean sensitivity to a 10% slowdown: between 40% and 75%.

## Changes

- 2026-12-30, before the workflow was installed and before any run on GitHub, two additions. Nothing above is removed.
  - **Alerts against a stored result are scored too.** This is the common setup: one job's result is stored and a later job,
    on another machine, is compared with it. Several jobs here time the same commit, so each ordered pair of them is a no-change
    comparison. A pair alerts when any benchmark is worse by more than the bar: 110%, 150% or 200%. Two versions: the
    median of a job's runs, as in the December study of six projects, and the first run only, as most setups store. Reported as
    the plain mean of the projects, with an interval from resampling projects, split by same or different CPU model, and
    with the share of simulated 10% slowdowns caught.
  - **Each identical-code comparison runs twice, with seeds 1 and 2,** so every project has pairs even if the merges do not finish.
    That is 8 per project, 248 in the new projects, all scored. Repeats of alerts and of quiet merges use seeds 3 and 4.
  - Order: identical-code comparisons, then merges, then releases. The deadline is the evening of 2027-01-02 New York time. Whatever has
    not finished is listed.
  - Limits: the runs are shorter than most projects' own CI, and the suites are partly subsets, so this is not the rate those
    projects see. The first-run version is noisier than a project's own single run; the median version is likely steadier.
  - Predictions, new projects: medians at 110%, 35% to 65% false alarms; at 150%, 3% to 20%; at 200%, 1% to 8%. The first-run
    version alerts more often than the median version at every bar. benchsane's rate on the same jobs is under a tenth of the
    110% median rate.
  - The new scoring code was then tried on the pilot's data, which came from one machine: medians at 110% alerted on 34% of pairs.
    The predictions were written before that and were not changed.
