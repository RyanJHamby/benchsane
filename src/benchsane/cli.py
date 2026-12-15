# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from importlib import resources

from . import __version__
from . import ab as ab_mod
from . import bench as bench_mod
from . import calibrate as calibrate_mod
from . import check as check_mod
from . import claims as claims_mod
from . import plan as plan_mod
from . import referee as referee_mod
from . import runrecord
from . import capture as capture_mod
from . import compare as compare_mod
from . import doctor as doctor_mod
from . import evidence as evidence_mod
from . import formats
from . import kb as kb_mod
from . import ledgerstore
from . import suites

ICON = {"ok": "ok  ", "info": "info", "warn": "WARN", "fail": "FAIL"}


def cmd_doctor(args):
    checks = doctor_mod.run_checks()
    g = doctor_mod.grade(checks)
    if args.json:
        print(json.dumps(doctor_mod.report(checks), indent=1))
    else:
        for c in sorted(checks, key=lambda c: -doctor_mod.ORDER[c.level]):
            print(f"[{ICON[c.level]}] {c.id}: {c.message}")
            if c.fix and c.level in ("warn", "fail"):
                print(f"       fix: {c.fix}")
            if c.card and c.level in ("warn", "fail"):
                print(f"       why: benchsane kb show {c.card}")
        print(f"\nGrade: {g}. {doctor_mod.GRADE_MEANING[g]}")
    if g == "smoke" or (args.strict and g != "clean"):
        return 1
    return 0


def cmd_capture(args):
    text = json.dumps(capture_mod.capture(), indent=1)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"Wrote {args.output}")
    else:
        print(text)
    return 0


def cmd_ab(args):
    if not args.aa and not args.b:
        print("Give -b, or use --aa to measure the noise floor of -a.", file=sys.stderr)
        return 2
    if args.out and os.path.exists(os.path.join(args.out, "samples.json")):
        print(f"{args.out} already has results; choose a new directory.", file=sys.stderr)
        return 2
    cpus = {int(x) for x in args.cpus.split(",")} if args.cpus else None

    progress = _progress

    try:
        r, env = ab_mod.run_ab(args.a, None if args.aa else args.b, runs=args.runs, warmup=args.warmup, seed=args.seed, out=args.out,
                               shell=args.shell, env_pad=args.env_pad, cpus=cpus, min_effect=args.min_effect, redact=args.redact_commands, progress=progress,
                               ci_method=args.ci_method, timeout=args.timeout or None)
    except RuntimeError as e:
        print(f"\nAborted: {e}", file=sys.stderr)
        return 1
    _end_progress()
    if args.json:
        print(json.dumps({k: v for k, v in r.items() if k not in ("samples", "order")}, indent=1))
    else:
        print(ab_mod.render_report(r, env))
    return 0


def _floats(text):
    return tuple(float(x) for x in text.split(",") if x.strip())


def _calibrate_suite(args):
    """calibrate --tool: run the user's own suite A/A and report what it can detect on this runner."""
    if not args.suite_run or not args.output:
        print("calibrate --tool also needs --run (the suite command) and --output (the file it writes).", file=sys.stderr)
        return 2

    progress = _progress

    try:
        r = bench_mod.run_bench(args.tool, args.suite_run, args.output, args.base, runs=args.runs, setup=args.setup,
                                warmup=args.warmup, aa=True, seed=args.seed, progress=progress)
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as e:
        print(f"\nAborted: {e}", file=sys.stderr)
        return 1
    _end_progress()
    md = bench_mod.render(r)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "bench.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)
        with open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8") as f:
            f.write(md)
    print(json.dumps(r, indent=1) if args.json else md)
    return 0 if r["benchmarks"] else 1


def cmd_calibrate(args):
    if args.tool:
        return _calibrate_suite(args)
    args.runs = 30 if args.runs is None else args.runs
    levels = _floats(args.levels)
    n_values = tuple(int(x) for x in _floats(args.n_values))
    if any(not 0 < lv < 1 for lv in levels):
        print("--levels must be between 0 and 1, e.g. 0.95,0.99", file=sys.stderr)
        return 2
    if args.rescore:
        saved = []
        for path in args.rescore:
            with open(path, encoding="utf-8") as f:
                saved.append(json.load(f))
            if saved[-1].get("schema") != calibrate_mod.SCHEMA_CALIBRATION:
                print(f"{path} isn't a benchsane calibration file.", file=sys.stderr)
                return 2
        try:
            merged = calibrate_mod.merge(saved)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 2
        r = calibrate_mod.rescore(merged, levels, args.resamples, n_values, args.ci_method)
        print(json.dumps({k: v for k, v in r.items() if k != "trials"}, indent=1) if args.json else calibrate_mod.render_report(r))
        return 0
    if not args.out:
        print("Give --out DIR for the raw data (or --rescore FILE).", file=sys.stderr)
        return 2
    if os.path.exists(os.path.join(args.out, "calibration.json")):
        print(f"{args.out} already has results; choose a new directory.", file=sys.stderr)
        return 2
    if args.trials < 1 or args.runs < 3:
        print("Use at least 1 trial and 3 blocks.", file=sys.stderr)
        return 2

    def progress(i, n):
        _progress(i, n, "trial")

    kinds = 1 + len(_floats(args.effects))
    total = args.trials * kinds
    est_min = total * args.runs * (2 + 2 * args.warmup / args.runs) * args.target_ms / 1000 / 60 * 1.3
    print(f"{total} trials ({args.trials} per kind x {kinds} kinds), {args.runs} blocks each: roughly "
          f"{est_min:.0f} minutes at --target-ms {args.target_ms:g}. Use --trials 10 for a quick look.", file=sys.stderr)

    try:
        r, env = calibrate_mod.calibrate(trials=args.trials, runs=args.runs, warmup=args.warmup, effects=_floats(args.effects),
                                         target_seconds=args.target_ms / 1000, levels=levels, n_values=n_values, seed=args.seed,
                                         resamples=args.resamples or 2000, out=args.out, progress=progress,
                                         method=args.ci_method or "bootstrap")
    except RuntimeError as e:
        print(f"\nAborted: {e}", file=sys.stderr)
        return 1
    _end_progress()
    print(json.dumps({k: v for k, v in r.items() if k != "trials"}, indent=1) if args.json else calibrate_mod.render_report(r, env))
    return 0


def cmd_compare(args):
    try:
        r = compare_mod.compare(args.baseline, args.candidate, args.select_baseline, args.select_candidate, args.min_effect)
    except (compare_mod.LoadError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(r, indent=1))
    else:
        c = r["comparison"]
        print(f"{formats.VERDICT_TEXT[c['verdict']]} {formats.describe(c)}.")
        print(f"Baseline:  n={c['n_baseline']} median={formats.fmt_value(r['baseline']['summary']['median'])} cv={r['baseline']['summary']['cv'] * 100:.2f}%")
        print(f"Candidate: n={c['n_candidate']} median={formats.fmt_value(r['candidate']['summary']['median'])} cv={r['candidate']['summary']['cv'] * 100:.2f}%")
        print(f"Claim: {r['claim']}")
        for w in r["warnings"]:
            print(f"warning: {w}")
    if args.fail_on_regression and r["comparison"]["verdict"] == "slower":
        return 3
    return 0


def cmd_export(args):
    with open(args.result, encoding="utf-8") as f:
        result = json.load(f)
    if not str(result.get("schema", "")).startswith("benchsane.result/"):
        print(f"{args.result} isn't a benchsane result file (samples.json from `ab`).", file=sys.stderr)
        return 2
    if args.to == "csv":
        print(formats.to_csv(result), end="")
    elif args.to == "bmf":
        print(json.dumps(formats.to_bmf(result, args.name), indent=1))
    elif args.to == "github-benchmark":
        print(json.dumps(formats.to_github_benchmark(result, args.name), indent=1))
    elif args.to == "claim":
        print(result["claim"])
    elif args.to == "evidence":
        env_path = os.path.join(os.path.dirname(os.path.abspath(args.result)), "env.json")
        env = None
        if os.path.exists(env_path):
            with open(env_path, encoding="utf-8") as f:
                env = json.load(f)
        else:
            print(f"warning: no env.json next to {args.result}; the block will carry no host details.", file=sys.stderr)
        print(evidence_mod.render(evidence_mod.from_result(result, env)), end="")
    return 0


def cmd_evidence(args):
    with open(args.file, encoding="utf-8") as f:
        text = f.read()
    try:
        blocks = [json.loads(text)] if text.lstrip().startswith("{") else evidence_mod.find(text)
    except json.JSONDecodeError as e:
        print(f"{args.file} isn't valid JSON: {e.msg}", file=sys.stderr)
        return 2
    if not blocks:
        print(f"No {evidence_mod.FENCE} block found in {args.file}.", file=sys.stderr)
        return 4
    result = None
    if args.samples:
        with open(args.samples, encoding="utf-8") as f:
            result = json.load(f)
    reports = [evidence_mod.verify(b, result) for b in blocks]
    if args.json:
        print(json.dumps(reports, indent=1))
    else:
        for i, (b, r) in enumerate(zip(blocks, reports), 1):
            head = f"Block {i}: " + ("consistent" if r["ok"] else "PROBLEMS")
            print(head + (f" ({'recomputed from samples' if result is not None else 'not recomputed: pass --samples'})" if r["ok"] else ""))
            if b.get("claim"):
                print(f"  claim: {b['claim']}")
            for p in r["problems"]:
                print(f"  problem: {p}")
            for w in r["warnings"]:
                print(f"  warning: {w}")
    return 0 if all(r["ok"] for r in reports) else 1


def _progress(i, n, label="block"):
    """Overwrite one line on a terminal; in CI logs (not a TTY) print about ten lines instead of one run-on line."""
    if sys.stderr.isatty():
        print(f"\r{label} {i}/{n}", end="", file=sys.stderr, flush=True)
    elif i == n or i == 1 or i % max(1, n // 10) == 0:
        print(f"{label} {i}/{n}", file=sys.stderr, flush=True)


def _end_progress():
    if sys.stderr.isatty():
        print(file=sys.stderr)


def cmd_check(args):
    try:
        if args.claim:
            claim = dict(claims_mod.parse_claim(args.claim), text=args.claim)
        else:
            with open(args.claim_from, encoding="utf-8") as f:
                found = claims_mod.extract(f.read())
            if not found:
                print(f"No speed claim found in {args.claim_from}; nothing to check.", file=sys.stderr)
                return 1
            claim = next((c for c in found if c["ratio"] is not None), found[0])
        if args.variants is not None and not 1 <= args.variants <= referee_mod.MAX_VARIANTS:
            raise ValueError(f"--variants must be between 1 and {referee_mod.MAX_VARIANTS}")
        if args.exploration_runs < 1:
            raise ValueError("--exploration-runs must be at least 1")
        calibration = None
        if args.calibration:
            with open(args.calibration, encoding="utf-8") as f:
                calibration = json.load(f)
    except (OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    progress = _progress

    try:
        c = check_mod.run_check(args.cmd, args.base, args.head, claim, runs=args.runs, warmup=args.warmup, setup=args.setup,
                                seed=args.seed, calibration=calibration, out=args.out, progress=progress,
                                timeout=args.timeout or None, variants=args.variants,
                                exploration_runs=args.exploration_runs)
    except (RuntimeError, subprocess.CalledProcessError) as e:
        detail = getattr(e, "stderr", None) or ""
        print(f"\nAborted: {e} {detail.decode(errors='replace') if isinstance(detail, bytes) else detail}".rstrip(), file=sys.stderr)
        return 1
    _end_progress()
    if args.outcomes:
        try:
            referee_mod.append(args.outcomes, referee_mod.outcome(c, args.agent))
        except OSError as e:
            print(f"Error: can't write {args.outcomes}: {e}", file=sys.stderr)
            return 2
    print(json.dumps(c, indent=1) if args.json else check_mod.render(c))
    return 4 if args.fail and c["verdict"] in check_mod.ACCUSING else 0


def cmd_ledger(args):
    try:
        if args.ledger_cmd == "append":
            e = ledgerstore.append(args.run, force=args.force)
            if args.json:
                print(json.dumps(e, indent=1))
            else:
                print(f"Ledger entry on {e['refs']['head'][:12]} (base {e['refs']['base'][:12]}), "
                      f"{len(e['benchmarks'])} benchmark(s). Share it with: git push origin {ledgerstore.NOTES_REF}")
            return 0
        if args.fail_over_budget and args.budget is None:
            raise ValueError("--fail-over-budget needs --budget")
        s = ledgerstore.status(args.since, args.until, alpha=args.alpha, budget=args.budget)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        detail = getattr(e, "stderr", None)
        print(f"Error: {e}{(' ' + detail.strip()) if isinstance(detail, str) and detail.strip() else ''}", file=sys.stderr)
        return 2
    print(json.dumps(s, indent=1) if args.json else ledgerstore.render(s))
    if args.fail_over_budget:
        if s["over_budget"]:
            return 6
        if s["gaps"] and not args.allow_gaps:
            return 7
    return 0


def cmd_outcomes(args):
    try:
        rows = referee_mod.track_records(referee_mod.read(args.file))
    except (OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print("No claim outcomes from calibrated hosts in this file.")
        return 0
    print("| agent | claims | confirmed | no bigger than search alone |\n|---|---|---|---|")
    for r in rows:
        print(f"| {r['agent']} | {r['claims']} | {r['confirmed']} ({r['confirmed_share'] * 100:.0f}%) | {r['no_bigger_than_search']} |")
    return 0


def _parse_cpus(spec):
    from .doctor import _cpu_list
    return set(_cpu_list(spec))


def _fraction(text: str) -> float:
    v = float(text)
    if not 0 < v < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a fraction between 0 and 1 (0.03 means 3%)")
    return v


def cmd_bench(args):
    if args.fail_unless_parity and args.margin is None:
        print("--fail-unless-parity needs --margin", file=sys.stderr)
        return 2
    if args.budget_minutes is not None and args.budget_minutes <= 0:
        print("--budget-minutes must be positive", file=sys.stderr)
        return 2
    progress = _progress
    if args.out and os.path.exists(os.path.join(args.out, "manifest.json")):
        print(f"{args.out} already holds a run; choose a new directory.", file=sys.stderr)
        return 2
    log: list = []

    try:
        r = bench_mod.run_bench(args.tool, args.run, args.output, args.base, args.head, runs=args.runs, setup=args.setup,
                                warmup=args.warmup, max_minutes=args.max_minutes, aa=args.aa, seed=args.seed,
                                alpha=args.alpha, min_effect=args.min_effect, progress=progress,
                                cpus=_parse_cpus(args.cpus) if args.cpus else None, timeout=args.timeout or None,
                                log=log if args.out else None, margin=args.margin, budget_minutes=args.budget_minutes)
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as e:
        detail = getattr(e, "stderr", None) or ""
        print(f"\nAborted: {e} {detail.decode(errors='replace') if isinstance(detail, bytes) else detail}".rstrip(), file=sys.stderr)
        return 1
    _end_progress()
    md = bench_mod.render(r)
    if args.out:
        rid = runrecord.write(args.out, r, log, md)
        md = md.rstrip("\n") + f"\n\nRun `{runrecord.short(rid)}`. Check it with `benchsane verify {args.out}`.\n"
    print(json.dumps(r, indent=1) if args.json else md)
    if not r["benchmarks"]:
        print("No benchmark appeared in every run; nothing to compare.", file=sys.stderr)
        return 1
    if args.fail_on_regression and r["counts"]["slower"]:
        return 3
    return 5 if args.fail_unless_parity and r["parity"]["verdict"] != "within" else 0


def cmd_verify(args):
    if not os.path.isdir(args.run_dir):
        print(f"{args.run_dir} is not a directory", file=sys.stderr)
        return 2
    rep = runrecord.verify(args.run_dir)
    if args.json:
        print(json.dumps(rep, indent=1))
    else:
        for w in rep["warnings"]:
            print(f"warning: {w}")
        for p in rep["problems"]:
            print(f"PROBLEM: {p}")
        print(f"Run {rep['run_id']}: " + ("verified. Hashes, run id, raw outputs and verdicts all match."
                                           if rep["ok"] else f"{len(rep['problems'])} problem(s)."))
    return 0 if rep["ok"] else 1


def cmd_claims(args):
    if args.file == "-":
        text = sys.stdin.read()
    else:
        with open(args.file, encoding="utf-8") as f:
            text = f.read()
    found = claims_mod.extract(text)
    if args.json:
        print(json.dumps(found, indent=1))
    else:
        for c in found:
            size = "no single magnitude" if c["ratio"] is None else f"time ratio {c['ratio']:.3g}" + (" (percent: ambiguous)" if c["basis"] == "ambiguous_percent" else "")
            print(f"- {c['direction']}, {size}: {c['text']}")
        if not found:
            print("No speed claims found.")
    return 0 if found else 1


def cmd_plan(args):
    docs = []
    for path in args.from_files:
        try:
            with open(path, encoding="utf-8") as f:
                docs.append(json.load(f))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Can't read {path}: {e}", file=sys.stderr)
            return 2
    try:
        p = plan_mod.make_plan(docs, args.effect, args.level, args.power, args.max_runs, args.simulations)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(p, indent=1) if args.json else plan_mod.render(p))
    return 0 if p["runs_needed"] is not None else 1


def cmd_schema(args):
    print((resources.files("benchsane") / "schemas" / f"{args.name}.schema.json").read_text(encoding="utf-8"), end="")
    return 0


def cmd_kb(args):
    cards = kb_mod.load_all(args.kb_dir)
    if args.kb_cmd == "show":
        card = cards.get(args.id)
        if not card:
            print(f"Unknown card {args.id!r}. Try: benchsane kb search {args.id}", file=sys.stderr)
            return 2
        print(f"{card.id}: {card.title}\nstatus: {card.status}  tags: {', '.join(card.tags)}")
        if card.source:
            print("source: " + "\n        ".join(card.source.split()))
        print(f"\n{card.body}")
        return 0
    if args.kb_cmd == "tags":
        counts = {}
        for c in cards.values():
            for t in c.tags:
                counts[t] = counts.get(t, 0) + 1
        for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"{n:4} {t}")
        return 0
    query = " ".join(args.query) if args.kb_cmd == "search" else ""
    tags = args.tag or []
    found = kb_mod.search(query, tags, cards, limit=args.limit)
    if args.json:
        print(json.dumps([c.to_dict() for c in found], indent=1))
    else:
        for c in found:
            flag = "" if c.status == "cited" else " (unverified)"
            print(f"{c.id:32} {c.title}{flag}")
        if not found:
            print("No matches.")
    return 0


def cmd_init(args):
    dest = os.path.join(args.dir, "bench")
    os.makedirs(os.path.join(dest, "runs"), exist_ok=True)
    src = resources.files("benchsane") / "templates" / "PLAN.md"
    target = os.path.join(dest, "PLAN.md")
    if os.path.exists(target):
        print(f"{target} already exists; leaving it alone.")
    else:
        with open(target, "w", encoding="utf-8") as f:
            f.write(src.read_text(encoding="utf-8"))
        print(f"Wrote {target}")
    return 0


def cmd_install_skill(args):
    dest = os.path.join(args.dir or os.path.join(".claude", "skills"), "benchsane")
    if os.path.exists(dest) and not args.force:
        print(f"{dest} already exists; pass --force to replace it.", file=sys.stderr)
        return 2
    os.makedirs(dest, exist_ok=True)
    src = resources.files("benchsane") / "skill" / "SKILL.md"
    with open(os.path.join(dest, "SKILL.md"), "w", encoding="utf-8") as f:
        f.write(src.read_text(encoding="utf-8"))
    print(f"Installed skill to {dest}")
    return 0


def cmd_init_ci(args):
    from . import cisetup

    if args.list:
        found = cisetup.detect(args.dir)
        if args.json:
            print(json.dumps([r.to_dict() for r in found], indent=2))
        else:
            for r in found:
                print(f"{r.ecosystem}\t--tool {r.tool}\t({r.reason})")
            if not found:
                print("no benchmark harness found", file=sys.stderr)
        return 0 if found else 1
    try:
        r = cisetup.recipe(args.dir, tool=args.tool, ecosystem=args.ecosystem)
    except (LookupError, ValueError) as e:
        print(f"benchsane init-ci: {e}", file=sys.stderr)
        return 2
    text = cisetup.github(r) if args.ci == "github" else cisetup.gitlab(r)
    if args.json:
        print(json.dumps(dict(r.to_dict(), ci=args.ci, file=text), indent=2))
    elif args.write:
        if args.ci != "github":
            print("--write only writes GitHub workflows; paste the GitLab include into .gitlab-ci.yml", file=sys.stderr)
            return 2
        target = os.path.join(args.dir, ".github", "workflows", "benchsane.yml")
        if os.path.exists(target) and not args.force:
            print(f"{target} already exists; pass --force to replace it.", file=sys.stderr)
            return 2
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Wrote {target} ({r.ecosystem}, --tool {r.tool})")
    else:
        sys.stdout.write(text)
    if r.todos and not args.json:
        print("Fill in before committing: " + "; ".join(r.todos), file=sys.stderr)
    return 0


def parser():
    p = argparse.ArgumentParser(prog="benchsane", description="Measure programs and hardware without fooling yourself.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="read-only check of whether this machine is ready to measure")
    d.add_argument("--json", action="store_true")
    d.add_argument("--strict", action="store_true", help="exit 1 on any warning")
    d.set_defaults(fn=cmd_doctor)

    c = sub.add_parser("capture", help="write an environment manifest")
    c.add_argument("-o", "--output")
    c.set_defaults(fn=cmd_capture)

    a = sub.add_parser("ab", help="randomized, interleaved A/B (or A/A) in fresh processes")
    a.add_argument("-a", required=True, help="baseline command")
    a.add_argument("-b", help="candidate command")
    a.add_argument("--aa", action="store_true", help="compare -a against itself to measure the noise floor")
    a.add_argument("--runs", type=int, default=30, help="randomized blocks; each runs both commands once (default 30)")
    a.add_argument("--warmup", type=int, default=2, help="untimed rounds of both commands before measuring, to warm caches, JITs and disks")
    a.add_argument("--seed", type=int, help="random seed for the run order; recorded in the output, so a run can be repeated exactly")
    a.add_argument("--timeout", type=float, default=0, help="stop any single run after this many seconds and abort (default: no limit)")
    a.add_argument("--out", help="directory for samples.json, env.json and report.md")
    a.add_argument("--shell", action="store_true", help="run through a shell, adding its overhead")
    a.add_argument("--env-pad", action="store_true", help="vary environment size per block to sample layout bias")
    a.add_argument("--cpus", help="pin to CPUs, e.g. 2,3 (Linux)")
    a.add_argument("--min-effect", type=float, default=0.01)
    a.add_argument("--redact-commands", action="store_true", help="leave command strings out of outputs")
    a.add_argument("--ci-method", choices=["sign", "bootstrap"], default="sign",
                   help="interval for the median paired ratio: exact sign test (default) or percentile bootstrap")
    a.add_argument("--json", action="store_true")
    a.set_defaults(fn=cmd_ab)

    cal = sub.add_parser("calibrate", help="measure this host's false-positive rate and detection power with A/A and planted slowdowns")
    cal.add_argument("--out", help="directory for calibration.json, env.json and report.md")
    cal.add_argument("--trials", type=int, default=50, help="trials per kind (A/A and each planted effect)")
    cal.add_argument("--runs", type=int, help="randomized blocks per trial (default 30; with --tool, runs of the suite, default by suite size)")
    cal.add_argument("--warmup", type=int, default=2, help="untimed rounds of both commands before measuring, to warm caches, JITs and disks")
    cal.add_argument("--effects", default="0.01,0.02,0.05,0.1", help="planted slowdowns as fractions")
    cal.add_argument("--target-ms", type=float, default=100, help="approximate workload duration")
    cal.add_argument("--levels", default="0.95,0.99", help="confidence levels to score")
    cal.add_argument("--n-values", default="10,20", help="also re-score with only the first n blocks")
    cal.add_argument("--resamples", type=int, help="bootstrap resamples (default 2000, or the saved value with --rescore)")
    cal.add_argument("--ci-method", choices=["bootstrap", "sign"],
                     help="interval for the median paired ratio (default bootstrap, or the saved method with --rescore)")
    cal.add_argument("--seed", type=int, help="random seed for the run order; recorded in the output, so a run can be repeated exactly")
    cal.add_argument("--tool", choices=suites.TOOLS, help="calibrate your own suite instead: its output format (github-action-benchmark names)")
    cal.add_argument("--run", dest="suite_run", metavar="CMD", help="with --tool: the command that runs the suite and writes --output")
    cal.add_argument("--output", help="with --tool: the file the suite writes, relative to the repo root")
    cal.add_argument("--base", default="HEAD", help="with --tool: the ref to run against itself (default HEAD)")
    cal.add_argument("--setup", help="with --tool: command run once in the checkout before measuring")
    cal.add_argument("--rescore", metavar="FILE", nargs="+", help="re-score saved calibration.json files (pooled) instead of running")
    cal.add_argument("--json", action="store_true")
    cal.set_defaults(fn=cmd_calibrate)

    ck = sub.add_parser("check", help="run a benchmark on two git refs and judge a speed claim against the data")
    ck.add_argument("--cmd", required=True, help="benchmark command, run in each ref's worktree")
    ck.add_argument("--base", required=True, help="baseline ref, e.g. origin/main")
    ck.add_argument("--head", default="HEAD", help="candidate ref (default HEAD)")
    g = ck.add_mutually_exclusive_group(required=True)
    g.add_argument("--claim", help='explicit claim, e.g. "2x faster" or "15%% faster"')
    g.add_argument("--claim-from", metavar="FILE", help="read the claim from a PR body or commit message")
    ck.add_argument("--setup", help="shell command run once in each worktree before measuring (e.g. a build)")
    ck.add_argument("--runs", type=int, default=30, help="randomized blocks; each runs the command once in each ref (default 30)")
    ck.add_argument("--warmup", type=int, default=2, help="untimed rounds of both commands before measuring, to warm caches, JITs and disks")
    ck.add_argument("--seed", type=int, help="random seed for the run order; recorded in the output, so a run can be repeated exactly")
    ck.add_argument("--timeout", type=float, default=3600, help="stop any single run after this many seconds and abort (default 3600; 0 for no limit)")
    ck.add_argument("--calibration", metavar="FILE", help="this host's calibration.json (detection floor; allows verdicts off Linux)")
    ck.add_argument("--out", help="directory for samples.json, env.json and report.md")
    ck.add_argument("--variants", type=int, metavar="N",
                    help="how many variants the claimant tried before picking this one; adds the speedup a search that size typically reports with no real change")
    ck.add_argument("--exploration-runs", type=int, default=10, metavar="N",
                    help="with --variants: paired runs per variant during the search (default 10)")
    ck.add_argument("--agent", help="who made the claim (an agent, model or tool name), recorded with --outcomes")
    ck.add_argument("--outcomes", metavar="FILE", help="append this claim's outcome as one JSON line (benchsane.claim-outcome/v1)")
    ck.add_argument("--fail", action="store_true", help="exit 4 when the verdict is against the claim")
    ck.add_argument("--json", action="store_true")
    ck.set_defaults(fn=cmd_check)

    lg = sub.add_parser("ledger", help="record each merge's bench run in git notes and add up the drift at release time")
    ls = lg.add_subparsers(dest="ledger_cmd", required=True)
    la = ls.add_parser("append", help="store a bench run of a merged change as a ledger entry on its head commit")
    la.add_argument("run", help="a bench --out run directory (verified first) or a bench.json file")
    la.add_argument("--force", action="store_true", help="replace an existing entry on that commit")
    la.add_argument("--json", action="store_true")
    lst = ls.add_parser("status", help="cumulative drift per benchmark over first-parent history since a ref")
    lst.add_argument("--since", required=True, help="start of the range, usually the last release tag")
    lst.add_argument("--until", default="HEAD", help="end of the range (default HEAD)")
    lst.add_argument("--budget", type=_fraction, metavar="FRACTION", help="allowed drift over the range, e.g. 0.02 for 2%%")
    lst.add_argument("--alpha", type=_fraction, default=0.05, help="significance level (default 0.05)")
    lst.add_argument("--fail-over-budget", action="store_true",
                     help="exit 6 when a benchmark is over budget, and 7 when the range has unmeasured merges")
    lst.add_argument("--allow-gaps", action="store_true", help="with --fail-over-budget: don't fail on unmeasured merges")
    lst.add_argument("--json", action="store_true")
    lg.set_defaults(fn=cmd_ledger)

    oc = sub.add_parser("outcomes", help="per-agent track record from claim outcomes written by check --outcomes")
    oc.add_argument("file", help="JSON-lines file of benchsane.claim-outcome/v1 records")
    oc.add_argument("--json", action="store_true")
    oc.set_defaults(fn=cmd_outcomes)

    bn = sub.add_parser("bench", help="run your benchmark suite on base and PR, interleaved, and say which changes are real")
    bn.add_argument("--tool", required=True, choices=suites.TOOLS, help="output format, same names as github-action-benchmark")
    bn.add_argument("--run", required=True, help="command that runs the suite and writes --output, run in each ref's worktree")
    bn.add_argument("--output", required=True, help="file the command writes, relative to the repo root")
    bn.add_argument("--base", required=True, help="baseline ref, e.g. origin/main")
    bn.add_argument("--head", default="HEAD", help="candidate ref (default HEAD)")
    bn.add_argument("--setup", help="shell command run once in each worktree before measuring (e.g. a build)")
    bn.add_argument("--runs", type=int, help="interleaved blocks (default: 10, more for big suites so Holm can still flag)")
    bn.add_argument("--warmup", type=int, default=1, help="untimed rounds of the suite on both commits before measuring (default 1)")
    bn.add_argument("--max-minutes", type=float, help="stop starting new blocks after this long (at least 6 blocks always run)")
    bn.add_argument("--aa", action="store_true", help="run base against itself to see how noisy the suite is")
    bn.add_argument("--alpha", type=float, default=0.05, help="family-wise false-alarm rate across the suite (default 0.05)")
    bn.add_argument("--min-effect", type=float, default=bench_mod.BENCH_MIN_EFFECT,
                    help="changes smaller than this fraction count as no real change (default 0.03: separate builds and "
                         "code layout move compiled suites by 1-3%% with no relevant code change)")
    bn.add_argument("--seed", type=int, help="random seed for the run order; recorded in the output, so a run can be repeated exactly")
    bn.add_argument("--timeout", type=float, default=3600, help="stop any single suite run after this many seconds and abort (default 3600; 0 for no limit)")
    bn.add_argument("--cpus", help="pin the suite to these CPUs, e.g. 2-5 or 0,2,4 (Linux); on hybrid CPUs, the performance cores")
    bn.add_argument("--out", help="directory for bench.json and summary.md")
    bn.add_argument("--fail-on-regression", action="store_true", help="exit 3 if any benchmark is slower (same as compare)")
    bn.add_argument("--margin", type=_fraction, help="also test parity: is every benchmark within +-this fraction (0.03 = 3%%)? "
                    "Equivalence test (TOST) per benchmark, intersection-union for the suite")
    bn.add_argument("--fail-unless-parity", action="store_true", help="with --margin: exit 5 unless the whole suite is shown within the margin")
    bn.add_argument("--budget-minutes", type=float, help="spend this much time instead of a fixed run count: keep adding runs while "
                    "the next pair fits (up to --runs, else 200). More runs catch smaller changes")
    bn.add_argument("--json", action="store_true")
    bn.set_defaults(fn=cmd_bench)

    cl = sub.add_parser("claims", help="list the speed claims in a PR body or commit message (rule-based)")
    cl.add_argument("file", help="text file, or - for stdin")
    cl.add_argument("--json", action="store_true")
    cl.set_defaults(fn=cmd_claims)

    pl = sub.add_parser("plan", help="how many blocks an A/B needs to detect an effect, from A/A noise you've measured")
    pl.add_argument("--from", dest="from_files", metavar="FILE", nargs="+", required=True,
                    help="ab samples.json (ideally --aa on the same command and machine) or calibration.json")
    pl.add_argument("--effect", type=float, required=True, help="smallest change worth detecting, as a fraction (0.05 = 5%%)")
    pl.add_argument("--level", type=float, default=0.95)
    pl.add_argument("--power", type=float, default=0.8, help="chance of detecting the effect (default 0.8)")
    pl.add_argument("--max-runs", type=int, default=400)
    pl.add_argument("--simulations", type=int, default=2000)
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(fn=cmd_plan)

    m = sub.add_parser("compare", help="compare two result files")
    m.add_argument("baseline")
    m.add_argument("candidate")
    m.add_argument("--select-baseline")
    m.add_argument("--select-candidate")
    m.add_argument("--min-effect", type=float, default=0.01)
    m.add_argument("--fail-on-regression", action="store_true", help="exit 3 if the candidate is slower")
    m.add_argument("--json", action="store_true")
    m.set_defaults(fn=cmd_compare)

    e = sub.add_parser("export", help="convert samples.json for other tools")
    e.add_argument("result", help="samples.json from `benchsane ab`")
    e.add_argument("--to", required=True, choices=["csv", "bmf", "github-benchmark", "claim", "evidence"])
    e.add_argument("--name", help="benchmark name prefix for bmf and github-benchmark")
    e.set_defaults(fn=cmd_export)

    v = sub.add_parser("evidence", help="check benchsane-evidence blocks in a PR body, comment or file")
    vs = v.add_subparsers(dest="evidence_cmd", required=True)
    vv = vs.add_parser("verify", help="check blocks for consistency; with --samples, recompute them")
    vv.add_argument("file", help="markdown or text containing blocks, or a single block as JSON")
    vv.add_argument("--samples", help="samples.json to recompute the numbers from")
    vv.add_argument("--json", action="store_true")
    v.set_defaults(fn=cmd_evidence)

    vr = sub.add_parser("verify", help="check a bench run directory: hashes, run id, raw outputs re-parsed, verdicts rescored")
    vr.add_argument("run_dir", help="directory written by bench --out")
    vr.add_argument("--json", action="store_true")
    vr.set_defaults(fn=cmd_verify)

    h = sub.add_parser("schema", help="print a JSON Schema for benchsane's outputs")
    h.add_argument("name", choices=["result", "comparison", "doctor", "env", "calibration", "evidence", "plan", "check", "bench", "run", "claim-outcome", "ledger-entry", "ledger-status"])
    h.set_defaults(fn=cmd_schema)

    k = sub.add_parser("kb", help="search the knowledge base")
    k.add_argument("--kb-dir", action="append", help="extra directory of private cards; repeatable")
    ks = k.add_subparsers(dest="kb_cmd", required=True)
    s = ks.add_parser("search")
    s.add_argument("query", nargs="*")
    s.add_argument("--tag", action="append")
    s.add_argument("--limit", type=int, default=15)
    s.add_argument("--json", action="store_true")
    l = ks.add_parser("list")
    l.add_argument("--tag", action="append")
    l.add_argument("--limit", type=int, default=1000)
    l.add_argument("--json", action="store_true")
    sh = ks.add_parser("show")
    sh.add_argument("id")
    ks.add_parser("tags")
    k.set_defaults(fn=cmd_kb)

    i = sub.add_parser("init", help="add bench/PLAN.md to a project")
    i.add_argument("dir", nargs="?", default=".")
    i.set_defaults(fn=cmd_init)

    ic = sub.add_parser("init-ci", help="write a CI job that checks every PR for benchmark regressions, for the harness this project uses")
    ic.add_argument("dir", nargs="?", default=".", help="project root (default: current directory)")
    ic.add_argument("--tool", help="output format to use (see docs/INPUT-FORMATS.md); filters detection")
    ic.add_argument("--ecosystem", help="skip detection: rust-criterion, rust-libtest, go, python-pytest-benchmark, "
                    "javascript-benchmarkjs, cpp-google-benchmark, java-jmh, dotnet-benchmarkdotnet")
    ic.add_argument("--ci", choices=["github", "gitlab"], default="github")
    ic.add_argument("--write", action="store_true", help="write .github/workflows/benchsane.yml instead of printing")
    ic.add_argument("--force", action="store_true", help="with --write, replace an existing file")
    ic.add_argument("--list", action="store_true", help="list detected harnesses and exit")
    ic.add_argument("--json", action="store_true")
    ic.set_defaults(fn=cmd_init_ci)

    n = sub.add_parser("install-skill", help="copy the agent skill into a project")
    n.add_argument("--dir", help="skills directory (default .claude/skills)")
    n.add_argument("--force", action="store_true")
    n.set_defaults(fn=cmd_install_skill)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
