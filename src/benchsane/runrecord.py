# SPDX-License-Identifier: Apache-2.0
"""Run records: a `bench` run directory that ties its verdicts to a CI job, exact inputs and raw outputs, and that
anyone can check without rerunning anything.

    RUN_DIR/
      manifest.json        benchsane.run/v1, including run_id
      bench.json           results, as before
      summary.md           ends with the short run id
      blobs/sha256/<hex>   each raw suite output file, named by its sha256
      SHA256SUMS           every file above

run_id is the sha256 of the manifest in RFC 8785 canonical JSON, with the run_id field left out; it is shown as
`bsr_` plus its first 12 hex digits. `verify` recomputes everything and names each mismatch.
"""
from __future__ import annotations

import decimal
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
from importlib import resources
from typing import Any

from . import __version__, formats, suites

SCHEMA_RUN = "benchsane.run/v1"

# Recorded in clear: they change what a benchmark measures. Every other variable is recorded by name with the
# sha256 of its value, except names that look like credentials, which are recorded by name only.
ENV_CLEAR = ("RUSTFLAGS", "CARGO_PROFILE_BENCH_LTO", "CFLAGS", "CXXFLAGS", "LDFLAGS", "GOFLAGS", "GOMAXPROCS", "GOGC",
             "GOAMD64", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "PYTHONHASHSEED", "PYTHONOPTIMIZE",
             "CUDA_VISIBLE_DEVICES", "JAVA_TOOL_OPTIONS", "NODE_OPTIONS", "MALLOC_ARENA_MAX", "LD_PRELOAD")
_SECRET = re.compile(r"TOKEN|SECRET|PASS|KEY|AUTH|CRED|COOKIE|SESSION|PRIVATE|SIGN", re.I)
CI_VARS = {
    "github": ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_WORKFLOW_REF", "GITHUB_JOB", "GITHUB_REPOSITORY",
               "GITHUB_SHA", "GITHUB_EVENT_NAME", "RUNNER_NAME", "RUNNER_ENVIRONMENT", "RUNNER_OS", "RUNNER_ARCH",
               "ImageOS", "ImageVersion"),
    "gitlab": ("CI_PIPELINE_ID", "CI_JOB_ID", "CI_JOB_URL", "CI_RUNNER_ID", "CI_RUNNER_DESCRIPTION", "CI_PROJECT_PATH",
               "CI_COMMIT_SHA", "CI_JOB_IMAGE"),
    "jenkins": ("BUILD_URL", "BUILD_NUMBER", "JOB_NAME", "NODE_NAME", "EXECUTOR_NUMBER"),
    "forgejo": ("GITEA_ACTIONS", "FORGEJO_ACTIONS"),
}
LOCKFILES = re.compile(r"(^|/)(Cargo\.lock|go\.sum|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|uv\.lock|poetry\.lock|"
                       r"Pipfile\.lock|requirements[^/]*\.txt|Gemfile\.lock|composer\.lock|conan\.lock|vcpkg\.json)$")


# ---- canonical JSON (RFC 8785) ----

def _number(x: float | int) -> str:
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if not math.isfinite(x):
        raise ValueError("canonical JSON has no NaN or Infinity")
    if x == 0:
        return "0"
    sign, digits_t, exp = decimal.Decimal(repr(abs(x))).as_tuple()
    digits = "".join(map(str, digits_t)).rstrip("0") or "0"
    n = len(digits_t) + int(exp)  # value = 0.digits x 10^n (ECMAScript Number::toString)
    k = len(digits)
    out = ("-" if x < 0 else "")
    if k <= n <= 21:
        return out + digits + "0" * (n - k)
    if 0 < n <= 21:
        return out + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return out + "0." + "0" * (-n) + digits
    e = n - 1
    return out + digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e > 0 else "-") + str(abs(e))


def canonical(obj: Any) -> bytes:
    """RFC 8785 JSON Canonicalization Scheme: sorted keys (UTF-16 order), no whitespace, ECMAScript numbers."""
    def enc(o: Any) -> str:
        if o is None or isinstance(o, bool):
            return json.dumps(o)
        if isinstance(o, (int, float)):
            return _number(o)
        if isinstance(o, str):
            return json.dumps(o, ensure_ascii=False)
        if isinstance(o, (list, tuple)):
            return "[" + ",".join(enc(v) for v in o) + "]"
        if isinstance(o, dict):
            keys = sorted(o, key=lambda k: k.encode("utf-16-be"))
            return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + enc(o[k]) for k in keys) + "}"
        raise TypeError(f"can't canonicalize {type(o).__name__}")
    return enc(obj).encode("utf-8")


def run_id(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in manifest.items() if k != "run_id"})).hexdigest()


def short(rid: str) -> str:
    return "bsr_" + rid[:12]


# ---- what goes in the manifest ----

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip() or None
    except OSError:
        return None


def package_digest() -> str:
    """sha256 over (relative path, sha256) of every file of the running benchsane package."""
    root = resources.files("benchsane")
    items = []
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            with open(full, "rb") as f:
                items.append(f"{os.path.relpath(full, str(root))}\0{_sha(f.read())}")
    return _sha("\n".join(sorted(items)).encode())


def ci_identity(environ: dict[str, str] | None = None) -> dict[str, Any]:
    environ = dict(os.environ if environ is None else environ)
    found = {}
    for provider, names in CI_VARS.items():
        vals = {n: environ[n] for n in names if n in environ}
        if vals:
            found[provider] = vals
    return found


def env_record(environ: dict[str, str] | None = None) -> dict[str, Any]:
    environ = dict(os.environ if environ is None else environ)
    clear = {n: environ[n] for n in ENV_CLEAR if n in environ}
    hashed, names_only = {}, []
    for n, v in sorted(environ.items()):
        if n in clear:
            continue
        if _SECRET.search(n):
            names_only.append(n)
        else:
            hashed[n] = _sha(v.encode())
    return {"clear": clear, "sha256": hashed, "names_only": names_only}


def host_record() -> dict[str, Any]:
    cg = "/sys/fs/cgroup"
    return {"cgroup": {k: _read(os.path.join(cg, k)) for k in ("cpu.max", "memory.max", "cpuset.cpus.effective")},
            "smt": _read("/sys/devices/system/cpu/smt/control"),
            "dmi_product": _read("/sys/class/dmi/id/product_name"),
            "python": f"{platform.python_implementation()} {platform.python_version()}"}


def _git(args: list[str], repo: str) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout


def code_record(shas: dict[str, str], repo: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for side, sha in shas.items():
        tree = _git(["rev-parse", f"{sha}^{{tree}}"], repo).decode().strip()
        paths = [p for p in _git(["ls-tree", "-r", "--name-only", sha], repo).decode().splitlines() if LOCKFILES.search(p)]
        locks = {p: _sha(_git(["cat-file", "blob", f"{sha}:{p}"], repo)) for p in sorted(paths)[:100]}
        out[side] = {"commit": sha, "tree": tree, "lockfiles": locks}
    return out


# ---- write and verify ----

def _dump(obj: Any) -> bytes:
    return (json.dumps(obj, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def write(out: str, result: dict[str, Any], log: list[dict[str, Any]], summary: str, repo: str = ".",
          argv: list[str] | None = None) -> str:
    """Write a run directory for a finished `bench` result and its suite-run log. Returns the run id."""
    blob_dir = os.path.join(out, "blobs", "sha256")
    os.makedirs(blob_dir, exist_ok=True)
    files: dict[str, str] = {}
    blocks = []
    for entry in log:
        data = entry["output"].encode("utf-8")
        h = _sha(data)
        with open(os.path.join(blob_dir, h), "wb") as f:
            f.write(data)
        files[f"blobs/sha256/{h}"] = h
        blocks.append({k: v for k, v in entry.items() if k != "output"} | {"output_sha256": h})
    bench_bytes = _dump(result)
    with open(os.path.join(out, "bench.json"), "wb") as f:
        f.write(bench_bytes)
    files["bench.json"] = _sha(bench_bytes)
    manifest: dict[str, Any] = {
        "schema": SCHEMA_RUN, "tool": formats.tool(), "created_at": formats.now(),
        "benchsane": {"version": __version__, "package_sha256": package_digest()},
        "ci": ci_identity(), "code": code_record(result["refs"], repo), "suite": result["suite"],
        "argv": list(sys.argv[1:] if argv is None else argv),
        "host": host_record(), "env": env_record(),
        "execution": {"parser": {"tool": result["suite"]["tool"], "version": __version__}, "runs": blocks},
        "files": dict(sorted(files.items())),
    }
    rid = run_id(manifest)
    manifest["run_id"] = rid
    with open(os.path.join(out, "manifest.json"), "wb") as f:
        f.write(_dump(manifest))
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(summary.rstrip("\n") + f"\n\nRun `{short(rid)}`. Check it with `benchsane verify` on this directory.\n")
    _write_sums(out)
    return rid


def _listing(out: str) -> list[str]:
    paths = []
    for dirpath, _dirs, names in os.walk(out):
        for n in names:
            rel = os.path.relpath(os.path.join(dirpath, n), out).replace(os.sep, "/")
            if rel != "SHA256SUMS":
                paths.append(rel)
    return sorted(paths)


def _write_sums(out: str) -> None:
    lines = []
    for rel in _listing(out):
        with open(os.path.join(out, rel), "rb") as f:
            lines.append(f"{_sha(f.read())}  {rel}\n")
    with open(os.path.join(out, "SHA256SUMS"), "w", encoding="utf-8") as f:
        f.writelines(lines)


def verify(run_dir: str) -> dict[str, Any]:
    """Check a run directory without rerunning anything. Returns {"ok", "run_id", "problems", "warnings"}."""
    problems: list[str] = []
    warnings: list[str] = []

    def load(rel: str) -> bytes | None:
        try:
            with open(os.path.join(run_dir, rel), "rb") as f:
                return f.read()
        except OSError:
            problems.append(f"{rel} is missing")
            return None

    sums = load("SHA256SUMS")
    if sums is not None:
        listed = {}
        for line in sums.decode("utf-8", errors="replace").splitlines():
            h, _, rel = line.partition("  ")
            listed[rel] = h
        for rel in sorted(set(listed) | set(_listing(run_dir))):
            if rel not in listed:
                problems.append(f"{rel} is not listed in SHA256SUMS")
                continue
            data = load(rel)
            if data is not None and _sha(data) != listed[rel]:
                problems.append(f"{rel} doesn't match its SHA256SUMS line")
    raw_manifest = load("manifest.json")
    raw_bench = load("bench.json")
    if raw_manifest is None or raw_bench is None:
        return {"ok": False, "run_id": None, "problems": problems, "warnings": warnings}
    manifest = json.loads(raw_manifest)
    bench = json.loads(raw_bench)
    if manifest.get("schema") != SCHEMA_RUN:
        problems.append(f"manifest schema is {manifest.get('schema')!r}, not {SCHEMA_RUN}")
    rid = run_id(manifest)
    if manifest.get("run_id") != rid:
        problems.append(f"run_id doesn't match the manifest's contents (recomputed {short(rid)})")
    for rel, h in manifest.get("files", {}).items():
        data = load(rel)
        if data is not None and _sha(data) != h:
            problems.append(f"{rel} doesn't match the hash in manifest.json")
    summary = load("summary.md")
    if summary is not None and short(rid).encode() not in summary:
        problems.append(f"summary.md doesn't name run {short(rid)}")

    from .bench import rescore
    if canonical(rescore(bench)) != canonical(bench.get("benchmarks", [])):
        problems.append("the verdicts in bench.json don't follow from its raw values (rescore differs)")
    parser = manifest.get("execution", {}).get("parser", {})
    if parser.get("version") != __version__:
        warnings.append(f"recorded with parser version {parser.get('version')}; re-parsed with {__version__}")
    tool = parser.get("tool") or bench.get("suite", {}).get("tool")
    raw = bench.get("raw", {})
    for run in manifest.get("execution", {}).get("runs", []):
        if run.get("phase") != "measure":
            continue
        data = load(f"blobs/sha256/{run.get('output_sha256')}")
        if data is None:
            continue
        try:
            parsed = {b["name"]: b["value"] for b in suites.parse(tool, data.decode("utf-8", errors="replace"))}
        except ValueError as e:
            problems.append(f"block {run.get('block')} {run.get('side')}: raw output doesn't parse ({e})")
            continue
        for name, sides in raw.items():
            values = sides.get(run["side"], [])
            i = run.get("block", -1)
            if not 0 <= i < len(values):
                problems.append(f"block {i} {run['side']}: no raw value recorded for {name}")
            elif parsed.get(name) != values[i]:
                problems.append(f"block {i} {run['side']}: {name} is {values[i]} in bench.json but {parsed.get(name)} in the raw output")
    return {"ok": not problems, "run_id": short(rid), "problems": problems, "warnings": warnings}
