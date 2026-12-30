#!/usr/bin/env python3
"""Score merge-replay results. Usage: PYTHONPATH=src python3 studies/merge-replay/score.py RESULTS_DIR

RESULTS_DIR holds one folder per comparison, as the replay workflow uploads them. DESIGN.md defines the measures.
"""
import collections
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
