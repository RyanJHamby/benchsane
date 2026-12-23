import json
import random
import subprocess
from importlib import resources

import jsonschema
import pytest
from test_runrecord import (
    run_dir,  # noqa: F401  (fixture: a real, verified bench run directory)
)

from benchsane import cli, ledger, ledgerstore


def schema(name):
    return json.loads((resources.files("benchsane") / "schemas" / f"{name}.schema.json").read_text())


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*a):
        return subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    shas = []
    for i in range(7):
        (tmp_path / "f.txt").write_text(str(i))
        git("add", ".")
        git("commit", "-qm", f"c{i}")
        shas.append(git("rev-parse", "HEAD"))
    git("tag", "v1", shas[0])
    monkeypatch.chdir(tmp_path)
    return tmp_path, shas


def record(base, head, slowdown=0.0, mode="ab", n=16, seed=0, names=("parse", "render")):
    rng = random.Random(seed)
    raw, benches = {}, []
    for name in names:
        b = [1.0 + rng.gauss(0, 0.01) for _ in range(n)]
        h = [x * (1 + (slowdown if name == "parse" else 0.0)) * (1 + rng.gauss(0, 0.01)) for x in b]
        raw[name] = {"base": b, "head": h}
        benches.append({"name": name, "unit": "s", "bigger_is_better": False})
    return {"mode": mode, "refs": {"base": base, "head": head}, "created_at": "2026-12-15T00:00:00Z",
            "design": {"blocks": n}, "benchmarks": benches, "raw": raw}


def put(tmp_path, base, head, **kw):
    f = tmp_path / f"{head[:8]}-{kw.get('seed', 0)}.json"
    f.write_text(json.dumps(record(base, head, **kw)))
    return str(f)


def test_append_and_status_find_creep_and_attribute_it(repo):
    root, shas = repo
    for i in range(1, 7):
        ledgerstore.append(put(root, shas[i - 1], shas[i], slowdown=0.03, seed=i))
    e = ledgerstore.read(shas[3])
    jsonschema.validate(e, schema("ledger-entry"))
    s = ledgerstore.status("v1", budget=0.05)
    jsonschema.validate(s, schema("ledger-status"))
    by = {r["name"]: r for r in s["benchmarks"]}
    assert s["entries"] == 6 and not s["gaps"] and not s["skipped"]
    assert by["parse"]["slower"] and by["parse"]["over_budget"] and 0.15 < by["parse"]["drift"] < 0.25
    assert not by["render"]["slower"] and s["slower"] == ["parse"]
    assert len(by["parse"]["top"]) == 3
    assert "largest contributions" in ledgerstore.render(s)


def test_append_keeps_the_configured_identity(repo):
    root, shas = repo
    ledgerstore.append(put(root, shas[0], shas[1]))
    out = subprocess.run(["git", "log", "-1", "--format=%an <%ae>", ledgerstore.NOTES_REF], cwd=root, check=True,
                         capture_output=True, text=True).stdout.strip()
    assert out == "t <t@example.invalid>"


def test_gaps_spanning_entries_and_overlaps(repo):
    root, shas = repo
    ledgerstore.append(put(root, shas[0], shas[1]))
    ledgerstore.append(put(root, shas[1], shas[3]))  # spans c2 and c3: allowed, no gap
    ledgerstore.append(put(root, shas[4], shas[5]))  # c4 never measured: gap 3..4
    ledgerstore.append(put(root, shas[2], shas[6]))  # reaches back past c5's entry: double counts, left out
    s = ledgerstore.status("v1")
    assert {(g["benchmark"], g["from"], g["to"]) for g in s["gaps"]} >= {("parse", shas[3], shas[4])}
    tail = [g for g in s["gaps"] if g["to"] == shas[6]]
    assert tail and tail[0]["from"] == shas[5] and tail[0]["commits"] == 1
    assert {k["commit"] for k in s["skipped"]} == {shas[6]}
    assert s["benchmarks"][0]["entries"] == 3
    assert "Coverage gaps" in ledgerstore.render(s)


def test_append_refuses_bad_entries(repo):
    root, shas = repo
    with pytest.raises(ValueError, match="A/A"):
        ledgerstore.append(put(root, shas[0], shas[1], mode="aa"))
    with pytest.raises(ValueError, match="not an ancestor"):
        ledgerstore.append(put(root, shas[2], shas[1]))
    with pytest.raises(ValueError, match="same commit"):
        ledgerstore.append(put(root, shas[1], shas[1]))
    with pytest.raises(ValueError, match="not a commit"):
        ledgerstore.append(put(root, "0" * 40, shas[1]))
    ledgerstore.append(put(root, shas[0], shas[1]))
    with pytest.raises(ValueError, match="already has"):
        ledgerstore.append(put(root, shas[0], shas[1], seed=5))
    first = ledgerstore.read(shas[1])["benchmarks"]["parse"]["d"]
    ledgerstore.append(put(root, shas[0], shas[1], seed=5), force=True)
    assert ledgerstore.read(shas[1])["benchmarks"]["parse"]["d"] != first


def test_status_errors_and_foreign_notes(repo):
    root, shas = repo
    with pytest.raises(ValueError, match="not an ancestor"):
        ledgerstore.status("main", "v1")
    empty = ledgerstore.status("v1")
    assert empty["benchmarks"] == [] and "No ledger entries" in ledgerstore.render(empty)
    subprocess.run(["git", "notes", f"--ref={ledgerstore.NOTES_REF}", "add", "-m", '{"schema": "other"}', shas[2]],
                   cwd=root, check=True)
    with pytest.raises(ValueError, match="not a benchsane.ledger-entry"):
        ledgerstore.status("v1")


def test_cli_exit_codes(repo, capsys):
    root, shas = repo
    for i in range(1, 5):
        assert cli.main(["ledger", "append", put(root, shas[i - 1], shas[i], slowdown=0.03, seed=i)]) == 0
    assert "git push origin refs/notes/benchsane" in capsys.readouterr().out
    # c5 and c6 unmeasured: over budget wins over the gap
    assert cli.main(["ledger", "status", "--since", "v1", "--budget", "0.02", "--fail-over-budget"]) == 6
    assert cli.main(["ledger", "status", "--since", "v1", "--budget", "0.5", "--fail-over-budget"]) == 7
    assert cli.main(["ledger", "status", "--since", "v1", "--budget", "0.5", "--fail-over-budget", "--allow-gaps"]) == 0
    assert cli.main(["ledger", "status", "--since", "v1", "--fail-over-budget"]) == 2
    assert cli.main(["ledger", "status", "--since", "nope"]) == 2
    assert cli.main(["ledger", "append", str(root / "missing.json")]) == 2
    capsys.readouterr()
    assert cli.main(["ledger", "status", "--since", "v1", "--until", shas[4], "--json"]) == 0
    s = json.loads(capsys.readouterr().out)
    assert s["entries"] == 4 and s["gaps"] == [] and s["slower"] == ["parse"]


def test_context_changes_are_flagged(repo):
    root, shas = repo
    for i, py in ((1, "CPython 3.12.1"), (2, "CPython 3.13.0")):
        ledgerstore.append(put(root, shas[i - 1], shas[i], seed=i))
        e = ledgerstore.read(shas[i])
        e["context"] = {"image": None, "runner_arch": None, "instance": None, "python": py}
        subprocess.run(["git", "notes", f"--ref={ledgerstore.NOTES_REF}", "add", "-f", "-m", json.dumps(e), shas[i]],
                       cwd=root, check=True)
    s = ledgerstore.status("v1", shas[2])
    assert s["contexts"] == 2 and "different environments" in ledgerstore.render(s)


def test_entry_schema_matches_ledger_module():
    assert schema("ledger-entry")["properties"]["schema"]["const"] == ledger.SCHEMA_ENTRY


def test_append_from_a_verified_run_directory(run_dir):  # noqa: F811
    e = ledgerstore.append(str(run_dir))
    assert e["run_id"] and e["context"]["python"]
    jsonschema.validate(ledgerstore.read(e["refs"]["head"]), schema("ledger-entry"))
    bench = run_dir / "bench.json"
    bench.write_text(bench.read_text().replace('"mode": "ab"', '"mode": "ab" '))
    with pytest.raises(ValueError, match="doesn't verify"):
        ledgerstore.append(str(run_dir), force=True)
