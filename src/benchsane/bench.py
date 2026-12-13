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


def analyse(rows: dict[str, dict[str, Any]], alpha: float = 0.05, min_effect: float = 0.01) -> list[dict[str, Any]]:
    """rows: {name: {"unit", "bigger_is_better", "base": [...], "head": [...]}} with paired lists. Returns per-benchmark results."""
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


def _run_suite(cmd: str, cwd: str, output: str, tool: str, timeout: float | None = None) -> list[dict[str, Any]]:
    path = os.path.join(cwd, output)
    if os.path.exists(path):
        os.remove(path)
    env = suite_env(cwd)
    proc = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True, env=env)
    try:
        _out, err = proc.communicate(timeout=timeout or None)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # the whole group: the shell and the suite it started
        except (ProcessLookupError, PermissionError):
            pass
        proc.communicate()
        raise RuntimeError(f"benchmark command ran longer than {timeout:g} s in {cwd} and was stopped; "
                           "raise --timeout (Action: timeout) if a single suite run really takes this long") from None
    p = subprocess.CompletedProcess(cmd, proc.returncode, _out, err)
    if p.returncode != 0:
        hint = (" (benchsane put this checkout's src/ first on PYTHONPATH so each side imports its own code; "
                "if the package needs a build, build it in each checkout with setup)") if env else ""
        raise RuntimeError(f"benchmark command exited {p.returncode} in {cwd}{hint}: {p.stderr[-500:]}")
    if not os.path.exists(path):
        raise RuntimeError(f"benchmark command didn't write {output}")
    with open(path, encoding="utf-8", errors="replace") as f:
        return suites.parse(tool, f.read())


def run_bench(tool: str, cmd: str, output: str, base: str, head: str = "HEAD", runs: int | None = None, setup: str | None = None,
              warmup: int = 1, max_minutes: float | None = None, aa: bool = False, seed: int | None = None,
              alpha: float = 0.05, min_effect: float = 0.01, repo: str = ".",
              progress: Callable[[int, int], None] | None = None, cpus: set[int] | None = None,
              timeout: float | None = 3600, _pinned: list[int] | None = None) -> dict[str, Any]:
    if cpus:
        if sys.platform != "linux":  # sched_setaffinity is Linux-only; also how mypy narrows it on macOS
            raise RuntimeError("--cpus is only supported on Linux")
        saved = os.sched_getaffinity(0)
        os.sched_setaffinity(0, cpus)  # the suite's processes inherit it
        try:
            return run_bench(tool, cmd, output, base, head, runs, setup, warmup, max_minutes, aa, seed, alpha, min_effect,
                             repo, progress, timeout=timeout, _pinned=sorted(cpus))
        finally:
            os.sched_setaffinity(0, saved)
    seed = seed if seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    refs = {"base": base, "head": base if aa else head}
    env = capture()
    state_before = machine_state()
    started = time.time()
    rows: dict[str, dict[str, Any]] = {}
    order_log: list[list[str]] = []
    target = runs
    with worktrees(refs, setup, repo, env_for=suite_env) as (_root, shas, dirs):
        python_src_used = any(python_src(d) is not None for d in dirs.values())
        for _ in range(warmup):
            for arm in ("base", "head"):
                _run_suite(cmd, dirs[arm], output, tool, timeout)
        done = 0
        while target is None or done < target:
            if (max_minutes and done % 2 == 0 and done >= max(6, min_blocks(len(rows), alpha))
                    and time.time() - started > max_minutes * 60):  # stop only between complete pairs
                break
            if done % 2 == 0:  # a fresh pair: pick its first block's order at random
                order = ["base", "head"]
                rng.shuffle(order)
            else:  # the pair's second block runs the other way round
                order = order_log[-1][::-1]
            got = {arm: {b["name"]: b for b in _run_suite(cmd, dirs[arm], output, tool, timeout)} for arm in order}
            if target is None:
                target = default_blocks(len(set(got["base"]) & set(got["head"])), alpha)
            for name in set(got["base"]) & set(got["head"]):
                b = got["base"][name]
                r = rows.setdefault(name, {"unit": b["unit"], "bigger_is_better": b["bigger_is_better"], "base": [], "head": []})
                if len(r["base"]) == done:  # only keep benchmarks seen in every block so far, so pairs stay aligned
                    r["base"].append(b["value"])
                    r["head"].append(got["head"][name]["value"])
            done += 1
            order_log.append(order)
            if progress:
                progress(done, target)
    state_after = machine_state()
    rows = {n: r for n, r in rows.items() if len(r["base"]) == done}
    results = analyse(rows, alpha, min_effect)
    notes = state_changes(state_before, state_after)
    order_fx = order_effects(rows, order_log, min_effect)
    for name, fx in sorted(order_fx.items()):
        if fx["flagged"]:
            notes.append(f"Order effect on `{name}`: it runs {abs(fx['effect']) * 100:.1f}% "
                         f"{'slower' if fx['effect'] > 0 else 'faster'} when it goes second (p={fx['p']:.3g}). "
                         "Counterbalanced order keeps the verdict unbiased, but the interval is wider than it needs to be; "
                         "raise --warmup or make each run start from the same state.")
    for name, r in sorted(rows.items()):
        sec = _seconds(r["unit"])
        if sec and not r["bigger_is_better"] and st.median(r["base"]) * sec < 0.5e-9:
            notes.append(f"`{name}` reports under 0.5 ns per iteration, less than one CPU cycle: the compiler probably "
                         "removed the work. Use black_box / DoNotOptimize / blackhole. See cpu.timing.")
        for side in ("base", "head"):
            gap = bimodal_split(r[side])
            if gap is not None:
                notes.append(f"`{name}` is bimodal on the {side} side: its runs fall in two clusters {gap * 100:.0f}% apart "
                             "(JIT tiers, GC, cache or core placement). The sign test stays valid but loses power, and the "
                             "median can jump between modes; find what picks the mode before trusting small changes.")
                break
        dr = drift(r["base"])
        if dr is not None and abs(dr) > max(0.05, 5 * min_effect):
            notes.append(f"`{name}` drifted {dr * 100:+.1f}% from the first half of the run to the second (base side). "
                         "Pairing cancels slow drift, but check for warm-up, thermal or background load.")
    floor = min_blocks(len(results), alpha)
    if results and done < floor:
        notes.append(f"{done} runs is too few to flag anything across {len(results)} benchmarks at alpha {alpha:g}; "
                     f"use at least {floor} (aim for {default_blocks(len(results), alpha)}).")
    sizing = None
    if aa and results:
        plan_blocks = max(done, default_blocks(len(results), alpha))
        found = detectable({n: dict(rows[n]) for n in rows}, plan_blocks, alpha)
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
                   "min_blocks": floor, "order": "counterbalanced_pairs", "cpus": _pinned,
                   "python_src_path": python_src_used},
        "machine": {"before": state_before, "after": state_after}, "order_effects": order_fx,
        "env": env,
        "host": {"os": (env.get("os") or {}).get("system"), "cpu": (env.get("cpu") or {}).get("model"), "grade": env.get("grade")},
        "elapsed_seconds": round(time.time() - started, 3),
        "counts": counts, "notes": notes, "benchmarks": results, "detectable": sizing, "order": order_log,
        "raw": {n: {"base": r["base"], "head": r["head"]} for n, r in rows.items()},
    }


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
    return analyse(rows, r["design"]["alpha"], r["design"]["min_effect"])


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


def render(r: dict[str, Any]) -> str:
    c, d = r["counts"], r["design"]
    what = "base against itself (A/A)" if r["mode"] == "aa" else f"base {r['refs']['base'][:10]} vs PR {r['refs']['head'][:10]}"
    head = (f"**benchsane:** {c['slower']} slower, {c['faster']} faster, {c['no-detectable-difference'] + c['below-threshold']} "
            f"with no real change, from {d['blocks']} interleaved runs of {what}.")
    order = {"slower": 0, "faster": 1, "below-threshold": 2, "no-detectable-difference": 3}
    lines = [head, "", "| Benchmark | Base | PR | Change | Interval | Verdict |", "|---|---:|---:|---:|---:|---|"]
    for b in sorted(r["benchmarks"], key=lambda x: (order[x["verdict"]], x["name"])):
        sign = -1 if b["bigger_is_better"] else 1
        chg = (b["ratio"] - 1) * 100 * sign  # report the change in the unit's own direction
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
        for n, v in sorted(z["benchmarks"].items(), key=lambda kv: (kv[1] is None, kv[1] or 0, kv[0])):
            lines.append(f"| `{n}` | {'not detectable' if v is None else f'{v * 100:.1f}%'} |")
        lines += ["", f"Estimated by resampling the {z['noise_pairs']} A/A pairs per benchmark; with few pairs this is rough, "
                  "so treat it as a guide and re-measure with more runs."]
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
