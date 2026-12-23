# SPDX-License-Identifier: Apache-2.0
"""Keep the regression ledger in the repository itself, as git notes, and check it at release time.

`benchsane ledger append RUN` turns one `bench` run of a merged change into a ledger entry (benchsane.ledger-entry/v1,
see ledger.py) and stores it as a note on the run's head commit under refs/notes/benchsane. Notes travel with the
repository once pushed (`git push origin refs/notes/benchsane`) and need no server.

`benchsane ledger status --since REF` walks first-parent history from REF to HEAD, collects the entries, and adds them
up per benchmark. Per benchmark, an entry's base must be the previous entry's head (or REF for the first), so entries
tile history and their changes telescope. A merge that was never measured leaves a gap: the drift then covers less than
the whole range, so the gap is reported and, with --fail-over-budget, fails the check unless --allow-gaps is given.

The check is meant to run once per release. Checking after every merge and acting on the first alarm raises the
false-alarm rate well above alpha (journal/decisions.md, 2026-12-14).
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

from . import ledger, runrecord

NOTES_REF = "refs/notes/benchsane"


def _git(args: list[str], repo: str, data: str | None = None, env: dict[str, str] | None = None) -> str:
    return subprocess.run(["git", *args], cwd=repo, input=data, check=True, capture_output=True, text=True, env=env).stdout


def _identity_env(repo: str) -> dict[str, str] | None:
    """An identity for the notes commit when git has none, as on CI runners; None keeps the user's own."""
    try:
        for var in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
            _git(["var", var], repo)
    except subprocess.CalledProcessError:
        name, email = "benchsane", "noreply@benchsane.invalid"
        return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
    return None


def rev(ref: str, repo: str = ".") -> str:
    try:
        return _git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], repo).strip()
    except subprocess.CalledProcessError:
        raise ValueError(f"{ref!r} is not a commit in this repository") from None


def load_run(path: str) -> tuple[dict[str, Any], str | None, dict[str, Any] | None]:
    """A bench record from a run directory (verified, with its run id and manifest) or a bench.json file."""
    if os.path.isdir(path):
        check = runrecord.verify(path)
        if not check["ok"]:
            raise ValueError(f"{path} doesn't verify: " + "; ".join(check["problems"]))
        with open(os.path.join(path, "bench.json"), encoding="utf-8") as f:
            record = json.load(f)
        with open(os.path.join(path, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        return record, check["run_id"], manifest
    with open(path, encoding="utf-8") as f:
        return json.load(f), None, None


def context(manifest: dict[str, Any] | None) -> dict[str, Any] | None:
    """What the entry was measured on, to warn when it changes between entries (runner image, instance, Python)."""
    if not manifest:
        return None
    gh = manifest.get("ci", {}).get("github", {})
    host = manifest.get("host", {})
    return {"image": gh.get("ImageOS") and f"{gh.get('ImageOS')} {gh.get('ImageVersion', '')}".strip(),
            "runner_arch": gh.get("RUNNER_ARCH"), "instance": host.get("dmi_product"), "python": host.get("python")}


def append(path: str, repo: str = ".", force: bool = False) -> dict[str, Any]:
    """Store the entry for a bench run as a note on its head commit. Returns the entry."""
    record, run_id, manifest = load_run(path)
    e = ledger.entry(record, run_id)
    e["context"] = context(manifest)
    base, head = rev(e["refs"]["base"], repo), rev(e["refs"]["head"], repo)
    if base == head:
        raise ValueError("base and head are the same commit; a ledger entry measures a change")
    try:
        _git(["merge-base", "--is-ancestor", base, head], repo)
    except subprocess.CalledProcessError:
        raise ValueError(f"base {base[:12]} is not an ancestor of head {head[:12]}") from None
    if read(head, repo) is not None and not force:
        raise ValueError(f"{head[:12]} already has a ledger entry; use --force to replace it")
    _git(["notes", f"--ref={NOTES_REF}", "add", "-f", "-F", "-", head], repo, data=json.dumps(e, sort_keys=True) + "\n",
         env=_identity_env(repo))
    return e


def read(commit: str, repo: str = ".") -> dict[str, Any] | None:
    try:
        text = _git(["notes", f"--ref={NOTES_REF}", "show", commit], repo)
    except subprocess.CalledProcessError:
        return None
    e = json.loads(text)
    if not isinstance(e, dict) or e.get("schema") != ledger.SCHEMA_ENTRY:
        raise ValueError(f"the note on {commit[:12]} is not a {ledger.SCHEMA_ENTRY} entry")
    return e


def _noted(repo: str) -> set[str]:
    try:
        out = _git(["notes", f"--ref={NOTES_REF}", "list"], repo)
    except subprocess.CalledProcessError:
        return set()
    return {line.split()[1] for line in out.splitlines() if line.strip()}


def collect(since: str, until: str = "HEAD", repo: str = ".") -> dict[str, Any]:
    """Entries on first-parent history in (since, until], oldest first, with per-benchmark chains and gaps."""
    start, end = rev(since, repo), rev(until, repo)
    try:
        _git(["merge-base", "--is-ancestor", start, end], repo)
    except subprocess.CalledProcessError:
        raise ValueError(f"{since} is not an ancestor of {until}") from None
    path = _git(["rev-list", "--first-parent", "--reverse", f"{start}..{end}"], repo).split()
    position = {start: 0} | {c: i + 1 for i, c in enumerate(path)}
    noted = _noted(repo)
    entries = []
    for c in path:
        if c in noted and (e := read(c, repo)) is not None:
            e["commit"] = c
            entries.append(e)
    last: dict[str, str] = {}  # benchmark -> head of its last entry
    used: dict[str, list[dict[str, Any]]] = {}
    gaps: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for e in entries:
        base = rev(e["refs"]["base"], repo)
        for name in e["benchmarks"]:
            prev = last.get(name, start)
            if base != prev:
                if base not in position or position[base] < position[prev]:
                    # The entry reaches back past the last measured point (or outside the range): it would double
                    # count or include changes from before `since`, so it is left out.
                    skipped.append({"benchmark": name, "commit": e["commit"], "base": base})
                    continue
                gaps.append({"benchmark": name, "from": prev, "to": base,
                             "commits": position[base] - position[prev]})
            used.setdefault(name, []).append(e)
            last[name] = e["commit"]
    names = sorted(set(last) | {n for e in entries for n in e["benchmarks"]})
    for name in names:
        prev = last.get(name, start)
        if prev != end:
            gaps.append({"benchmark": name, "from": prev, "to": end, "commits": position[end] - position[prev]})
    contexts = {json.dumps(e.get("context"), sort_keys=True) for e in entries if e.get("context")}
    return {"since": start, "until": end, "merges": len(path), "entries": entries, "chains": used, "gaps": gaps,
            "skipped": skipped, "contexts": len(contexts)}


def status(since: str, until: str = "HEAD", repo: str = ".", alpha: float = 0.05,
           budget: float | None = None) -> dict[str, Any]:
    c = collect(since, until, repo)
    rows = []
    if c["chains"]:
        per_bench = []
        for name, chain in c["chains"].items():
            for e in chain:
                per_bench.append({"benchmarks": {name: e["benchmarks"][name]}})
        rows = ledger.status(per_bench, alpha, budget)["benchmarks"]
        for r in rows:
            r["first"] = c["chains"][r["name"]][0]["commit"]
            r["last"] = c["chains"][r["name"]][-1]["commit"]
            r["top"] = sorted(({"commit": e["commit"], "d": e["benchmarks"][r["name"]]["d"]}
                               for e in c["chains"][r["name"]]), key=lambda x: -x["d"])[:3]
    return {"schema": "benchsane.ledger-status/v1", "since": c["since"], "until": c["until"], "merges": c["merges"],
            "entries": len(c["entries"]), "alpha": alpha, "budget": budget, "benchmarks": rows,
            "slower": [r["name"] for r in rows if r["slower"]],
            "over_budget": [r["name"] for r in rows if r.get("over_budget")] if budget is not None else None,
            "gaps": c["gaps"], "skipped": c["skipped"], "contexts": c["contexts"]}


def _pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def render(s: dict[str, Any]) -> str:
    lines = [(f"**benchsane ledger: {s['since'][:12]}..{s['until'][:12]}**, {s['merges']} first-parent commit(s), "
              f"{s['entries']} with an entry."), ""]
    if not s["benchmarks"]:
        lines.append("No ledger entries in this range. Record them with `benchsane ledger append RUN_DIR` after each merge.")
    else:
        budget = s["budget"]
        lines.append("| benchmark | entries | drift | 95% CI | slower | " + ("over budget |" if budget is not None else ""))
        lines.append("|---|---|---|---|---|" + ("---|" if budget is not None else ""))
        for r in s["benchmarks"]:
            row = (f"| {r['name']} | {r['entries']} | {_pct(r['drift'])} | {_pct(r['ci'][0])} to {_pct(r['ci'][1])} | "
                   f"{'yes' if r['slower'] else 'no'} (p={r['p_slower_holm']:.3g}) |")
            if budget is not None:
                row += f" {'yes' if r['over_budget'] else 'no'} (p={r['p_over_budget_holm']:.3g}) |"
            lines.append(row)
        lines += ["", "Drift is worse-is-positive: + means slower (or lower throughput). p-values are Holm-adjusted."]
        if budget is not None:
            lines.append(f"Budget: {budget * 100:g}% over the range; over budget means the drift is above it at "
                         f"{s['alpha'] * 100:g}% significance.")
        for r in s["benchmarks"]:
            if r["slower"]:
                worst = ", ".join(f"{t['commit'][:12]} ({_pct(t['d'])})" for t in r["top"])
                lines.append(f"- {r['name']}: largest contributions {worst}")
    if s["gaps"]:
        lines += ["", (f"**Coverage gaps ({len(s['gaps'])}):** these spans have no entry, so the drift above doesn't "
                       "include them.")]
        lines += [f"- {g['benchmark']}: {g['from'][:12]}..{g['to'][:12]} ({g['commits']} commit(s))" for g in s["gaps"][:20]]
    if s["skipped"]:
        lines += ["", (f"{len(s['skipped'])} entry/benchmark pair(s) left out: their base reaches back past the last "
                       "measured commit or before the range, so they'd double count.")]
    if s["contexts"] > 1:
        lines += ["", (f"Entries were measured in {s['contexts']} different environments (runner image, instance type "
                       "or Python). Each entry compares base and head on one machine, but the same change can cost "
                       "different amounts on different hardware.")]
    return "\n".join(lines)
