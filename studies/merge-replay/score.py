#!/usr/bin/env python3
"""Score merge-replay results. Usage: PYTHONPATH=src python3 studies/merge-replay/score.py RESULTS_DIR

RESULTS_DIR holds one folder per comparison, as the replay workflow uploads them. DESIGN.md defines the measures.
Leave the repeats of single alerts out of it: they are read separately.
"""
import collections
import itertools
import json
import random
import statistics as st
import sys
from pathlib import Path

from benchsane.bench import rescore
from benchsane.stats import wilson

PILOT = {"ozzo-validation", "metro2", "ggc", "go-fsimpl", "typstyle", "jwt-hack", "bigtree", "xgi", "morecantile", "stac-fastapi"}


def load(root):
    for f in sorted(Path(root).glob("**/result.json")):
        bench = f.parent / "run" / "bench.json"
        yield json.loads(f.read_text()), json.loads(bench.read_text()) if bench.exists() else None


def alerts(bench, kinds=("slower", "faster")):
    return [b for b in bench["benchmarks"] if b["verdict"] in kinds]


def median_rule(bench, bar):
    """Any benchmark whose head median is worse than the base median by more than the bar."""
    return any((b["base_median"] / b["head_median"] if b["bigger_is_better"] else b["head_median"] / b["base_median"]) > bar
               for b in bench["benchmarks"])


def caught(bench, size):
    """Make each benchmark worse by `size` in turn; the share of benchmarks for which benchsane then says slower."""
    hits = []
    for b in bench["benchmarks"]:
        raw = bench["raw"][b["name"]]
        factor = 1 / (1 + size) if b["bigger_is_better"] else 1 + size
        changed = {**bench, "raw": {**bench["raw"], b["name"]: {**raw, "head": [v * factor for v in raw["head"]]}}}
        hits.append(next(r["verdict"] for r in rescore(changed) if r["name"] == b["name"]) == "slower")
    return st.mean(hits)


def stored_rule(rows):
    """Alerts against a stored result: the same commit timed in two different jobs, every ordered pair of jobs.

    Returns {project: [pair, ...]}; a pair holds whether the CPU models match and, for medians and for first runs only,
    each benchmark's ratio of current to stored, above 1 when the current one is worse.
    """
    held = collections.defaultdict(list)
    for r, b in rows:
        if b is not None:
            for commit in {r["base"], r["head"]}:
                held[r["project"], commit].append((r, b))
    pairs = collections.defaultdict(list)
    for (project, commit), jobs in held.items():
        for (r1, old), (r2, new) in itertools.permutations(jobs, 2):
            before = "base" if r1["base"] == commit else "head"
            after = "head" if r2["head"] == commit else "base"
            pair = {"same_cpu": old["host"]["cpu"] == new["host"]["cpu"], "median": [], "first run": []}
            bigger = {b["name"]: b["bigger_is_better"] for b in new["benchmarks"]}
            for name in sorted(set(old["raw"]) & set(new["raw"]) & set(bigger)):
                a, z = old["raw"][name][before], new["raw"][name][after]
                for how, x, y in (("median", st.median(a), st.median(z)), ("first run", a[0], z[0])):
                    if x > 0 and y > 0:
                        pair[how].append(x / y if bigger[name] else y / x)
            pairs[project].append(pair)
    return pairs


def report_stored(rows):
    pairs = stored_rule(rows)
    if not pairs:
        return
    print(f"  stored result, same commit in two jobs: {len(pairs)} projects, {sum(map(len, pairs.values()))} ordered pairs, mean of projects")
    rng = random.Random(1)
    for how in ("median", "first run"):
        for bar in (1.10, 1.50, 2.00):
            by_project = {p: st.mean(max(x[how], default=0) > bar for x in xs) for p, xs in pairs.items()}
            boot = sorted(st.mean(by_project[p] for p in rng.choices(sorted(pairs), k=len(pairs))) for _ in range(4000))
            hit = st.mean(st.mean(st.mean(v * 1.1 > bar for v in x[how]) for x in xs if x[how]) for xs in pairs.values())
            cpu = [[max(x[how], default=0) > bar for xs in pairs.values() for x in xs if x["same_cpu"] == want] for want in (True, False)]
            split = ", ".join(f"{label} {st.mean(c):.1%} of {len(c)}" for label, c in zip(("same CPU", "different"), cpu, strict=True) if c)
            print(f"    {how:<10}{bar:4.0%}: false alarms {st.mean(by_project.values()):6.1%} ({boot[100]:.1%} to {boot[3899]:.1%}); "
                  f"10% slowdowns caught {hit:.1%}; {split}")
    print("    by project, median at 110%:", ", ".join(f"{p} {st.mean(max(x['median'], default=0) > 1.1 for x in xs):.0%}" for p, xs in sorted(pairs.items())))


def share(label, flags):
    if flags:
        lo, hi = wilson(sum(flags), len(flags))
        print(f"  {label:<46}{sum(flags):>4} of {len(flags):<4} {sum(flags) / len(flags):6.1%}  ({lo:.1%} to {hi:.1%})")


def report(title, rows):
    print(f"\n{title}: {len({r['project'] for r, _ in rows})} projects, {len(rows)} comparisons")
    failed = [r for r, b in rows if b is None]
    print(f"  failed: {len(failed)}", *(f"\n    {r['id']} (exit {r['exit']})" for r in failed))
    for kind in ("same", "merge", "release"):
        done = [(r, b) for r, b in rows if b is not None and r["kind"] == kind]
        share(f"{kind}: any alert", [bool(alerts(b)) for _, b in done])
        share(f"{kind}: a slower alert", [bool(alerts(b, ("slower",))) for _, b in done])
        for bar in (1.05, 1.10):
            share(f"{kind}: median rule at {bar:.0%}", [median_rule(b, bar) for _, b in done])
    same = collections.defaultdict(list)
    for r, b in rows:
        if b is not None and r["kind"] == "same":
            same[r["project"]].append(b)
    if same:
        flags = {p: [bool(alerts(b)) for b in bs] for p, bs in same.items()}
        rng = random.Random(1)
        boot = sorted(st.mean(f for p in rng.choices(sorted(flags), k=len(flags)) for f in flags[p]) for _ in range(4000))
        print(f"  identical-code alerts came from {sum(any(f) for f in flags.values())} projects; "
              f"interval from resampling projects {boot[100]:.1%} to {boot[3899]:.1%}")
        print("  share of slowdowns caught in identical-code runs, simulated:")
        table = {p: [st.mean(caught(b, s) for b in bs) for s in (0.05, 0.10)] for p, bs in sorted(same.items())}
        for p, (five, ten) in table.items():
            print(f"    {p:<20} 5%: {five:4.0%}   10%: {ten:4.0%}   ({len(same[p][0]['benchmarks'])} benchmarks)")
        print(f"    mean of projects     5%: {st.mean(v[0] for v in table.values()):4.0%}   10%: {st.mean(v[1] for v in table.values()):4.0%}")
    report_stored(rows)
    print("  every alert:")
    for r, b in rows:
        for a in alerts(b) if b else []:
            print(f"    {r['id']}  {a['name'][-60:]}  {a['verdict']} {a['ratio'] - 1:+.1%} ({a['ci'][0] - 1:+.1%} to {a['ci'][1] - 1:+.1%})")


def main():
    rows = list(load(sys.argv[1]))
    report("New projects", [x for x in rows if x[0]["project"] not in PILOT])
    report("Pilot projects", [x for x in rows if x[0]["project"] in PILOT])
    minutes = sum(r["seconds"] for r, _ in rows) / 60
    print(f"\n{minutes:.0f} minutes of comparisons; CPUs:", dict(collections.Counter(b["host"]["cpu"] for _, b in rows if b)))


if __name__ == "__main__":
    main()
