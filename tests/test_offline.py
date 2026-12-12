"""benchsane must work air-gapped: no command in the core package opens a network connection.

Each command runs in a fresh interpreter where every socket connect and DNS lookup raises. The
benchmark commands it runs are separate processes, so they're unaffected; only benchsane itself is
being tested.
"""
import ast
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "benchsane"
NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib", "smtplib", "telnetlib", "xmlrpc"}
ALLOWED = {"mcp_server.py"}  # speaks MCP over stdio; imports nothing from the network modules either, but is optional

GUARD = textwrap.dedent("""
    import socket, sys
    def refuse(*a, **k):
        raise RuntimeError("benchsane tried to use the network")
    socket.socket.connect = refuse
    socket.socket.connect_ex = refuse
    socket.create_connection = refuse
    socket.getaddrinfo = refuse
    socket.gethostbyname = refuse
    from benchsane import cli
    sys.exit(cli.main(sys.argv[1:]))
""")


def test_core_modules_import_no_network_libraries():
    offenders = []
    for path in SRC.glob("*.py"):
        if path.name in ALLOWED:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            offenders += [f"{path.name}: {n}" for n in names if n.split(".")[0] in NETWORK_MODULES]
    assert not offenders


def run_offline(args, cwd):
    return subprocess.run([sys.executable, "-c", GUARD, *args], cwd=cwd, capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "bench.py").write_text('open("out.txt", "w").write("BenchmarkA-8  10  100 ns/op\\n")\n')
    (tmp_path / ".gitignore").write_text("out.txt\nres/\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("tag", "base")
    return tmp_path


@pytest.mark.parametrize("args", [
    ["doctor"],
    ["capture", "-o", "res/env.json"],
    ["bench", "--tool", "go", "--run", f"{sys.executable} bench.py", "--output", "out.txt", "--base", "base", "--aa", "--runs", "6", "--out", "res"],
    ["check", "--cmd", f"{sys.executable} bench.py", "--base", "base", "--claim", "2x faster", "--runs", "6", "--warmup", "1"],
    ["claims", "bench.py"],
    ["kb", "list"],
])
def test_commands_run_with_the_network_disabled(repo, args):
    p = run_offline(args, repo)
    assert "tried to use the network" not in p.stderr + p.stdout, p.stderr
    assert p.returncode in (0, 1), p.stderr  # 1: "nothing found"/not ready, which is fine offline
