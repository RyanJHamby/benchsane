"""Every place that pins the released version must match the package version, so a release bump
can't leave the MCP Registry entry, the Claude Code plugin, the GitLab component or the docs behind."""

import json
import re
from pathlib import Path

import benchsane

ROOT = Path(__file__).resolve().parent.parent
V = benchsane.__version__


def test_server_json_version() -> None:
    s = json.loads((ROOT / "server.json").read_text())
    assert s["version"] == V
    assert all(p["version"] == V for p in s["packages"])


def test_server_json_starts_the_mcp_server() -> None:
    # Clients run `uvx <runtimeArguments> <identifier>@<version>`. With no runtimeArguments that is the CLI, not the server.
    [p] = json.loads((ROOT / "server.json").read_text())["packages"]
    args = [x for a in p["runtimeArguments"] for x in (a.get("name"), a["value"]) if x]
    assert p["runtimeHint"] == "uvx"
    assert args == ["--from", f"benchsane[mcp]=={V}", "benchsane-mcp"]


def test_readme_names_the_registry_entry() -> None:
    s = json.loads((ROOT / "server.json").read_text())
    assert f"<!-- mcp-name: {s['name']} -->" in (ROOT / "README.md").read_text()


def test_claude_plugin() -> None:
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert plugin["version"] == V
    assert plugin["mcpServers"]["benchsane"]["args"][3] == f"benchsane[mcp]=={V}"
    assert [p["name"] for p in market["plugins"]] == [plugin["name"]]
    for skill_dir in plugin["skills"]:
        assert (ROOT / skill_dir / "SKILL.md").is_file()
    assert (ROOT / plugin["icon"]).is_file()


def test_pinned_versions_in_docs_and_ci_templates() -> None:
    files = ["README.md", "docs/CI.md", "ci/gitlab/README.md", "ci/gitlab/templates/benchsane.yml",
             "ci/jenkins/Jenkinsfile", "ci/forgejo/benchsane.yml"]
    pin = re.compile(r"benchsane(?:\[mcp\])?(?:==|@)(\d+\.\d+\.\d+)|benchsane/benchsane@(\d+\.\d+\.\d+)|--branch v(\d+\.\d+\.\d+)")
    for f in files:
        found = {a or b or c for a, b, c in pin.findall((ROOT / f).read_text())}
        assert found, f"{f} pins no version"
        assert found == {V}, f"{f} pins {found}, package is {V}"


def test_citation_version() -> None:
    cff = (ROOT / "CITATION.cff").read_text()
    assert re.search(r"^version: (\S+)$", cff, re.M).group(1) == V  # type: ignore[union-attr]


def test_readme_links_work_on_pypi() -> None:
    # PyPI renders README.md without the repository, so relative links there are dead.
    text = (ROOT / "README.md").read_text()
    relative = [u for u in re.findall(r"\]\(([^)\s]+)\)", text) if not re.match(r"(https?:|mailto:|#)", u)]
    assert not relative, relative
    for path in re.findall(r"\]\(https://github\.com/RyanJHamby/benchsane/(?:blob|tree)/main/([^)#\s]+)", text):
        assert (ROOT / path).exists(), path


def test_source_files_carry_spdx_headers() -> None:
    header = "# SPDX-License-Identifier: Apache-2.0"
    missing = [p.name for p in (ROOT / "src" / "benchsane").glob("*.py") if header not in p.read_text().splitlines()[:2]]
    assert not missing, missing


def test_release_workflow_is_gated_on_readiness() -> None:
    wf = (ROOT / "docs" / "maintainers" / "release.workflow.yml").read_text()
    build = wf[wf.index("  build:"): wf.index("  attest:")]
    assert "bash scripts/readiness.sh dist/*.whl" in build  # before upload, in the job every publish step needs
    assert 'bash scripts/readiness.sh --published "${GITHUB_REF_NAME#v}"' in wf
    assert (ROOT / "scripts" / "readiness.sh").stat().st_mode & 0o111
