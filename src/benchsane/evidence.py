# SPDX-License-Identifier: Apache-2.0
"""Evidence blocks: a small, versioned record of a speed comparison, meant to travel inside a PR.

A block carries the numbers behind a claim, how they were measured, and how to rerun them. Tools can
check it without running anything (is it internally consistent?) and, given samples.json, recompute it.
The format is documented in docs/EVIDENCE.md so other tools can write and read it.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shlex

from . import formats
from .stats import CI_METHOD_KEYS, ratio_ci, verdict

SCHEMA_EVIDENCE = "benchsane.evidence/v0"
FENCE = "benchsane-evidence"
_BLOCK = re.compile(r"```" + FENCE + r"[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.S)
REQUIRED = ("schema", "tool", "created_at", "comparison", "design", "commands", "host", "samples_sha256", "rerun")
TOL = 1e-9


def samples_digest(samples):
    """SHA-256 of the raw samples in a canonical JSON form, so a block can be matched to its data."""
    canon = json.dumps(samples, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def _host(env):
    env = env or {}
    cpu, os_ = env.get("cpu") or {}, env.get("os") or {}
    topo = cpu.get("topology") or {}
    return {"cpu_model": cpu.get("model"), "physical_cores": topo.get("physical_cores"), "logical_cpus": cpu.get("logical"),
            "os": os_.get("distro") or os_.get("system"), "kernel": os_.get("kernel"), "arch": os_.get("arch"),
            "grade": env.get("grade"), "captured_at": env.get("captured_at")}


def _rerun(result):
    cmds, d = result["commands"], result["design"]
    if "<redacted>" in cmds.values():
        return None
    base, cand = result["arms"]["baseline"], result["arms"]["candidate"]
    parts = ["benchsane", "ab", "-a", cmds[base]]
    parts += ["--aa"] if result["mode"] == "aa" else ["-b", cmds[cand]]
    parts += ["--runs", str(d["blocks"]), "--warmup", str(d["warmup_rounds"]), "--seed", str(d["seed"])]
    if d.get("env_pad"):
        parts.append("--env-pad")
    return " ".join(shlex.quote(p) for p in parts)


def from_result(result, env=None):
    """Build an evidence block from samples.json written by `ab` (and env.json, if available)."""
    c = result["comparison"]
    git = (env or {}).get("git") or {}
    base, cand = result["arms"]["baseline"], result["arms"]["candidate"]
    return {
        "schema": SCHEMA_EVIDENCE, "tool": formats.tool(), "created_at": formats.now(),
        "claim": result["claim"],
        "comparison": {k: c[k] for k in ("metric", "unit", "direction", "statistic", "ratio", "change_percent", "min_effect", "verdict",
                                         "n_baseline", "n_candidate")}
        | {"ci": {k: c["ci"][k] for k in ("level", "method", "ratio_lower", "ratio_upper")}},
        "design": {"type": result["design"]["type"], "blocks": result["design"]["blocks"], "warmup_rounds": result["design"]["warmup_rounds"],
                   "seed": result["design"]["seed"], "env_pad": result["design"]["env_pad"], "mode": result["mode"]},
        "commands": {"baseline": result["commands"][base], "candidate": result["commands"][cand]},
        "refs": {"commit": git.get("commit"), "dirty": git.get("dirty")} if git else None,
        "host": _host(env),
        "samples_sha256": samples_digest(result["samples"]),
        "rerun": _rerun(result),
    }


def render(block):
    """Markdown to paste into a PR: one readable sentence, then the fenced JSON that tools read."""
    return "\n".join([f"**Speed evidence ({block['tool']}):** {block['claim']}", "", f"```{FENCE}",
                      json.dumps(block, indent=1, sort_keys=True), "```", ""])


def find(text):
    """Every evidence block in a piece of text (a PR body, a comment, a file). Bad JSON is returned as an error."""
    found = []
    for m in _BLOCK.finditer(text):
        try:
            found.append(json.loads(m.group(1)))
        except json.JSONDecodeError as e:
            found.append({"_error": f"block at offset {m.start()} isn't valid JSON: {e.msg}"})
    return found


def _close(x, y):
    return math.isclose(x, y, rel_tol=TOL, abs_tol=TOL)


def _claim_problems(block):
    """The claim sentence is what people read and quote, so it must say what the numbers say. Rebuild its
    verdict phrase and interval from the block's comparison and require both, verbatim."""
    c, text = block["comparison"], block.get("claim")
    if not isinstance(text, str) or not text:
        return ["claim sentence is missing"]
    full = dict(c, ci=dict(c["ci"], change_percent_lower=(c["ci"]["ratio_lower"] - 1) * 100,
                           change_percent_upper=(c["ci"]["ratio_upper"] - 1) * 100))
    # The claim was rendered with the full comparison; the block keeps the same numbers, so the same
    # formatter reproduces the sentence's start (verdict and effect) and its interval exactly.
    expected = formats.claim(full)
    head = expected.split(" in median ")[0]
    interval = expected.split(" (", 1)[1].split(";")[0]
    out = []
    if not text.startswith(head):
        out.append(f"claim sentence doesn't match the numbers: expected it to start {head!r}")
    if interval not in text:
        out.append(f"claim sentence's interval doesn't match the numbers: expected {interval!r}")
    return out


def verify(block, result=None):
    """Check a block. Without samples: structure and internal consistency. With samples.json: recompute it.

    Returns {"ok", "problems", "warnings"}. A problem means the block shouldn't be trusted as written.
    """
    problems, warnings = [], []
    if "_error" in block:
        return {"ok": False, "problems": [block["_error"]], "warnings": []}
    missing = [k for k in REQUIRED if k not in block]
    if missing:
        return {"ok": False, "problems": [f"missing fields: {', '.join(missing)}"], "warnings": []}
    if block["schema"] != SCHEMA_EVIDENCE:
        problems.append(f"unknown schema {block['schema']!r}; this tool reads {SCHEMA_EVIDENCE}")
    c = block["comparison"]
    try:
        lo, hi, r = c["ci"]["ratio_lower"], c["ci"]["ratio_upper"], c["ratio"]
        if not lo <= r <= hi:
            problems.append(f"ratio {r} lies outside its own interval [{lo}, {hi}]")
        if not _close(c["change_percent"], (r - 1) * 100):
            problems.append("change_percent doesn't match ratio")
        expected = verdict({"ratio": r, "lo": lo, "hi": hi}, c["min_effect"])
        if c["verdict"] != expected:
            problems.append(f"verdict {c['verdict']!r} doesn't follow from the interval; expected {expected!r}")
        if c["direction"] != "lower_is_better":
            problems.append(f"direction {c['direction']!r} isn't supported by v0")
        if not (0 < c["ci"]["level"] < 1):
            problems.append("interval level must be between 0 and 1")
        problems += _claim_problems(block)
    except (KeyError, TypeError) as e:
        problems.append(f"comparison is malformed: {e}")
    n = block["design"].get("blocks")
    if isinstance(n, int) and n < 10:
        warnings.append(f"only {n} blocks; treat as a smoke test")
    grade = (block.get("host") or {}).get("grade")
    if grade == "smoke":
        warnings.append("host grade is smoke: the numbers shouldn't be quoted")
    elif grade != "clean":
        warnings.append(f"host grade is {grade}; read the claim with that caveat")
    if (block.get("refs") or {}).get("dirty"):
        warnings.append("measured on a dirty working tree")
    if not block.get("rerun"):
        warnings.append("commands were redacted, so nobody else can rerun this")
    if result is not None:
        problems += _recompute(block, result)
    return {"ok": not problems, "problems": problems, "warnings": warnings}


def _recompute(block, result):
    out = []
    if samples_digest(result["samples"]) != block["samples_sha256"]:
        out.append("samples.json doesn't match samples_sha256: these aren't the samples behind this block")
        return out
    base, cand = result["arms"]["baseline"], result["arms"]["candidate"]
    metric = block["comparison"]["metric"]
    a = [s[metric] for s in result["samples"][base]]
    b = [s[metric] for s in result["samples"][cand]]
    method = CI_METHOD_KEYS.get(block["comparison"]["ci"]["method"])
    if method is None:
        out.append(f"unknown interval method {block['comparison']['ci']['method']!r}; can't recompute")
        return out
    ci = ratio_ci(a, b, paired=True, level=block["comparison"]["ci"]["level"], method=method)
    c = block["comparison"]
    for name, mine, theirs in (("ratio", ci["ratio"], c["ratio"]), ("ratio_lower", ci["lo"], c["ci"]["ratio_lower"]),
                               ("ratio_upper", ci["hi"], c["ci"]["ratio_upper"])):
        if not _close(mine, theirs):
            out.append(f"{name} recomputed from samples is {mine:.6g}, block says {theirs:.6g}")
    return out
