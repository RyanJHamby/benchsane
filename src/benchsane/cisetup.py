# SPDX-License-Identifier: Apache-2.0
"""Write a CI job that runs a project's benchmark suite under `bench`, from what the project already uses.

`benchsane init-ci` and the MCP tool `ci_recipe` both call `recipe()`. Detection only reads a handful of manifest
files (Cargo.toml, go.mod, pyproject.toml, package.json, ...) and never runs anything. When a command can't be
inferred (a benchmark binary's name, a .NET project path), the line carries `TODO` and `todos` says what to fill in.
"""
from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field

from . import __version__

FIELD = "https://github.com/RyanJHamby/benchsane/blob/main/docs/MIGRATING.md#run-time"


@dataclass
class Recipe:
    ecosystem: str
    tool: str
    run: str
    output: str
    setup: str = ""
    toolchain: list[str] = field(default_factory=list)  # GitHub Actions steps, YAML lines indented under `steps:`
    image: str = "python:3.12"  # GitLab: any image with the toolchain and python3 >= 3.10
    reason: str = ""
    evidence: str = ""  # where this recipe's shape was run for real, or that it wasn't
    notes: list[str] = field(default_factory=list)

    @property
    def todos(self) -> list[str]:
        return [f"{k}: {v}" for k, v in (("run", self.run), ("setup", self.setup), ("output", self.output)) if "TODO" in v]

    def to_dict(self) -> dict[str, object]:
        return {"ecosystem": self.ecosystem, "tool": self.tool, "run": self.run, "setup": self.setup,
                "output_file_path": self.output, "reason": self.reason, "evidence": self.evidence,
                "notes": self.notes, "todos": self.todos}


def _read(path: str, limit: int = 1_000_000) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def _any(root: str, patterns: list[str]) -> str:
    """Concatenated text of the files matching the globs (top two levels only)."""
    out = []
    for pat in patterns:
        for p in sorted(glob.glob(os.path.join(root, pat)))[:20]:
            out.append(_read(p))
    return "\n".join(out)


SKIP = {"target", "node_modules", "vendor", ".git", "build", "dist"}


def _manifests(root: str, name: str, depth: int = 2) -> list[str]:
    """Paths of `name` at the root and up to `depth` directories below it, root first."""
    out = []
    for dirpath, dirs, files in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        level = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".")) if level < depth else []
        if name in files:
            out.append(os.path.join(dirpath, name))
    return out


def _rust(root: str) -> list[Recipe]:
    if not os.path.exists(os.path.join(root, "Cargo.toml")):
        return []
    found = []
    crit: list[str] = []
    libtest = False
    for path in _manifests(root, "Cargo.toml"):
        text, crate = _read(path), os.path.dirname(path)
        declared = re.findall(r'\[\[bench\]\][^\[]*?name\s*=\s*"([^"]+)"', text, re.S)
        files = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(crate, "benches", "*.rs")))
        if "criterion" in text:
            crit += declared or files
        if re.search(r"feature\s*\(\s*test\s*\)", _any(crate, ["benches/*.rs"])):
            libtest = True
    if crit or (not libtest and "criterion" in _any(root, ["Cargo.toml", "*/Cargo.toml", "*/*/Cargo.toml"])):
        name = crit[0] if len(crit) == 1 else "TODO_BENCH_NAME"
        r = Recipe("rust-criterion", "cargo", output="output.txt",
                   run=f"cargo bench --bench {name} -- --warm-up-time 0.1 --measurement-time 0.5 --output-format bencher > output.txt",
                   setup=f"cargo bench --bench {name} --no-run",
                   toolchain=["- uses: dtolnay/rust-toolchain@stable"], image="rust:1",
                   reason="a Cargo.toml in the workspace depends on criterion",
                   evidence="criterion field test (sheeki03/tirith fork): " + FIELD)
        r.notes.append("criterion needs --output-format bencher, and --bench NAME so libtest doesn't get criterion's flags.")
        if len(crit) > 1:
            r.notes.append(f"Several criterion bench targets ({', '.join(crit)}): pick one per job, or one job per target.")
        found.append(r)
    if libtest:
        found.append(Recipe("rust-libtest", "cargo", output="output.txt", run="cargo bench > output.txt", setup="cargo bench --no-run",
                      toolchain=["- run: rustup default nightly   # not `rustup override`: benchsane builds in worktrees elsewhere"],
                      image="rustlang/rust:nightly", reason="benches/*.rs use #![feature(test)] (#[bench] on nightly)",
                      evidence="libtest field test (rust-phf fork): " + FIELD))
    if len(found) > 1:
        found[0].notes.append("Also found #[bench] targets on nightly: `--ecosystem rust-libtest` writes that job.")
    return found


def _go(root: str) -> Recipe | None:
    if not os.path.exists(os.path.join(root, "go.mod")):
        return None
    return Recipe("go", "go", output="output.txt",
                  run="go test -run '^$' -bench . -benchtime=50ms ./... > output.txt",
                  toolchain=["- uses: actions/setup-go@v7", "  with:", "    go-version-file: go.mod"], image="golang:1",
                  reason="go.mod", evidence="go test field tests (sourcegraph/conc, nil-go/konf forks): " + FIELD,
                  notes=["-benchtime=50ms is short on purpose: benchsane repeats the suite itself (docs/COST.md)."])


def _python(root: str) -> Recipe | None:
    text = _any(root, ["pyproject.toml", "setup.cfg", "setup.py", "requirements*.txt", "*/requirements*.txt", "tox.ini"])
    if "pytest-benchmark" not in text and "pytest_benchmark" not in text:
        return None
    pytest = "pytest --benchmark-only --benchmark-json=output.json --benchmark-max-time=0.1 -q"
    groups = "[dependency-groups]" in _read(os.path.join(root, "pyproject.toml"))
    if os.path.exists(os.path.join(root, "uv.lock")) or groups:
        return Recipe("python-pytest-benchmark", "pytest", output="output.json", run=f"uv run --no-sync {pytest}",
                      setup="uv sync --all-extras" + (" --all-groups" if groups else ""), toolchain=["- uses: astral-sh/setup-uv@v7"],
                      reason="pytest-benchmark in the project files, with uv.lock or dependency groups",
                      evidence="pytest-benchmark field tests (modern-di, mathics-core forks): " + FIELD,
                      notes=["setup builds the environment inside each worktree; an env in the main checkout would test the wrong code."])
    return Recipe("python-pytest-benchmark", "pytest", output="output.json", run=f".venv/bin/{pytest}",
                  setup="python3 -m venv .venv && .venv/bin/pip install -q -e . pytest pytest-benchmark",
                  toolchain=["- uses: actions/setup-python@v7", "  with:", "    python-version: \"3.12\""],
                  reason="pytest-benchmark in the project files",
                  evidence="pytest-benchmark field tests (modern-di, mathics-core forks): " + FIELD,
                  notes=["Add your test extras to the pip install in setup if the benchmarks import them."])


def _js(root: str) -> Recipe | None:
    for sub in ("", "bench", "benches", "benchmark", "benchmarks"):
        r = _js_at(root, sub)
        if r:
            return r
    return None


def _js_at(root: str, sub: str) -> Recipe | None:
    d = os.path.join(root, sub)
    try:
        pkg = json.loads(_read(os.path.join(d, "package.json")) or "null")
    except ValueError:
        return None
    if not isinstance(pkg, dict):
        return None
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    if "benchmark" not in deps:
        return None
    scripts = pkg.get("scripts", {})
    script = next((s for s in ("bench", "benchmark") if s in scripts), None)
    if os.path.exists(os.path.join(d, "pnpm-lock.yaml")):
        install, runner = "npx -y pnpm install --frozen-lockfile", "npx -y pnpm run --silent"
    elif os.path.exists(os.path.join(d, "yarn.lock")):
        install, runner = "npx -y yarn install --frozen-lockfile", "npx -y yarn run --silent"
    else:
        install, runner = ("npm ci" if os.path.exists(os.path.join(d, "package-lock.json")) else "npm install"), "npm run --silent"
    cd = f"cd {sub} && " if sub else ""
    out = f"{sub}/output.txt" if sub else "output.txt"
    run = f"{cd}{runner} {script} > output.txt" if script else f"{cd}node TODO_bench_file.js > output.txt"
    return Recipe("javascript-benchmarkjs", "benchmarkjs", output=out, run=run, setup=cd + install,
                  toolchain=["- uses: actions/setup-node@v7", "  with:", "    node-version: lts/*"], image="node:lts",
                  reason=f"{sub + '/' if sub else ''}package.json depends on benchmark (benchmark.js)",
                  evidence="benchmark.js field test (vue-compiler fork): " + FIELD,
                  notes=["Lower the suite's maxTime: benchsane repeats the suite itself."])


def _cpp(root: str) -> Recipe | None:
    text = _any(root, ["CMakeLists.txt", "*/CMakeLists.txt", "conanfile.*", "vcpkg.json", "meson.build"])
    if not re.search(r"benchmark::benchmark|google[-_]?benchmark|find_package\s*\(\s*benchmark|\"benchmark\"", text):
        return None
    return Recipe("cpp-google-benchmark", "googlecpp", output="output.json",
                  setup="cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j",
                  run="./build/TODO_benchmark_binary --benchmark_min_time=0.05s --benchmark_format=json --benchmark_out=output.json > /dev/null",
                  image="gcc:14", reason="CMake or package manifest references Google Benchmark",
                  evidence="Google Benchmark field test (yse-soundengine fork): " + FIELD,
                  notes=["Name the benchmark binary. Install your build dependencies in a step before benchsane."])


def _jvm(root: str) -> Recipe | None:
    if "jmh" in _read(os.path.join(root, "pom.xml")).lower():
        return Recipe("java-jmh", "jmh", output="output.json", setup="mvn -q -B -DskipTests package",
                      run="java -jar target/benchmarks.jar -wi 1 -i 3 -f 1 -rf json -rff output.json",
                      toolchain=["- uses: actions/setup-java@v6", "  with:", "    distribution: temurin", "    java-version: \"21\""],
                      image="maven:3-eclipse-temurin-21", reason="pom.xml references JMH",
                      evidence="Parser tested on JMH JSON; no field test of this workflow yet.",
                      notes=["target/benchmarks.jar is the JMH archetype's name; change it if your build names the jar differently."])
    gradle = _any(root, ["build.gradle", "build.gradle.kts", "*/build.gradle", "*/build.gradle.kts"])
    if "jmh" in gradle.lower():
        return Recipe("java-jmh", "jmh", output="build/results/jmh/results.json", run="./gradlew -q jmh",
                      toolchain=["- uses: actions/setup-java@v6", "  with:", "    distribution: temurin", "    java-version: \"21\""],
                      image="eclipse-temurin:21", reason="Gradle build uses the JMH plugin",
                      evidence="Parser tested on JMH JSON; no field test of this workflow yet.",
                      notes=["Set resultFormat = 'JSON' and short warmupIterations/iterations/fork in the jmh {} block."])
    return None


def _dotnet(root: str) -> Recipe | None:
    projs = [p for p in glob.glob(os.path.join(root, "**", "*.csproj"), recursive=True)[:200] if "BenchmarkDotNet" in _read(p)]
    if not projs:
        return None
    proj = os.path.relpath(projs[0], root) if len(projs) == 1 else "TODO_path/Benchmarks.csproj"
    return Recipe("dotnet-benchmarkdotnet", "benchmarkdotnet", output="bdn/results/TODO_Namespace.Class-report-full-compressed.json",
                  run=f"dotnet run -c Release --project {proj} -- --filter '*' --job short --exporters json --artifacts bdn",
                  toolchain=["- uses: actions/setup-dotnet@v6", "  with:", "    dotnet-version: \"8.0.x\""],
                  image="mcr.microsoft.com/dotnet/sdk:8.0", reason="a .csproj references BenchmarkDotNet",
                  evidence="Parser tested on BenchmarkDotNet JSON; no field test of this workflow yet.",
                  notes=["BenchmarkDotNet writes one JSON per benchmark class under bdn/results/: point output at one, "
                         "or filter to one class per job."])


DETECTORS = [_rust, _go, _python, _js, _cpp, _jvm, _dotnet]
ECOSYSTEMS = ("rust-criterion", "rust-libtest", "go", "python-pytest-benchmark", "javascript-benchmarkjs",
              "cpp-google-benchmark", "java-jmh", "dotnet-benchmarkdotnet")


def detect(root: str) -> list[Recipe]:
    out: list[Recipe] = []
    for d in DETECTORS:
        r = d(root)
        out += r if isinstance(r, list) else [r] if r is not None else []
    return out


def generic(tool: str) -> Recipe:
    return Recipe("custom", tool, output="TODO_output_file", run="TODO: command that writes TODO_output_file",
                  reason=f"--tool {tool}", evidence="Fill in the run and output; see docs/INPUT-FORMATS.md for what each format reads.")


def _q(s: str) -> str:
    return json.dumps(s)  # a JSON string is a valid YAML double-quoted scalar


def github(r: Recipe) -> str:
    lines = [
        f"# benchsane: benchmark regression check ({r.ecosystem}). Written by `benchsane init-ci` {__version__}.",
        "# On each PR it runs the suite on the PR's base and head, alternating on one runner, and writes a",
        "# verdict per benchmark (slower, faster, or no real change) to the job summary.",
        f"# Detected from: {r.reason}. Evidence: {r.evidence}",
        "# pull_request, never pull_request_target: this job runs the PR's code, so it must not see secrets.",
        "name: benchsane",
        "on:",
        "  pull_request:",
        "permissions:",
        "  contents: read",
        "jobs:",
        "  bench:",
        "    runs-on: ubuntu-latest   # calibrated on GitHub's Linux runners; macOS runners are too noisy for small changes",
        "    steps:",
        "      - uses: actions/checkout@v7",
        "        with:",
        "          fetch-depth: 0   # the base commit must be reachable",
    ]
    lines += ["      " + s for s in r.toolchain]
    lines += ["      - uses: RyanJHamby/benchsane@v0", "        with:", f"          tool: {r.tool}",
              f"          output-file-path: {_q(r.output)}", f"          run: {_q(r.run)}"]
    if r.setup:
        lines.append(f"          setup: {_q(r.setup)}   # runs once in each checkout (base and PR)")
    lines += ["          max-minutes: \"30\"           # stop starting new rounds after this long",
              "          fail-on-regression: \"true\"  # fail the check when a benchmark got slower"]
    lines += [f"# Note: {n}" for n in r.notes]
    return "\n".join(lines) + "\n"


def gitlab(r: Recipe) -> str:
    lines = [f"# benchsane: benchmark regression check ({r.ecosystem}) on merge request pipelines.",
             f"# Detected from: {r.reason}. Evidence: {r.evidence}",
             "include:", f"  - component: gitlab.com/ryanjhamby/benchsane/benchsane@{__version__}", "    inputs:",
             f"      tool: {r.tool}", f"      run: {_q(r.run)}", f"      output-file-path: {_q(r.output)}",
             f"      image: {r.image}   # needs your toolchain and python3 >= 3.10"]
    if r.setup:
        lines.append(f"      setup: {_q(r.setup)}")
    lines += [f"# Note: {n}" for n in r.notes]
    return "\n".join(lines) + "\n"


def recipe(root: str = ".", tool: str | None = None, ecosystem: str | None = None) -> Recipe:
    """The recipe for a project: by ecosystem name, else detected (filtered to --tool if given), else a generic one."""
    if ecosystem:
        found = [r for r in detect(root) if r.ecosystem == ecosystem]
        if found:
            return found[0]
        stub = _STUBS.get(ecosystem)
        if stub is None:
            raise ValueError(f"unknown ecosystem {ecosystem!r}; one of {', '.join(ECOSYSTEMS)}")
        made: Recipe = stub()
        return made
    found = detect(root)
    if tool:
        found = [r for r in found if r.tool == tool]
    if found:
        return found[0]
    if tool:
        return generic(tool)
    raise LookupError("no benchmark harness found (looked for criterion/cargo bench, go.mod, pytest-benchmark, "
                      "benchmark.js, Google Benchmark, JMH, BenchmarkDotNet). Pass --tool or --ecosystem.")


def _stub_dir(files: dict[str, str]) -> Recipe:
    """Recipe for an ecosystem without a project: run its detector on an in-memory stand-in."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        return detect(d)[0]


_STUBS = {
    "rust-criterion": lambda: _stub_dir({"Cargo.toml": "[dev-dependencies]\ncriterion = \"0.5\"\n", "benches/my_bench.rs": ""}),
    "rust-libtest": lambda: _stub_dir({"Cargo.toml": "[package]\n", "benches/b.rs": "#![feature(test)]\n"}),
    "go": lambda: _stub_dir({"go.mod": "module example\n"}),
    "python-pytest-benchmark": lambda: _stub_dir({"pyproject.toml": "pytest-benchmark\n", "uv.lock": ""}),
    "javascript-benchmarkjs": lambda: _stub_dir({"package.json": '{"devDependencies": {"benchmark": "*"}, "scripts": {"bench": "node bench.js"}}',
                                                 "package-lock.json": "{}"}),
    "cpp-google-benchmark": lambda: _stub_dir({"CMakeLists.txt": "find_package(benchmark REQUIRED)\n"}),
    "java-jmh": lambda: _stub_dir({"pom.xml": "<artifactId>jmh-core</artifactId>"}),
    "dotnet-benchmarkdotnet": lambda: _stub_dir({"Bench/Bench.csproj": "BenchmarkDotNet"}),
}
