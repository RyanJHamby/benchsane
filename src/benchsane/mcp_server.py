# SPDX-License-Identifier: Apache-2.0
"""Thin, read-only MCP server over stdio. It can't run commands or change the system."""
from __future__ import annotations

import functools
import json
import os
import sys

from . import capture as capture_mod
from . import compare as compare_mod
from . import doctor as doctor_mod
from . import evidence as evidence_mod
from . import kb as kb_mod


def _allowed_roots() -> list[str]:
    roots = [os.path.realpath(os.getcwd())]
    roots += [os.path.realpath(d) for d in os.environ.get("BENCHSANE_ALLOWED_DIRS", "").split(os.pathsep) if d]
    return roots


def _check_in_scope(path: str, roots: list[str]) -> None:
    real = os.path.realpath(path)
    for root in roots:
        try:
            if os.path.commonpath([real, root]) == root:
                return
        except ValueError:  # different drives
            continue
    raise ValueError(f"{path!r} is outside the allowed directories")


def build():
    from mcp.types import ToolAnnotations

    from . import __version__
    try:  # SDK 2.x
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        server = MCPServer("benchsane", version=__version__)
    except ImportError:  # SDK 1.x
        from mcp.server.fastmcp import FastMCP
        from mcp.server.fastmcp.exceptions import ToolError  # type: ignore[no-redef]
        server = FastMCP("benchsane")
        server._mcp_server.version = __version__  # FastMCP 1.x has no version argument; serverInfo reads this

    # Every tool only reads: clients may run them without asking. Nothing reaches the network.
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    tool = functools.partial(server.tool, annotations=read_only)

    def refuse(e: Exception) -> ToolError:
        # SDK 2.x replaces any other exception with a bare "Error executing tool X"; ToolError keeps the reason.
        return ToolError(str(e))

    @tool()
    def kb_search(query: str = "", tags: list[str] | None = None, limit: int = 10) -> list[dict]:
        """Search benchmarking guidance. Filter with tags such as linux, rust, gpu, latency, cloud. Returns id, title, status and a snippet."""
        return [{"id": c.id, "title": c.title, "tags": c.tags, "status": c.status, "snippet": c.body[:200]}
                for c in kb_mod.search(query, tags, limit=limit)]

    @tool()
    def kb_get(card_id: str) -> dict:
        """Get one knowledge card by id. 'status: unverified' means it has no fetched source yet; check before relying on it."""
        card = kb_mod.load_all().get(card_id)
        if card is None:
            raise ToolError(f"unknown card {card_id!r}; use kb_search")
        return card.to_dict()

    @tool()
    def doctor() -> dict:
        """Read-only preflight of the machine this server runs on: grade plus findings linked to cards. Changes nothing."""
        checks = doctor_mod.run_checks()
        return doctor_mod.report(checks)

    @tool()
    def capture_env() -> dict:
        """Environment manifest for this machine. Omits hostname, username, git remotes and non-allowlisted environment values."""
        return capture_mod.capture()

    @tool()
    def compare(baseline_path: str, candidate_path: str, select_baseline: str | None = None,
                select_candidate: str | None = None, min_effect: float = 0.01) -> dict:
        """Compare two result files (hyperfine, Google Benchmark, pyperf, benchsane or plain numbers). Lower is assumed better.
        Only files inside the server's working directory or a directory listed in BENCHSANE_ALLOWED_DIRS
        (os.pathsep-separated) are read; other paths are refused.
        An env.json next to an input must also be inside the allowed directories."""
        roots = _allowed_roots()
        try:
            _check_in_scope(baseline_path, roots)
            _check_in_scope(candidate_path, roots)
            for path in (baseline_path, candidate_path):
                sibling = os.path.join(os.path.dirname(os.path.abspath(path)), "env.json")
                if os.path.lexists(sibling):
                    _check_in_scope(sibling, roots)
            return compare_mod.compare(baseline_path, candidate_path, select_baseline, select_candidate, min_effect)
        except (OSError, ValueError, KeyError) as e:
            raise refuse(e) from None

    @tool()
    def verify_evidence(text: str, samples_path: str | None = None) -> list[dict]:
        """Check benchsane-evidence blocks found in text (a PR body, comment or file contents you pass in).
        Without samples_path: structure and internal consistency. With samples_path (a samples.json inside the
        allowed directories, as for compare): also checks the sample hash and recomputes the numbers.
        Returns one report per block with ok, problems, warnings and the block's claim. Runs nothing."""
        result = None
        try:
            if samples_path:
                _check_in_scope(samples_path, _allowed_roots())
                with open(samples_path, encoding="utf-8") as f:
                    result = json.load(f)
        except (OSError, ValueError) as e:
            raise refuse(e) from None
        blocks = evidence_mod.find(text)
        if not blocks:
            raise ToolError(f"no {evidence_mod.FENCE} block found in the text")
        return [dict(evidence_mod.verify(b, result), claim=b.get("claim")) for b in blocks]

    @tool()
    def ci_recipe(project_dir: str = ".", ecosystem: str | None = None, tool_name: str | None = None,
                  ci: str = "github") -> dict:
        """CI job that checks every PR for benchmark regressions: the PR and its base run alternating on one runner,
        with a calibrated verdict per benchmark. Detects the harness from project_dir's manifests (Cargo.toml, go.mod,
        pytest-benchmark, benchmark.js, Google Benchmark, JMH, BenchmarkDotNet), or takes ecosystem / tool_name.
        ci is github (a workflow for .github/workflows/benchsane.yml) or gitlab (a CI/CD component include).
        Returns the file text, the detected ecosystem, why, field-test evidence, and any TODO lines to fill in.
        Reads only manifest files inside the allowed directories and writes nothing: save `file` yourself."""
        from . import cisetup

        if ci not in ("github", "gitlab"):
            raise ToolError("ci must be github or gitlab")
        try:
            _check_in_scope(project_dir, _allowed_roots())
            r = cisetup.recipe(project_dir, tool=tool_name, ecosystem=ecosystem)
        except (LookupError, ValueError) as e:
            raise refuse(e) from None
        text = cisetup.github(r) if ci == "github" else cisetup.gitlab(r)
        return dict(r.to_dict(), ci=ci, file=text,
                    path=".github/workflows/benchsane.yml" if ci == "github" else ".gitlab-ci.yml (append)")

    return server


def main():
    try:
        server = build()
    except ImportError:
        print("benchsane-mcp needs the 'mcp' extra (Python 3.10+): pip install 'benchsane[mcp]'", file=sys.stderr)
        return 1
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
