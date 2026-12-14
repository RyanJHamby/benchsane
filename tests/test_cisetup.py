"""init-ci / ci_recipe: detection from manifests, and generated workflows that only use real Action inputs."""
import json
import re
from pathlib import Path

import pytest

import benchsane
from benchsane import cisetup, cli
from benchsane.suites import TOOLS

ROOT = Path(__file__).resolve().parents[1]

PROJECTS = {
    "rust-criterion": {"Cargo.toml": '[dev-dependencies]\ncriterion = "0.5"\n\n[[bench]]\nname = "parse"\nharness = false\n'},
    "rust-libtest": {"Cargo.toml": "[package]\nname = 'x'\n", "benches/b.rs": "#![feature(test)]\nextern crate test;\n"},
    "go": {"go.mod": "module example.com/x\n"},
    "python-pytest-benchmark": {"pyproject.toml": '[project.optional-dependencies]\ntest = ["pytest-benchmark>=4"]\n'},
    "javascript-benchmarkjs": {"package.json": json.dumps({"devDependencies": {"benchmark": "^2"}, "scripts": {"bench": "node b.js"}})},
    "cpp-google-benchmark": {"CMakeLists.txt": "find_package(benchmark REQUIRED)\ntarget_link_libraries(b benchmark::benchmark)\n"},
    "java-jmh": {"pom.xml": "<dependency><groupId>org.openjdk.jmh</groupId><artifactId>jmh-core</artifactId></dependency>"},
    "dotnet-benchmarkdotnet": {"src/Bench/Bench.csproj": '<PackageReference Include="BenchmarkDotNet" Version="0.14.0" />'},
}


def make(tmp_path, files):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return str(tmp_path)


def action_inputs():
    text = (ROOT / "action.yml").read_text()
    block = text.split("\ninputs:\n", 1)[1].split("\noutputs:\n", 1)[0]
    return set(re.findall(r"^  ([a-z][a-z-]*):", block, re.M))


@pytest.mark.parametrize("eco", sorted(PROJECTS))
def test_detects_each_ecosystem(tmp_path, eco):
    r = cisetup.recipe(make(tmp_path, PROJECTS[eco]))
    assert r.ecosystem == eco
    assert r.tool in TOOLS
    assert r.evidence and r.reason


def test_ecosystem_list_matches_detectors_and_stubs():
    assert set(cisetup.ECOSYSTEMS) == set(PROJECTS) == set(cisetup._STUBS)
    for eco in cisetup.ECOSYSTEMS:
        assert cisetup.recipe("/nonexistent", ecosystem=eco).ecosystem == eco


@pytest.mark.parametrize("eco", sorted(PROJECTS))
def test_github_workflow_uses_only_real_inputs(tmp_path, eco):
    text = cisetup.github(cisetup.recipe(make(tmp_path, PROJECTS[eco])))
    step = text.split("uses: RyanJHamby/benchsane@v0\n", 1)[1]
    keys = re.findall(r"^          ([a-z-]+):", step, re.M)
    assert keys and set(keys) <= action_inputs(), set(keys) - action_inputs()
    assert "fetch-depth: 0" in text and "pull_request_target" not in text.replace("never pull_request_target", "")
    for value in re.findall(r'^          (?:run|setup|output-file-path): (".*?")(?:   #.*)?$', step, re.M):
        json.loads(value)  # double-quoted scalars must be valid escapes


def test_github_workflow_is_valid_yaml(tmp_path):
    yaml = pytest.importorskip("yaml")
    for eco, files in PROJECTS.items():
        d = tmp_path / eco
        d.mkdir()
        r = cisetup.recipe(make(d, files))
        doc = yaml.safe_load(cisetup.github(r))
        steps = doc["jobs"]["bench"]["steps"]
        bench = next(s for s in steps if s.get("uses", "").startswith("RyanJHamby/benchsane@"))
        assert bench["with"]["run"] == r.run and bench["with"]["tool"] == r.tool
        gl = yaml.safe_load(cisetup.gitlab(r))
        assert gl["include"][0]["inputs"]["run"] == r.run


def test_gitlab_pins_the_package_version(tmp_path):
    text = cisetup.gitlab(cisetup.recipe(make(tmp_path, PROJECTS["go"])))
    assert f"benchsane/benchsane@{benchsane.__version__}" in text


def test_todos_are_reported(tmp_path):
    r = cisetup.recipe(make(tmp_path, PROJECTS["cpp-google-benchmark"]))
    assert any("TODO_benchmark_binary" in t for t in r.todos)
    assert not cisetup.recipe(make(tmp_path / "g", PROJECTS["go"])).todos


def test_criterion_picks_the_single_bench_target(tmp_path):
    r = cisetup.recipe(make(tmp_path, PROJECTS["rust-criterion"]))
    assert "--bench parse " in r.run and "--output-format bencher" in r.run and not r.todos


def test_python_with_uv_lock_builds_env_per_worktree(tmp_path):
    files = dict(PROJECTS["python-pytest-benchmark"], **{"uv.lock": ""})
    r = cisetup.recipe(make(tmp_path, files))
    assert r.setup == "uv sync --all-extras" and r.run.startswith("uv run --no-sync pytest")


def test_nothing_found(tmp_path, capsys):
    with pytest.raises(LookupError):
        cisetup.recipe(str(tmp_path))
    assert cli.main(["init-ci", str(tmp_path)]) == 2
    assert "Pass --tool" in capsys.readouterr().err
    assert cisetup.recipe(str(tmp_path), tool="hyperfine").todos


def test_cli_write_and_refuse_overwrite(tmp_path, capsys):
    d = make(tmp_path, PROJECTS["go"])
    assert cli.main(["init-ci", d, "--write"]) == 0
    target = tmp_path / ".github/workflows/benchsane.yml"
    assert "tool: go" in target.read_text()
    assert cli.main(["init-ci", d, "--write"]) == 2
    assert cli.main(["init-ci", d, "--write", "--force"]) == 0
    capsys.readouterr()
    assert cli.main(["init-ci", d, "--list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["ecosystem"] == "go"
    assert cli.main(["init-ci", d, "--ci", "gitlab"]) == 0
    assert "component: gitlab.com/ryanjhamby/benchsane/benchsane@" in capsys.readouterr().out


def test_real_project_shapes(tmp_path):
    """Layouts from the field-test forks: criterion in a workspace member, benchmark.js in benches/,
    pytest-benchmark in a dependency group, and criterion next to nightly #[bench] targets."""
    ws = make(tmp_path / "ws", {"Cargo.toml": '[workspace]\nmembers = ["crates/core"]\n',
                                "crates/core/Cargo.toml": '[dev-dependencies]\ncriterion = "0.5"\n[[bench]]\nname = "perf"\nharness = false\n'})
    assert "--bench perf " in cisetup.recipe(ws).run
    js = make(tmp_path / "js", {"Cargo.toml": "[package]\n", "benches/pnpm-lock.yaml": "",
                                "benches/package.json": json.dumps({"dependencies": {"benchmark": "^2"}, "scripts": {"bench": "ts-node b.ts"}})})
    r = cisetup.recipe(js)
    assert (r.ecosystem, r.output) == ("javascript-benchmarkjs", "benches/output.txt")
    assert r.run.startswith("cd benches && ") and "pnpm" in r.setup
    py = make(tmp_path / "py", {"pyproject.toml": '[dependency-groups]\ndev = ["pytest-benchmark"]\n'})
    assert cisetup.recipe(py).setup == "uv sync --all-extras --all-groups"
    both = make(tmp_path / "both", {"Cargo.toml": "[workspace]\n", "a/Cargo.toml": 'criterion = "0.8"\n', "a/benches/x.rs": "",
                                    "b/Cargo.toml": "[package]\n", "b/benches/y.rs": "#![feature(test)]\n"})
    assert [r.ecosystem for r in cisetup.detect(both)] == ["rust-criterion", "rust-libtest"]
    assert cisetup.recipe(both, ecosystem="rust-libtest").run == "cargo bench > output.txt"
