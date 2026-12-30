#!/usr/bin/env python3
"""Run benchsane on other projects' real past merges, to test benchsane itself. Nothing is sent to those projects.

merge_replay.py pick JOBS.json [--merges 8] [--releases 2] [--same 4] [--only NAME,NAME] [--until YYYY-MM-DD]
    Choose the comparisons: the newest merges that touch each project's library source, the newest release-to-release
    steps, and runs with the same commit on both sides.
merge_replay.py matrix JOBS.json [--select ID,ID] [--only NAME,NAME] [--chunk 1]
    Print a GitHub Actions matrix of at most 256 entries, each with --chunk jobs of one project.
merge_replay.py run JOBS.json --ids ID,ID --out DIR [--seed N]
    Run those comparisons one after another. A failed comparison is recorded and the rest still run.

merge_replay_projects.json holds each project's repository, source globs and commands. "prepare" runs once in the clone,
which the commands can reach as $REPLAY_CLONE, for example to build third-party crates once.
"""
import argparse
import fnmatch
import itertools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = json.loads((ROOT / "scripts" / "merge_replay_projects.json").read_text())
SKIP = ["*_test.go", "*version.py", "*/tests/*", "tests/*", "*.md"]
RELEASE = re.compile(r"^(|.*[-/@])v?(\d+)\.(\d+)\.(\d+)$")


def git(clone, *args):
    return subprocess.run(["git", "-C", str(clone), *args], check=True, capture_output=True, text=True).stdout.strip()


def clone_of(name, work):
    clone = Path(work) / name
    if not clone.exists():
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", f"https://github.com/{PROJECTS[name]['repo']}", str(clone)], check=True)
    return clone


def source_files(files, globs):
    return [f for f in files if any(fnmatch.fnmatch(f, g) for g in globs) and not any(fnmatch.fnmatch(f, g) for g in SKIP)]


def pick_project(name, clone, merges, releases, same, until):
    src = PROJECTS[name]["src"]

    def touched(base, head):
        return source_files(git(clone, "diff", "--name-only", "--no-renames", base, head).splitlines(), src)

    found = []
    for sha in git(clone, "log", "--first-parent", "--format=%H", f"--until={until}T23:59:59Z", "-600").splitlines():
        if len(found) == merges:
            break
        parent = git(clone, "rev-parse", "-q", "--verify", f"{sha}^1") if git(clone, "log", "-1", "--format=%P", sha) else ""
        if parent and touched(parent, sha):
            found.append({"kind": "merge", "base": parent, "head": sha})
    if not found:
        raise SystemExit(f"{name}: no merge touches {src}")
    tags = [m for t in git(clone, "tag", "--merged", "HEAD", "--sort=-creatordate").splitlines()
            if (m := RELEASE.match(t)) and git(clone, "log", "-1", "--format=%cs", t) <= until]
    # Version order, within the newest tag's prefix: some repositories tag several packages.
    tags = [m[0] for m in sorted((m for m in tags if m[1] == tags[0][1]), key=lambda m: [int(m[i]) for i in (2, 3, 4)], reverse=True)]
    steps = []
    for new, old in itertools.pairwise(tags):
        pair = [git(clone, "rev-list", "-1", t) for t in (old, new)]
        if len(steps) < releases and pair[0] != pair[1] and touched(*pair):
            steps.append({"kind": "release", "base": pair[0], "head": pair[1], "note": f"{old} to {new}"})
    # Identical-code runs at commits spread evenly over the picked merges.
    controls = [found[round(i * (len(found) - 1) / max(same - 1, 1))]["base"] for i in range(same)]
    jobs = [{"kind": "same", "base": c, "head": c} for c in controls] + found + steps
    for i, job in enumerate(jobs):
        job.update(project=name, id=f"{name}-{i:02d}-{job['kind']}-{job['head'][:7]}")
    return jobs


def matrix(jobs, chunk):
    by_project = {}
    for job in jobs:
        by_project.setdefault(job["project"], []).append(job["id"])
    return {"include": [{"name": f"{p}-{i // chunk}", "ids": ",".join(ids[i:i + chunk])}
                        for p, ids in by_project.items() for i in range(0, len(ids), chunk)]}


def run_job(job, clone, out, seed):
    p = PROJECTS[job["project"]]
    out.mkdir(parents=True)
    cmd = [sys.executable, "-m", "benchsane", "bench", "--tool", p["tool"], "--setup", p["setup"], "--run", p["run"],
           "--output", p["output"], "--base", job["base"], "--head", job["head"], "--seed", str(seed), "--out", str(out / "run")]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "REPLAY_CLONE": str(clone)}
    start = time.time()
    try:
        done = subprocess.run(cmd + (["--aa"] if job["kind"] == "same" else []), cwd=clone, env=env, capture_output=True,
                              text=True, timeout=5400, check=False)
        code, log = done.returncode, done.stdout + "\n--- stderr\n" + done.stderr
    except subprocess.TimeoutExpired:
        code, log = "timeout", ""
    (out / "log.txt").write_text(log)
    result = {**job, "exit": code, "seed": seed, "seconds": round(time.time() - start),
              "runner": {k: os.environ.get(k) for k in ("GITHUB_RUN_ID", "ImageVersion")}}
    (out / "result.json").write_text(json.dumps(result, indent=1))
    print(f"{job['id']}: exit {code} after {result['seconds']} s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["pick", "matrix", "run"])
    ap.add_argument("jobs", type=Path)
    ap.add_argument("--merges", type=int, default=8)
    ap.add_argument("--releases", type=int, default=2)
    ap.add_argument("--same", type=int, default=4)
    ap.add_argument("--only", default="")
    ap.add_argument("--until", default="9999-12-31")
    ap.add_argument("--select", default="")
    ap.add_argument("--chunk", type=int, default=1)
    ap.add_argument("--ids", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--work", type=Path, default=Path("replay-work"))
    args = ap.parse_args()
    if args.action == "pick":
        names = args.only.split(",") if args.only else list(PROJECTS)
        jobs = [j for n in names for j in pick_project(n, clone_of(n, args.work), args.merges, args.releases, args.same, args.until)]
        args.jobs.write_text("[\n" + ",\n".join(json.dumps(j) for j in jobs) + "\n]\n")
        print(f"{len(jobs)} jobs in {len(names)} projects")
        return
    jobs = json.loads(args.jobs.read_text())
    wanted = [i for i in (args.select or args.ids).split(",") if i]
    if unknown := set(wanted) - {j["id"] for j in jobs}:
        raise SystemExit(f"no such job: {', '.join(sorted(unknown))}")
    if wanted:
        jobs = [j for j in jobs if j["id"] in wanted]
    if args.action == "matrix":
        if args.only:
            jobs = [j for j in jobs if j["project"] in args.only.split(",")]
        plan = matrix(jobs, args.chunk)
        if not 0 < len(plan["include"]) <= 256:
            raise SystemExit(f"{len(plan['include'])} matrix entries; GitHub takes 1 to 256, so narrow it with --only")
        print(json.dumps(plan))
        return
    if not wanted or not args.out:
        raise SystemExit("run needs --ids and --out")
    prepared = set()
    for job in jobs:
        clone = clone_of(job["project"], args.work).resolve()
        if job["project"] not in prepared and (command := PROJECTS[job["project"]].get("prepare")):
            git(clone, "checkout", "-q", "--detach", job["base"])
            subprocess.run(["bash", "-euo", "pipefail", "-c", command], cwd=clone, check=False)
        prepared.add(job["project"])
        run_job(job, clone, args.out / job["id"], args.seed)


if __name__ == "__main__":
    main()
