# SPDX-License-Identifier: Apache-2.0
"""Run a repository's own benchmark suite on two git refs, interleaved, and say which changes are real.

This is the drop-in upgrade path for github-action-benchmark users: the same `tool` names and output
files, plus the command that produces them. Instead of comparing one PR run with a stored history
point (where runner noise looks like regressions), both refs run alternately on the same machine:

1. Check out base and head as worktrees (`check.worktrees`), run `setup` once in each.
2. One warm-up round, then `runs` blocks. In each block both refs run the suite, and every benchmark's
   number is read from the output file. The order is counterbalanced: blocks come in pairs, one base-first
   and one head-first, in random order, so carryover from the previous run (caches, JIT, GC, heat) adds
   the same amount to both sides. An order effect is still measured and reported, as is machine state
   (frequency, temperature, throttling, governor, turbo, GPU clocks) before and after.
3. Per benchmark: the paired log-ratios head/base (inverted for bigger-is-better units), an exact
   sign-test interval on their median, and a two-sided sign-test p-value. Holm's method corrects the
   p-values for the number of benchmarks, so a 40-benchmark suite doesn't raise false alarms 40 times as often.
4. Verdict per benchmark: faster, slower, no-detectable-difference, or below-threshold (significant but
   smaller than `min_effect`).
"""
from __future__ import annotations

import itertools
import math
import os
import random
import signal
import statistics as st
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from typing import Any

from . import formats, suites
from .capture import capture
from .check import worktrees
from .doctor import machine_state, state_changes
from .stats import bimodal_split, drift, sign_ci

SCHEMA_BENCH = "benchsane.bench/v1"
BUDGET_MAX_BLOCKS = 200  # cap for --budget-minutes without --runs: past this, the noise floor, not n, limits what is caught


# Default smallest change `bench` reports. Field-tested on real suites (2026-12-13): separate worktree builds and code
# layout moved compiled benchmarks by 1-3.4% with no relevant code change (an A/A on one commit flagged +1.4%), and
# every planted slowdown of 7% or more was still caught. compare and ab keep 1%: they time one binary or command.
BENCH_MIN_EFFECT = 0.03


def sign_p(logs: Sequence[float]) -> float:
    """Two-sided exact sign-test p-value for median 0. Zero differences are dropped."""
    pos = sum(x > 0 for x in logs)
    neg = sum(x < 0 for x in logs)
    n = pos + neg
    if n == 0:
        return 1.0
    k = min(pos, neg)
    # Integer numerator and denominator: 2.0 ** n overflows a float above n = 1023 blocks.
    tail: float = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def holm(pvalues: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in the input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adj, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adj[i] = running
    return adj


def min_blocks(benchmarks: int, alpha: float = 0.05) -> int:
    """Fewest blocks at which a perfectly consistent change can still pass Holm: 2 / 2**n * m < alpha.

    Below this, the suite cannot flag anything however large the change, so it is a floor, not a target.
    """
    return max(2, math.floor(math.log2(2 * max(1, benchmarks) / alpha)) + 1)


def default_blocks(benchmarks: int, alpha: float = 0.05) -> int:
    """10, or enough blocks above the floor to leave room for noisy pairs on big suites. Always even, so every
    counterbalanced pair (one base-first block, one head-first) is complete."""
    n = max(10, min_blocks(benchmarks, alpha) + 4)
    return n + n % 2


def parity(logs: Sequence[float], margin: float, alpha: float = 0.05) -> dict[str, Any]:
    """Is the change within +-margin? Read off the same exact sign interval as the change verdict (level 1 - alpha) on
    the paired log-ratios (positive = worse).

    "within": the whole interval lies inside [1/(1+margin), 1+margin]. That is two one-sided sign tests (TOST), each
    at alpha/2, so a true change of `margin` or more is called within at most alpha/2 of the time. The textbook TOST
    uses the 1 - 2*alpha interval; on held-out runner data at 30 runs that came out at 5.1-5.7% at the boundary
    (scripts/parity_rates.py), within sampling error of its 4.9% exact size but not clearly under 5%, so this uses the
    more conservative interval, which also keeps one interval and one rule per benchmark.
    "beyond": the whole interval lies past one edge, so the change exceeds `margin` (one-sided, at alpha/2).
    Anything else is "inconclusive": more runs would narrow it.
    """
    lo, hi, achieved = sign_ci(logs, 1 - alpha)
    edge = math.log1p(margin)
    if lo == -math.inf:  # too few pairs for this level: report the range, but it can't carry a verdict at alpha
        lo, hi, achieved = min(logs), max(logs), 1 - 2 / 2 ** len(logs)
        verdict = "inconclusive"
    else:
        verdict = "within" if -edge < lo and hi < edge else "beyond" if lo >= edge or hi <= -edge else "inconclusive"
    return {"margin": margin, "verdict": verdict, "ci": [math.exp(lo), math.exp(hi)], "ci_level": achieved}


def suite_parity(results: Sequence[dict[str, Any]], margin: float | None, unmeasured: int = 0) -> dict[str, Any] | None:
    """Suite-level parity, an intersection-union test: "within" only when every benchmark is within the margin,
    otherwise "not-shown".

    Each benchmark's TOST runs at alpha/2 per side, and the suite claim is the intersection of them all, so the error
    rate for "the whole suite is within +-margin" stays at or under alpha/2 with no multiplicity correction (Berger 1982).

    `unmeasured` counts baseline benchmarks that couldn't be compared (removed or renamed in the candidate, missing
    from some runs, or reporting zero; see `coverage`). A suite claim can't cover a benchmark that wasn't measured, so
    any of them makes the verdict "not-shown": otherwise deleting the one slow benchmark would show parity.
    """
    if margin is None or not results:
        return None
    verdicts = [r["parity"]["verdict"] for r in results]
    # Only "within" is a suite-wide claim. "beyond" per benchmark is uncorrected across the suite, so the suite
    # verdict otherwise just says the claim wasn't shown.
    verdict = "within" if all(v == "within" for v in verdicts) and not unmeasured else "not-shown"
    return {"margin": margin, "verdict": verdict, "within": verdicts.count("within"), "beyond": verdicts.count("beyond"),
            "inconclusive": verdicts.count("inconclusive"), "unmeasured": unmeasured, "test": "intersection_union_tost"}


def coverage(seen: dict[str, dict[str, int]], rows: dict[str, dict[str, Any]], compared: Sequence[str],
             blocks: int) -> dict[str, list[str]]:
    """Which benchmarks were compared and why the others weren't, so none drops out of a report silently.

    `seen` counts, per side, the measured blocks each name appeared in. Every name lands in exactly one list:
    `compared`; `only_base` (never in the candidate's output: removed or renamed by the change); `only_head` (new in
    the candidate, nothing to compare against); `intermittent` (on both sides but missing from some runs, so the pairs
    can't line up); `nonpositive` (in every run but some value was zero or negative, which a ratio can't use).
    """
    base, head = seen.get("base", {}), seen.get("head", {})
    done = set(compared)
    out: dict[str, list[str]] = {"compared": sorted(done), "only_base": [], "only_head": [], "intermittent": [], "nonpositive": []}
    for name in sorted(set(base) | set(head)):
        if name in done:
            continue
        if name not in head:
            out["only_base"].append(name)
        elif name not in base:
            out["only_head"].append(name)
        elif name in rows and len(rows[name]["base"]) == blocks and any(v <= 0 for v in rows[name]["base"] + rows[name]["head"]):
            out["nonpositive"].append(name)
        else:
            out["intermittent"].append(name)
    return out


def unmeasured(cov: dict[str, list[str]]) -> int:
    """Baseline benchmarks a suite-wide claim would leave out (new candidate-only benchmarks don't count)."""
    return len(cov["only_base"]) + len(cov["intermittent"]) + len(cov["nonpositive"])


def coverage_note(cov: dict[str, list[str]], shown: int = 8, parity: bool = False) -> str | None:
    """One note naming every benchmark that wasn't compared, or None when all were."""
    parts = []
    for key, what in (("only_base", "only in the base output (removed or renamed in the PR)"),
                      ("only_head", "only in the PR output (new, nothing to compare against)"),
                      ("intermittent", "missing from some runs, so their runs can't be paired"),
                      ("nonpositive", "reported a zero or negative value")):
        names = cov[key]
        if names:
            listed = ", ".join(f"`{n}`" for n in names[:shown]) + (f" and {len(names) - shown} more" if len(names) > shown else "")
            parts.append(f"{len(names)} {what}: {listed}")
    if not parts:
        return None
    tail = (", and the suite can't be shown at parity while a base benchmark is unmeasured"
            if parity and unmeasured(cov) else "")
    return "Not compared: " + "; ".join(parts) + f". No verdict covers these{tail}."


def analyse(rows: dict[str, dict[str, Any]], alpha: float = 0.05, min_effect: float = 0.01,
            margin: float | None = None) -> list[dict[str, Any]]:
    """rows: {name: {"unit", "bigger_is_better", "base": [...], "head": [...]}} with paired lists. Returns per-benchmark results.
    With `margin`, each result also carries a `parity` verdict (see `parity`); the change verdicts are unaffected."""
    names = [n for n, r in rows.items() if len(r["base"]) == len(r["head"]) >= 2 and all(v > 0 for v in r["base"] + r["head"])]
    out = []
    for n in names:
        r = rows[n]
        sign = -1 if r["bigger_is_better"] else 1  # time-like: >0 means head is slower/worse
        logs = [sign * math.log(h / b) for b, h in zip(r["base"], r["head"])]
        lo, hi, achieved = sign_ci(logs, 1 - alpha)
        if lo == -math.inf:
            lo, hi, achieved = min(logs), max(logs), 1 - 2 / 2 ** len(logs)
        out.append({"name": n, "unit": r["unit"], "bigger_is_better": r["bigger_is_better"], "n": len(logs),
                    "base_median": st.median(r["base"]), "head_median": st.median(r["head"]),
                    "ratio": math.exp(st.median(logs)), "ci": [math.exp(lo), math.exp(hi)], "ci_level": achieved,
                    "p": sign_p(logs)})
        if margin is not None:
            out[-1]["parity"] = parity(logs, margin, alpha)
    for row, p_adj in zip(out, holm([r["p"] for r in out])):
        row["p_holm"] = p_adj
        if p_adj >= alpha:
            row["verdict"] = "no-detectable-difference"
        elif abs(row["ratio"] - 1) < min_effect:
            row["verdict"] = "below-threshold"
        else:
            row["verdict"] = "slower" if row["ratio"] > 1 else "faster"
    return out


_PY_PROJECT = ("pyproject.toml", "setup.py", "setup.cfg")


def python_src(cwd: str) -> str | None:
    """`<cwd>/src` when cwd is a Python project with a src layout, else None.

    In a src layout the package is importable only through an install. An editable install made in the main
    checkout (`pip install -e .`, `uv sync`) keeps pointing at the main checkout, so a suite run from a base or
    head worktree would import the main checkout's code on both arms and report no change, whatever changed.
    """
    src = os.path.join(cwd, "src")
    if os.path.isdir(src) and any(os.path.isfile(os.path.join(cwd, f)) for f in _PY_PROJECT):
        return src
    return None


def suite_env(cwd: str) -> dict[str, str] | None:
    """Environment for setup and suite commands in a worktree: `src/` goes first on PYTHONPATH for src-layout
    Python projects, so each arm imports its own code. PYTHONPATH entries come before site-packages and before
    editable-install finders. None (inherit unchanged) for everything else."""
    src = python_src(cwd)
    if src is None:
        return None
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([src] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    return env


def _run_suite(cmd: str, cwd: str, output: str, tool: str, timeout: float | None = None,
               log: list[dict[str, Any]] | None = None, label: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Run the suite once in `cwd` and parse its output file. With `log`, appends what a run record needs:
    timestamps, exit code and the raw output text (merged with `label`, e.g. block and side)."""
    path = os.path.join(cwd, output)
    if os.path.exists(path):
        os.remove(path)
    started_at, mono0 = formats.now(), time.monotonic()
    env = suite_env(cwd)
    proc = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True, env=env)
    try:
        _out, err = proc.communicate(timeout=timeout or None)
    except subprocess.TimeoutExpired:
        if sys.platform == "win32":
            proc.kill()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # the whole group: the shell and the suite it started
            except (ProcessLookupError, PermissionError):
                pass
        proc.communicate()
        raise RuntimeError(f"benchmark command ran longer than {timeout:g} s in {cwd} and was stopped; "
                           "raise --timeout (Action: timeout) if a single suite run really takes this long") from None
    p = subprocess.CompletedProcess(cmd, proc.returncode, _out, err)
    mono1 = time.monotonic()
    if p.returncode != 0:
        hint = (" (benchsane put this checkout's src/ first on PYTHONPATH so each side imports its own code; "
                "if the package needs a build, build it in each checkout with setup)") if env else ""
        raise RuntimeError(f"benchmark command exited {p.returncode} in {cwd}{hint}: {p.stderr[-500:]}")
    if not os.path.exists(path):
        raise RuntimeError(f"benchmark command didn't write {output}")
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if log is not None:
        log.append(dict(label or {}, started_at=started_at, monotonic_start=mono0, monotonic_end=mono1,
                        exit_code=p.returncode, output=text))
    return suites.parse(tool, text)


def run_bench(tool: str, cmd: str, output: str, base: str, head: str = "HEAD", runs: int | None = None, setup: str | None = None,
              warmup: int = 1, max_minutes: float | None = None, aa: bool = False, seed: int | None = None,
              alpha: float = 0.05, min_effect: float = BENCH_MIN_EFFECT, repo: str = ".",
              progress: Callable[[int, int], None] | None = None, cpus: set[int] | None = None,
              timeout: float | None = 3600, _pinned: list[int] | None = None,
              log: list[dict[str, Any]] | None = None, margin: float | None = None,
              budget_minutes: float | None = None) -> dict[str, Any]:
    """Run the suite on base and head in counterbalanced interleaved blocks and judge each benchmark.
    `log`, if given, receives one entry per suite run (see _run_suite), for `runrecord.write`.
    `margin` adds a parity verdict per benchmark and for the suite (see `parity`).
    `budget_minutes` spends a time budget instead of a fixed count: complete pairs of blocks keep starting while the
    next pair is expected to finish inside the budget (from the slowest pair so far), up to `runs` if given, else
    BUDGET_MAX_BLOCKS. More blocks buy power; short per-run benchmark settings buy more blocks (docs/COST.md)."""
    if cpus:
        if sys.platform != "linux":  # sched_setaffinity is Linux-only; also how mypy narrows it on macOS
            raise RuntimeError("--cpus is only supported on Linux")
        saved = os.sched_getaffinity(0)
        os.sched_setaffinity(0, cpus)  # the suite's processes inherit it
        try:
            return run_bench(tool, cmd, output, base, head, runs, setup, warmup, max_minutes, aa, seed, alpha, min_effect,
                             repo, progress, timeout=timeout, _pinned=sorted(cpus), log=log, margin=margin,
                             budget_minutes=budget_minutes)
        finally:
            os.sched_setaffinity(0, saved)
    seed = seed if seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    refs = {"base": base, "head": base if aa else head}
    env = capture()
    state_before = machine_state()
    started = time.time()
    rows: dict[str, dict[str, Any]] = {}
    seen: dict[str, dict[str, int]] = {"base": {}, "head": {}}  # measured blocks each name appeared in, per side
    order_log: list[list[str]] = []
    if budget_minutes is not None and budget_minutes <= 0:
        raise ValueError("budget_minutes must be positive")
    target = runs if budget_minutes is None else (runs or BUDGET_MAX_BLOCKS)
    slowest_pair = 0.0
    with worktrees(refs, setup, repo, env_for=suite_env) as (_root, shas, dirs):
        python_src_used = any(python_src(d) is not None for d in dirs.values())
        for w in range(warmup):
            for arm in ("base", "head"):
                _run_suite(cmd, dirs[arm], output, tool, timeout, log, {"phase": "warmup", "block": w, "side": arm})
        measure_start = time.time()
        pair_start = measure_start
        done = 0
        while target is None or done < target:
            if (max_minutes and done % 2 == 0 and done >= max(6, min_blocks(len(rows), alpha))
                    and time.time() - started > max_minutes * 60):  # stop only between complete pairs
                break
            if (budget_minutes and done % 2 == 0 and done >= 2
                    and time.time() + slowest_pair - started > budget_minutes * 60):  # the next pair would overrun
                break
            if done % 2 == 0:  # a fresh pair: pick its first block's order at random
                order = ["base", "head"]
                rng.shuffle(order)
            else:  # the pair's second block runs the other way round
                order = order_log[-1][::-1]
            got = {arm: {b["name"]: b for b in _run_suite(cmd, dirs[arm], output, tool, timeout, log,
                                                            {"phase": "measure", "block": done, "side": arm})}
                   for arm in order}
            if target is None:
                target = default_blocks(len(set(got["base"]) & set(got["head"])), alpha)
            for arm, parsed in got.items():
                for name in parsed:
                    seen[arm][name] = seen[arm].get(name, 0) + 1
            for name in set(got["base"]) & set(got["head"]):
                b = got["base"][name]
                r = rows.setdefault(name, {"unit": b["unit"], "bigger_is_better": b["bigger_is_better"], "base": [], "head": []})
                if len(r["base"]) == done:  # only keep benchmarks seen in every block so far, so pairs stay aligned
                    r["base"].append(b["value"])
                    r["head"].append(got["head"][name]["value"])
            done += 1
            order_log.append(order)
            if done % 2 == 0:
                slowest_pair = max(slowest_pair, time.time() - pair_start)
                pair_start = time.time()
            if progress:
                progress(done, target)
    state_after = machine_state()
    rows = {n: r for n, r in rows.items() if len(r["base"]) == done}
    results = analyse(rows, alpha, min_effect, margin)
    cov = coverage(seen, rows, [b["name"] for b in results], done)
    notes = state_changes(state_before, state_after)
    cov_note = coverage_note(cov, parity=margin is not None)
    if cov_note:
        notes.append(cov_note)
    if budget_minutes and results and done < default_blocks(len(results), alpha):
        notes.append(f"The {budget_minutes:g}-minute budget fit {done} runs, fewer than the default "
                     f"{default_blocks(len(results), alpha)} for {len(results)} benchmarks, so only large changes can be "
                     "flagged. Shorten each suite run (docs/COST.md) or raise the budget.")
    measured = {n: rows[n] for n in cov["compared"]}  # diagnostics need positive values on every run
    order_fx = order_effects(measured, order_log, min_effect)
    for name, fx in sorted(order_fx.items()):
        if fx["flagged"]:
            notes.append(f"Order effect on `{name}`: it runs {abs(fx['effect']) * 100:.1f}% "
                         f"{'slower' if fx['effect'] > 0 else 'faster'} when it goes second (p={fx['p']:.3g}). "
                         "Counterbalanced order keeps the verdict unbiased, but the interval is wider than it needs to be; "
                         "raise --warmup or make each run start from the same state.")
    bimodal: list[tuple[str, str, float]] = []
    drifted: list[tuple[str, float]] = []
    for name, r in sorted(measured.items()):
        sec = _seconds(r["unit"])
        if sec and not r["bigger_is_better"] and st.median(r["base"]) * sec < 0.5e-9:
            notes.append(f"`{name}` reports under 0.5 ns per iteration, less than one CPU cycle: the compiler probably "
                         "removed the work. Use black_box / DoNotOptimize / blackhole. See cpu.timing.")
        for side in ("base", "head"):
            gap = bimodal_split(r[side])
            if gap is not None:
                bimodal.append((name, side, gap))
                break
        dr = drift(r["base"])
        if dr is not None and abs(dr) > max(0.05, 5 * min_effect):
            drifted.append((name, dr))
    notes += _quality_notes(bimodal, drifted)
    floor = min_blocks(len(results), alpha)
    if results and done < floor:
        notes.append(f"{done} runs is too few to flag anything across {len(results)} benchmarks at alpha {alpha:g}; "
                     f"use at least {floor} (aim for {default_blocks(len(results), alpha)}).")
    sizing = None
    if aa and results:
        plan_blocks = max(done, default_blocks(len(results), alpha))
        found = detectable({n: dict(measured[n]) for n in measured}, plan_blocks, alpha)
        known = sorted(v for v in found.values() if v is not None)
        sizing = {"blocks": plan_blocks, "power": 0.8, "alpha": alpha, "benchmarks": found,
                  "median": st.median(known) if known else None, "undetectable": sum(v is None for v in found.values()),
                  "noise_pairs": done}
    counts = {v: sum(r["verdict"] == v for r in results) for v in ("slower", "faster", "below-threshold", "no-detectable-difference")}
    return {
        "schema": SCHEMA_BENCH, "tool": formats.tool(), "created_at": formats.now(),
        "suite": {"tool": tool, "command": cmd, "output": output, "setup": setup},
        "refs": shas, "mode": "aa" if aa else "ab",
        "design": {"blocks": done, "warmup_rounds": warmup, "seed": seed, "alpha": alpha, "min_effect": min_effect,
                   "ci_method": "sign_test_exact", "correction": "holm", "max_minutes": max_minutes,
                   "min_blocks": floor, "order": "counterbalanced_pairs", "cpus": _pinned, "margin": margin,
                   "python_src_path": python_src_used,
                   "budget_minutes": budget_minutes,
                   "measure_seconds": round(time.time() - measure_start, 3) if done else 0.0},
        "machine": {"before": state_before, "after": state_after}, "order_effects": order_fx,
        "env": env,
        "host": {"os": (env.get("os") or {}).get("system"), "cpu": (env.get("cpu") or {}).get("model"), "grade": env.get("grade")},
        "elapsed_seconds": round(time.time() - started, 3),
        "counts": counts, "notes": notes, "benchmarks": results, "detectable": sizing, "order": order_log,
        "parity": suite_parity(results, margin, unmeasured(cov)), "coverage": cov,
        "raw": {n: {"base": r["base"], "head": r["head"]} for n, r in rows.items()},
    }



NOTE_GROUP = 3  # more benchmarks than this with the same note become one note listing them


def _quality_notes(bimodal: list[tuple[str, str, float]], drifted: list[tuple[str, float]]) -> list[str]:
    """Bimodal and drift notes: one per benchmark when there are few, one grouped note each when there are many
    (a 116-benchmark suite printed 21 separate notes in the field test)."""
    out = []
    why_bimodal = ("(JIT tiers, GC, cache or core placement). The sign test stays valid but loses power, and the "
                   "median can jump between modes; find what picks the mode before trusting small changes.")
    why_drift = "Pairing cancels slow drift, but check for warm-up, thermal or background load."
    if len(bimodal) > NOTE_GROUP:
        listed = ", ".join(f"`{n}` ({side}, {gap * 100:.0f}%)" for n, side, gap in sorted(bimodal, key=lambda x: -x[2]))
        out.append(f"{len(bimodal)} benchmarks are bimodal, their runs falling in two clusters (side, gap): {listed}. "
                   + why_bimodal)
    else:
        out += [f"`{n}` is bimodal on the {side} side: its runs fall in two clusters {gap * 100:.0f}% apart " + why_bimodal
                for n, side, gap in bimodal]
    if len(drifted) > NOTE_GROUP:
        listed = ", ".join(f"`{n}` ({dr * 100:+.1f}%)" for n, dr in sorted(drifted, key=lambda x: -abs(x[1])))
        out.append(f"{len(drifted)} benchmarks drifted from the first half of the run to the second (base side): {listed}. "
                   + why_drift)
    else:
        out += [f"`{n}` drifted {dr * 100:+.1f}% from the first half of the run to the second (base side). " + why_drift
                for n, dr in drifted]
    return out


def _seconds(unit: str) -> float | None:
    """Seconds per unit for time units such as 'ns/iter', 'us', 'ms/op'; None for anything else."""
    head = unit.split("/")[0].strip().lower().replace("µ", "u")
    return {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12}.get(head)


def order_effects(rows: dict[str, dict[str, Any]], order_log: list[list[str]], min_effect: float = 0.01,
                  alpha: float = 0.01) -> dict[str, dict[str, Any]]:
    """Per benchmark, does running second change the result? Compares the log-ratios of head-second blocks with
    base-second blocks: their median difference is twice the carryover. Exact two-sided permutation test over
    the labels (all splits up to 2**16, else 20,000 random ones with a fixed seed). Flagged when p < alpha,
    Bonferroni across the suite, and the effect is at least min_effect."""
    out: dict[str, dict[str, Any]] = {}
    head_second = [o == ["base", "head"] for o in order_log]
    for name, r in rows.items():
        sign = -1 if r["bigger_is_better"] else 1  # in log time: positive means slower
        lr = [sign * math.log(h / b) for b, h in zip(r["base"], r["head"])]
        n2 = sum(head_second[: len(lr)])
        if min(n2, len(lr) - n2) < 3:
            continue

        def stat(mask: Sequence[bool], lr: list[float] = lr) -> float:
            a = [x for x, m in zip(lr, mask) if m]
            b = [x for x, m in zip(lr, mask) if not m]
            return (st.median(a) - st.median(b)) / 2

        observed = stat(head_second[: len(lr)])
        idx = range(len(lr))
        if math.comb(len(lr), n2) <= 2**16:
            masks: Any = ([i in c for i in idx] for c in itertools.combinations(idx, n2))
        else:
            rng = random.Random(0)
            masks = ([i in c for i in idx] for c in (set(rng.sample(idx, n2)) for _ in range(20000)))
        total = extreme = 0
        for m in masks:
            total += 1
            extreme += abs(stat(m)) >= abs(observed) - 1e-12
        p = extreme / total
        effect = math.exp(observed) - 1  # positive: the benchmark is slower when it runs second
        out[name] = {"effect": effect, "p": p,
                     "flagged": p * len(rows) < alpha and abs(effect) >= min_effect}
    return out


def detectable(raw: dict[str, dict[str, Any]], blocks: int, alpha: float = 0.05, target: float = 0.8, sims: int = 1000,
               seed: int = 1) -> dict[str, float | None]:
    """Per benchmark, the smallest change a `blocks`-run comparison would flag `target` of the time, from A/A noise.

    raw: {name: {"base", "head", "bigger_is_better"}} from an A/A run. The paired log-ratios, centred, are the
    noise model. Each simulated comparison resamples `blocks` of them, adds the effect, and counts as a
    detection when the sign test passes Holm's first step (p * m < alpha), which is exactly the bar for a
    suite where one benchmark changed. The same draws are reused across effects, so power rises
    monotonically with the effect and a bisection finds the threshold. None: not detectable even at +100%.
    """
    m = len(raw)
    out: dict[str, float | None] = {}
    for i, (name, r) in enumerate(sorted(raw.items())):
        sign = -1 if r["bigger_is_better"] else 1
        logs = [sign * math.log(h / b) for b, h in zip(r["base"], r["head"])]
        centre = st.median(logs)
        noise = [x - centre for x in logs]
        rng = random.Random(seed + i)
        draws = [[rng.choice(noise) for _ in range(blocks)] for _ in range(sims)]

        def power(effect: float, draws: list[list[float]] = draws) -> float:
            shift = math.log1p(effect)
            return sum(sign_p([x + shift for x in d]) * m < alpha for d in draws) / sims

        lo, hi = 0.0, 1.0
        if power(hi) < target:
            out[name] = None
            continue
        for _ in range(30):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if power(mid) >= target else (mid, hi)
        out[name] = hi
    return out


def rescore(r: dict[str, Any]) -> list[dict[str, Any]]:
    """Recompute every verdict from a bench record's own raw values and design. Pure: same record, same output.

    `rescore(r) == r["benchmarks"]` is how a reader checks a published result without rerunning it.
    """
    meta = {b["name"]: b for b in r["benchmarks"]}
    rows = {n: {"unit": meta[n]["unit"], "bigger_is_better": meta[n]["bigger_is_better"], "base": v["base"], "head": v["head"]}
            for n, v in r["raw"].items() if n in meta}
    return analyse(rows, r["design"]["alpha"], r["design"]["min_effect"], r["design"].get("margin"))


_TIME_UNITS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "µs": 1e-6, "ns": 1e-9}
_SCALE = ((1.0, "s"), (1e-3, "ms"), (1e-6, "µs"), (1e-9, "ns"))


def _fmt(v: float, unit: str) -> str:
    """Time values in the most readable unit (0.0008505 s -> 850.5 µs); keeps any per-thing suffix (ns/iter)."""
    base, _, per = unit.partition("/")
    if base in _TIME_UNITS and v > 0:
        secs = v * _TIME_UNITS[base]
        factor, name = next(((f, n) for f, n in _SCALE if secs >= f), _SCALE[-1])
        return f"{secs / factor:.4g} {name}" + (f"/{per}" if per else "")
    return f"{v:.4g} {unit}"


DETECTABLE_ROWS = 10


def render(r: dict[str, Any]) -> str:
    c, d = r["counts"], r["design"]
    what = "base against itself (A/A)" if r["mode"] == "aa" else f"base {r['refs']['base'][:10]} vs PR {r['refs']['head'][:10]}"
    head = (f"**benchsane:** {c['slower']} slower, {c['faster']} faster, {c['no-detectable-difference'] + c['below-threshold']} "
            f"with no real change, from {d['blocks']} interleaved runs of {what}.")
    order = {"slower": 0, "faster": 1, "below-threshold": 2, "no-detectable-difference": 3}
    lines = [head, "", "| Benchmark | Base | PR | Change | Interval | Verdict |", "|---|---:|---:|---:|---:|---|"]
    for b in sorted(r["benchmarks"], key=lambda x: (order[x["verdict"]], x["name"])):
        sign = -1 if b["bigger_is_better"] else 1
        chg = (b["ratio"] ** sign - 1) * 100  # the change in the unit's own direction, on the same scale as the interval
        lo, hi = sorted(((b["ci"][0] ** sign) - 1, (b["ci"][1] ** sign) - 1))
        lines.append(f"| `{b['name']}` | {_fmt(b['base_median'], b['unit'])} | {_fmt(b['head_median'], b['unit'])} | {chg:+.1f}% | "
                     f"{lo * 100:+.1f}% to {hi * 100:+.1f}% | {b['verdict']} |")
    z = r.get("detectable")
    if z:
        med = "n/a" if z["median"] is None else f"{z['median'] * 100:.1f}%"
        lines += ["", f"**Detectable on this runner:** with {z['blocks']} runs, a single benchmark that changes by about {med} "
                  f"(median across the suite) would be flagged {round(z['power'] * 100)}% of the time, at a {z['alpha'] * 100:g}% "
                  f"suite-wide false-alarm rate." + (f" {z['undetectable']} benchmark(s) are too noisy to flag even a 2x change."
                                                      if z["undetectable"] else ""),
                  "", "| Benchmark | Smallest change caught 80% of the time |", "|---|---:|"]
        # Noisiest first: those are the ones to fix. A long suite lists only the top DETECTABLE_ROWS here; bench.json has all.
        ranked = sorted(z["benchmarks"].items(), key=lambda kv: (kv[1] is not None, -(kv[1] or 0), kv[0]))
        for n, v in ranked[:DETECTABLE_ROWS]:
            lines.append(f"| `{n}` | {'not detectable' if v is None else f'{v * 100:.1f}%'} |")
        if len(ranked) > DETECTABLE_ROWS:
            rest = ranked[DETECTABLE_ROWS][1]
            bound = "some not detectable" if rest is None else f"each at or under {rest * 100:.1f}%"
            lines.append(f"| {len(ranked) - DETECTABLE_ROWS} more, {bound} | see `detectable` in bench.json |")
        lines += ["", (f"Estimated by resampling the {z['noise_pairs']} A/A pairs per benchmark; with few pairs this is rough, "
                       "so treat it as a guide and re-measure with more runs.")]
    par = r.get("parity")
    if par:
        m = par["margin"] * 100
        lines += ["", (f"**Parity within ±{m:g}%:** shown for the whole suite: every benchmark's {round((1 - d['alpha']) * 100)}% "
                       f"interval lies inside ±{m:g}%." if par["verdict"] == "within" else
                       f"**Parity within ±{m:g}%:** not shown. {par['within']} of {len(r['benchmarks'])} benchmarks are within, "
                       f"{par['beyond']} are past the margin, {par['inconclusive']} need more runs to tell"
                       + (f", and {par['unmeasured']} base benchmark(s) weren't measured (see the note below)."
                          if par.get("unmeasured") else ".")),
                  "", "| Benchmark | Parity interval | Within ±" + f"{m:g}%? |", "|---|---:|---|"]
        for b in sorted(r["benchmarks"], key=lambda x: (["beyond", "inconclusive", "within"].index(x["parity"]["verdict"]), x["name"])):
            sign = -1 if b["bigger_is_better"] else 1
            lo, hi = sorted(((b["parity"]["ci"][0] ** sign) - 1, (b["parity"]["ci"][1] ** sign) - 1))
            lines.append(f"| `{b['name']}` | {lo * 100:+.1f}% to {hi * 100:+.1f}% | {b['parity']['verdict']} |")
        lines += ["", (f"A benchmark is within when its {round((1 - d['alpha']) * 100)}% interval lies inside the margin (two "
                       f"one-sided sign tests at {d['alpha'] * 50:g}% each). The suite is within only if every benchmark is, so "
                       f"the suite claim is wrong at most {d['alpha'] * 50:g}% of the time, whatever the suite size.")]
    for note in r.get("notes", []):
        lines += ["", f"> **Note:** {note}"]
    method = (f"Exact sign-test intervals ({round((1 - d['alpha']) * 100)}%), Holm-corrected across {len(r['benchmarks'])} benchmarks; "
              f"changes under {d['min_effect'] * 100:g}% count as no real change. "
              f"{'Order counterbalanced in pairs. ' if d.get('order') == 'counterbalanced_pairs' else ''}"
              f"{'Pinned to CPUs ' + ','.join(map(str, d['cpus'])) + '. ' if d.get('cpus') else ''}"
              f"{'Each side imported its own src/ (put first on PYTHONPATH). ' if d.get('python_src_path') else ''}Host: {r['host'].get('cpu') or 'unknown CPU'}, "
              f"{r['host'].get('os') or ''}, grade {r['host'].get('grade')}.")
    lines += ["", method + " A verdict of no-detectable-difference means any change lies inside the interval shown, "
              "not that there is none; more runs narrow it.", ""]
    return "\n".join(lines)
