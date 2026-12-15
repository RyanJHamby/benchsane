# SPDX-License-Identifier: Apache-2.0
"""Check a speed claim: run one benchmark command on two git refs and say whether the data back the claim.

The two refs are checked out as detached git worktrees in a temporary directory, so the caller's
working tree is never touched. Both arms run the same command, interleaved in randomized blocks as in
`ab`. The verdict compares the claimed time ratio (new over old) with the measured interval:

- supported: the 95% interval is entirely faster (for a "faster" claim) and doesn't rule out the claim
- smaller-than-claimed: faster, but the 99% interval rules out an effect as big as the claim
- not-supported: the 99% interval includes no change and rules out the claimed effect
- contradicted: the 99% interval is entirely in the other direction
- inconclusive: none of the above at this sample size
- below-detection-floor: the claimed effect is smaller than the host's calibrated minimum detectable effect

Verdicts that say a claim is wrong (smaller-than-claimed, not-supported, contradicted) are only issued
on a calibrated host: Linux, where GitHub-runner calibration met the gates, or a host whose own
calibration file is given. Elsewhere they become inconclusive and the reason says why.
"""
from __future__ import annotations

import contextlib
import math
import os
import platform
import shlex
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from typing import Any

from . import evidence as evidence_mod
from . import formats
from . import referee as referee_mod
from .ab import run_ab
from .stats import ratio_ci

SCHEMA_CHECK = "benchsane.check/v1"
ACCUSING = ("smaller-than-claimed", "not-supported", "contradicted")
SUPPORT_LEVEL, ACCUSE_LEVEL = 0.95, 0.99


def _git(args: list[str], cwd: str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def judge(direction: str, claimed_ratio: float | None, ci95: dict[str, Any], ci99: dict[str, Any], mde: float | None = None,
          calibrated: bool = True) -> tuple[str, str]:
    """The claim verdict and a one-line reason. Ratios are new/old time; direction is "faster" or "slower"."""
    flip = direction == "slower"

    # Work in "faster" terms: for a slower claim, invert every ratio so smaller still means the claim holds.
    def f(x: float) -> float:
        return 1 / x if flip else x

    _lo95, hi95 = sorted((f(ci95["lo"]), f(ci95["hi"])))
    lo99, hi99 = sorted((f(ci99["lo"]), f(ci99["hi"])))
    rc = None if claimed_ratio is None else f(claimed_ratio)
    if rc is not None and mde is not None and abs(1 - rc) < mde:
        return "below-detection-floor", f"the claimed {abs(1 - rc) * 100:.1f}% is under this host's detectable {mde * 100:.1f}%"
    if lo99 > 1:
        v, why = "contradicted", f"{'faster' if flip else 'slower'} with 99% confidence"
    elif hi95 < 1 and (rc is None or rc >= lo99):
        return "supported", f"{direction} with 95% confidence" + ("" if rc is None else ", consistent with the claimed size")
    elif hi95 < 1:
        v, why = "smaller-than-claimed", f"{direction}, but the 99% interval rules out an effect as large as claimed"
    elif rc is not None and lo99 <= 1 <= hi99 and rc < lo99:
        v, why = "not-supported", "no detectable change, and the 99% interval rules out the claimed effect"
    else:
        return "inconclusive", "the interval is too wide to decide at this sample size"
    if not calibrated:
        return "inconclusive", f"would be {v} ({why}), but this host isn't calibrated for verdicts against a claim"
    return v, why


def host_calibrated(calibration: dict[str, Any] | None = None) -> bool:
    """Linux runners passed the false-alarm gate in the Dec 2026 calibration; others need their own file."""
    if calibration is not None:
        aa = calibration["results"]["by_n"][str(calibration["results"]["runs"])]["aa"]
        rate = (aa.get(str(ACCUSE_LEVEL)) or {}).get("rate")
        return rate is not None and rate <= 0.01
    return platform.system() == "Linux"


def mde_from(calibration: dict[str, Any] | None) -> float | None:
    if not calibration:
        return None
    r = calibration["results"]
    mde = r["by_n"][str(r["runs"])]["mde_80"].get(str(SUPPORT_LEVEL))
    return None if mde is None else float(mde)


def _claim_arg(claim: dict[str, Any]) -> str:
    """An explicit --claim that reproduces this claim's direction and size."""
    r = claim.get("ratio")
    if r is None:
        return str(claim["direction"])
    return f"{1 / r:.6g}x faster" if claim["direction"] == "faster" else f"{r:.6g}x slower"


@contextlib.contextmanager
def worktrees(refs: dict[str, str], setup: str | None = None, repo: str = ".",
              env_for: Callable[[str], dict[str, str] | None] | None = None) -> Iterator[tuple[str, dict[str, str], dict[str, str]]]:
    """Check out each {name: ref} as a detached worktree in a temp dir; yields (repo_root, shas, dirs). Removed after."""
    try:
        root = _git(["rev-parse", "--show-toplevel"], cwd=repo)
    except subprocess.CalledProcessError:
        raise RuntimeError(f"{os.path.abspath(repo)} isn't inside a git repository") from None
    shas = {}
    for name, ref in refs.items():
        try:
            shas[name] = _git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=root)
        except subprocess.CalledProcessError:
            shallow = _git(["rev-parse", "--is-shallow-repository"], cwd=root) == "true"
            hint = (" This is a shallow clone: in GitHub Actions use actions/checkout with `fetch-depth: 0`"
                    " (GitLab: `GIT_DEPTH: 0`), or `git fetch --unshallow`." if shallow else
                    " Fetch it first (e.g. `git fetch origin <branch>`), or check the name.")
            raise RuntimeError(f"can't find the {name} commit {ref!r} in this repository.{hint}") from None
    with tempfile.TemporaryDirectory(prefix="benchsane-") as tmp:
        dirs = {}
        try:
            for name, sha in shas.items():
                dirs[name] = os.path.join(tmp, name)
                _git(["worktree", "add", "--detach", "--quiet", dirs[name], sha], cwd=root)
                if setup:
                    subprocess.run(setup, shell=True, cwd=dirs[name], check=True, capture_output=True,
                                   env=env_for(dirs[name]) if env_for else None)
            yield root, shas, dirs
        finally:
            for d in dirs.values():
                subprocess.run(["git", "worktree", "remove", "--force", d], cwd=root, capture_output=True, check=False)


def run_check(cmd: str, base: str, head: str, claim: dict[str, Any], runs: int = 30, warmup: int = 2, setup: str | None = None,
              seed: int | None = None, calibration: dict[str, Any] | None = None, repo: str = ".", out: str | None = None,
              progress: Callable[[int, int], None] | None = None, timeout: float | None = 3600,
              variants: int | None = None, exploration_runs: int = 10) -> dict[str, Any]:
    """claim is a classify()/parse_claim() dict with direction and ratio (ratio may be None).

    With `variants` (how many variants the claimant tried, each measured `exploration_runs` times), the result also
    gets a "referee" section: the speedup a search that size would report with no real change (see referee.py).
    """
    with worktrees({"base": base, "head": head}, setup, repo) as (_root, shas, dirs):
        result, env = run_ab(cmd, cmd, runs=runs, warmup=warmup, seed=seed, out=out, progress=progress,
                             cwds=(dirs["base"], dirs["head"]), timeout=timeout)
    a = [s[formats.PRIMARY_METRIC] for s in result["samples"]["A"]]
    b = [s[formats.PRIMARY_METRIC] for s in result["samples"]["B"]]
    ci95 = ratio_ci(a, b, paired=True, level=SUPPORT_LEVEL, method="sign")
    ci99 = ratio_ci(a, b, paired=True, level=ACCUSE_LEVEL, method="sign")
    calibrated = host_calibrated(calibration)
    verdict, reason = judge(claim["direction"], claim.get("ratio"), ci95, ci99, mde_from(calibration), calibrated)
    block = evidence_mod.from_result(result, env)
    block["refs"] = {"base": shas["base"], "head": shas["head"], "commit": shas["head"], "dirty": False}
    block["rerun"] = " ".join(shlex.quote(p) for p in ["benchsane", "check", "--base", shas["base"], "--head", shas["head"],
                                                       "--cmd", cmd, "--claim", _claim_arg(claim),
                                                       "--runs", str(runs), "--seed", str(result["design"]["seed"])]
                              + (["--setup", setup] if setup else []))
    out_result = {
        "schema": SCHEMA_CHECK, "tool": formats.tool(), "created_at": formats.now(),
        "claim": {k: claim.get(k) for k in ("text", "direction", "ratio", "basis")},
        "refs": shas, "command": cmd, "setup": setup,
        "measured": {"ratio": ci95["ratio"], "ci95": [ci95["lo"], ci95["hi"]], "ci99": [ci99["lo"], ci99["hi"]], "blocks": runs},
        "host_calibrated": calibrated,
        "verdict": verdict, "reason": reason,
        "evidence": block,
    }
    if variants is not None:
        logs = [math.log(y / x) for x, y in zip(a, b)]
        out_result["referee"] = referee_mod.assess(logs, claim, verdict, variants, exploration_runs,
                                                   seed=result["design"]["seed"])
    return out_result


def _pct(r: float) -> str:
    return f"{(r - 1) * 100:+.1f}%"


def render(c: dict[str, Any]) -> str:
    m, cl = c["measured"], c["claim"]
    claimed = "" if cl["ratio"] is None else f" (claimed time change {_pct(cl['ratio'])})"
    measured = (f"- Measured: time change {_pct(m['ratio'])}, 95% CI {_pct(m['ci95'][0])} to {_pct(m['ci95'][1])}, "
                f"99% CI {_pct(m['ci99'][0])} to {_pct(m['ci99'][1])}, {m['blocks']} paired blocks")
    lines = [f"**benchsane: {c['verdict']}.** {c['reason'][0].upper() + c['reason'][1:]}.", "",
             f"- Claim: {cl.get('text') or cl['direction']}{claimed}",
             measured,
             f"- Refs: base {c['refs']['base'][:12]}, head {c['refs']['head'][:12]}; command `{c['command']}`"]
    if c.get("referee"):
        lines.append(referee_mod.render(c["referee"]))
    if not c["host_calibrated"]:
        lines.append("- This host isn't calibrated, so verdicts against the claim are withheld. Run on a Linux GitHub runner or pass --calibration.")
    lines += ["", evidence_mod.render(c["evidence"])]
    return "\n".join(lines)
