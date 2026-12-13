# Checking a speed claim

`benchsane check` runs one benchmark command on two git refs and says whether the measurements support a speed claim.

```bash
benchsane check --base origin/main --cmd 'python bench/parse.py' --claim "2x faster"
benchsane check --base origin/main --cmd './bench' --setup 'make -j' --claim-from pr-body.md --fail
```

Each ref is checked out as a detached git worktree in a temporary directory. Your working tree is never touched, and the worktrees are removed afterwards. `--setup` runs once in each worktree before measuring, which suits a build step. Then the two arms are interleaved in randomized blocks, exactly as in `ab`.

## Claims

`--claim` takes an explicit claim such as `2x faster`, `15% faster`, `1.3x slower`, or a bare `faster`. `--claim-from` reads a PR body or commit message with `benchsane claims` and checks the first claim that states a size. If none does, it checks the first claim. Sizes are time ratios, new over old. `N% faster` is read as N% less time; see `benchsane/claims.py`.

## Verdicts

| Verdict | When (for a "faster" claim; mirrored for "slower") |
|---|---|
| `supported` | The 95% interval is entirely faster, and the 99% interval doesn't rule out the claimed size |
| `smaller-than-claimed` | Faster, but the 99% interval rules out an effect as large as claimed |
| `not-supported` | The 99% interval includes no change and rules out the claimed size |
| `contradicted` | The 99% interval is entirely slower |
| `inconclusive` | None of the above at this sample size. Size the run with `benchsane plan` |
| `below-detection-floor` | The claimed effect is under the host's calibrated minimum detectable effect (needs `--calibration`) |

Verdicts against a claim use 99% intervals, and verdicts for a claim use 95%. A wrong accusation costs more than a missed one. Intervals are exact sign-test intervals on the median paired ratio.

Verdicts against a claim are only issued on a calibrated host. That means Linux, where GitHub-hosted runners passed the false-alarm gate in the December 2026 calibration, or any host whose own `calibration.json` you pass with `--calibration` and whose A/A false-positive rate at 99% is at most 1%. Elsewhere they are reported as `inconclusive`, and the reason names the verdict that was withheld.

## In CI

The Action's `mode: claim` runs `check` on a pull request. It reads the claim from the PR description, or from the `claim` input, and measures `command` on the PR's base and head commits. It writes the summary and evidence block to the job summary and sets the `verdict` and `report` outputs. If the description makes no speed claim, nothing is measured and `verdict` is `no-claim`. The PR description only reaches benchsane as a file, never through the shell. See [action/claim.workflow.yml](action/claim.workflow.yml), which needs `fetch-depth: 0`.

**Trigger on `pull_request` only.** Claim mode builds and runs the PR's code. Under `pull_request_target` (or `workflow_run` with the head checked out) that code would run with the base repository's secrets and a write token. See [SECURITY.md](../SECURITY.md).

To post the report as a PR comment, add a step that runs `gh pr comment "$PR" --body-file "${{ steps.benchsane.outputs.report }}"` with `pull-requests: write`. Only do this on `pull_request` (not `pull_request_target`), so fork PRs never get a write token alongside their own code.

## Output

The text output is a short summary followed by an evidence block (see [EVIDENCE.md](EVIDENCE.md)) whose `rerun` repeats the check. `--json` prints the `benchsane.check/v1` record (`benchsane schema check`). With `--fail`, the exit code is 4 when the verdict is against the claim.
