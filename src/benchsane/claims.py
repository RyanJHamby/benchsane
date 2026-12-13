# SPDX-License-Identifier: Apache-2.0
"""Find speed claims in free text (PR bodies, commit messages) so they can be checked.

Rule-based and deliberately cautious: a sentence counts as a claim only when it says something got
faster or slower. A magnitude is read only when the sentence carries one unambiguous number; ranges,
several numbers and percent changes on unnamed metrics leave it unset rather than guess.

Magnitudes are time ratios, new over old: "2x faster" is 0.5, "1.2x slower" is 1.2. "N% faster" is read
as N% less time (1 - N/100), which is the common reading but not the only one, so it's marked
`ambiguous_percent`. Prefer explicit claims (`--claim "2x faster"`) when you control the wording.
"""
from __future__ import annotations

import re

_NUM = r"(\d+(?:[.,]\d+)*)"
_W = r"(?<![-\w])"  # not inside a hyphenated name like faster-whisper or go-faster
_E = r"(?![-\w])"

FACTOR = [
    (re.compile(rf"{_NUM}\s*(?:x|×|times)\s+(?:as\s+)?(faster|quicker|slower){_E}", re.IGNORECASE), None),
    (re.compile(rf"{_NUM}\s*\**\s*(?:x|×)\**\s+(?:\w+\s+){{0,2}}(?:speed-?up){_E}", re.IGNORECASE), "faster"),
    (re.compile(rf"speed-?up\s+(?:of\s+|is\s+|by\s+)?(?:about\s+|~)?{_NUM}\s*(?:x|×)", re.IGNORECASE), "faster"),
    (re.compile(rf"median\s+speed-?up\s+{_NUM}\s*(?:x|×)", re.IGNORECASE), "faster"),
]
PERCENT = [
    (re.compile(rf"{_NUM}\s*%\s+(faster|quicker|slower){_E}", re.IGNORECASE), None),
    (re.compile(rf"{_NUM}\s*%\s+less\s+(?:time|latency|wall[- ]time)", re.IGNORECASE), "faster"),
    (re.compile(rf"{_NUM}\s*%\s+more\s+(?:time|latency)", re.IGNORECASE), "slower"),
    (re.compile(rf"{_NUM}\s*%\s+(?:reduction|decrease|drop)\s+in\s+(?:\w+\s+){{0,2}}(?:time|latency|runtime)", re.IGNORECASE), "faster"),
    (re.compile(rf"(?:time|latency|runtime)\s+(?:by\s+)?(?:about\s+|~)?{_NUM}\s*%", re.IGNORECASE), None),  # direction from verbs
]
RANGE = re.compile(r"\d(?:[.,]\d+)?\s*(?:x|×|%)?\s*(?:-|–|to)\s*\d+(?:[.,]\d+)?\s*(?:x|×|%|times)", re.IGNORECASE)

FASTER = re.compile(
    rf"{_W}(?:faster|quicker|speeds?\s+up|sped\s+up|"
    r"(?:reduc|lower|cut|decreas)\w*\s+(?:\w+\s+){0,3}(?:latency|run\s*time|runtime|response\s+time|wall[- ]time|execution\s+time|overhead)|"
    r"(?:improv|boost|increas)\w*\s+(?:\w+\s+){0,3}(?:performance|throughput|responsiveness|speed)|"
    r"(?:better|higher)\s+(?:\w+\s+(?:and|&)\s+)?(?:performance|throughput|speed)|"
    rf"performance\s+(?:gain|improvement|boost)s?|perf\s+(?:gain|improvement)s?){_E}", re.IGNORECASE)
SLOWER = re.compile(
    rf"{_W}(?:slower|slows?\s+down|slowed\s+down|"
    r"(?:increas|rais)\w*\s+(?:\w+\s+){0,3}(?:latency|run\s*time|runtime|response\s+time)|"
    rf"performance\s+regressions?|perf\s+regressions?){_E}", re.IGNORECASE)
PERF_PREFIX = re.compile(r"^\s*(?:\W\s*)?perf(?:\([^)]*\))?!?:", re.IGNORECASE)
NEGATED = re.compile(
    r"\b(?:not|no|isn't|aren't|wasn't|weren't|never|n't)\s+(?:\w+\s+){0,2}(?:faster|slower|quicker|speed-?up)|"
    r"\bno\s+(?:gain|loss|change|difference|speed-?up|regression)|\bon\s+par\b|\bwithin\s+noise\b", re.IGNORECASE)
ATTRIBUTIVE = re.compile(r"\b(?:the|a)\s+(?:faster|slower|quicker)\s+(?:one|path|backends?|version|variant|ones)\b|\bcounts?\s+as\s+slower", re.IGNORECASE)
BOUND = re.compile(r"\b(?:over|more\s+than|at\s+least|up\s+to|less\s+than)\s+\**\d", re.IGNORECASE)
LIST = re.compile(r"\d(?:[.,]\d+)?\s*,\s*\d(?:[.,]\d+)?(?:\s*,\s*\d(?:[.,]\d+)?)*\s*(?:,\s*)?(?:and\s+\d(?:[.,]\d+)?\s*)?(?:x|×|times)\s", re.IGNORECASE)
SPECULATIVE = re.compile(r"\b(?:should|could|might|may|would|expect(?:s|ed)?\s+(?:a|an|to|it)|predicted\s+(?:to|\d)|if\s+wrong)\b", re.IGNORECASE)


def _num(s):
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        return float(s.replace(",", ""))  # 1,422.1
    if "," in s and "." not in s and s.count(",") == 1:
        return float(s.replace(",", "."))  # 1,5 (decimal comma)
    try:
        return float(s)
    except ValueError:
        return 0.0  # something like 1.2.3: not a magnitude


def classify(sentence):
    """One sentence -> {"claim", "direction", "ratio", "basis"}. ratio is new/old time, or None."""
    s = sentence.strip()
    none = {"claim": False, "direction": None, "ratio": None, "basis": None}
    if not s or NEGATED.search(s) or ATTRIBUTIVE.search(s):
        return none
    hits = []  # (direction, ratio, basis)
    for rx, fixed in FACTOR:
        for m in rx.finditer(s):
            n = _num(m.group(1))
            d = fixed or ("slower" if m.group(2).lower() == "slower" else "faster")
            if n > 0:
                hits.append((d, n if d == "slower" else 1 / n, "factor"))
    for rx, fixed in PERCENT:
        for m in rx.finditer(s):
            n = _num(m.group(1))
            d = fixed or (m.group(2).lower() if m.lastindex and m.lastindex >= 2 else None)
            if d in ("quicker",):
                d = "faster"
            if d is None:
                d = "faster" if FASTER.search(s) and not SLOWER.search(s) else ("slower" if SLOWER.search(s) and not FASTER.search(s) else None)
            if d and 0 < n < 100:
                hits.append((d, 1 - n / 100 if d == "faster" else 1 + n / 100, "ambiguous_percent"))
    fast, slow = bool(FASTER.search(s) or PERF_PREFIX.search(s)), bool(SLOWER.search(s))
    dirs = {h[0] for h in hits} or ({"faster"} if fast else set()) | ({"slower"} if slow else set())
    if len(dirs) != 1:
        return none  # nothing, or both directions in one sentence: leave it to a person
    direction = dirs.pop()
    if not hits and SPECULATIVE.search(s):
        return none
    ratios = {float(f"{h[1]:.6g}") for h in hits}
    exact = len(ratios) == 1 and not (RANGE.search(s) or BOUND.search(s) or LIST.search(s))
    ratio = ratios.pop() if exact else None
    basis = hits[0][2] if ratio is not None else ("range_or_several" if hits else "qualitative")
    return {"claim": True, "direction": direction, "ratio": ratio, "basis": basis}


_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`*(\[])|\n+")
_CODE = re.compile(r"```.*?```", re.DOTALL)


def extract(text):
    """All speed claims in a PR body or commit message, in order, skipping code blocks and table rows."""
    text = _CODE.sub(" ", text or "")
    out = []
    for raw in _SPLIT.split(text):
        sent = raw.strip(" \t-*#>")
        if not sent or sent.startswith("|"):
            continue
        c = classify(sent)
        if c["claim"]:
            out.append(dict(c, text=sent))
    return out


def parse_claim(text):
    """An explicit claim such as "2x faster", "15% faster" or "1.3x slower" -> classify() result; raises if unclear.

    A bare "faster" or "slower" is a direction-only claim.
    """
    if text.strip().lower() in ("faster", "slower"):
        return {"claim": True, "direction": text.strip().lower(), "ratio": None, "basis": "explicit_direction"}
    c = classify(text)
    if not c["claim"] or c["ratio"] is None:
        raise ValueError(f"can't read a single speed claim from {text!r}; try '2x faster' or '15% faster'")
    return c
