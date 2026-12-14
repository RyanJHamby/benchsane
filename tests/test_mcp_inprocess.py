"""The MCP tools called in-process, on whichever SDK is installed (the stdio tests cover the wire protocol)."""
import asyncio
import json
import runpy
import sys

import pytest

pytest.importorskip("mcp")

from benchsane import __version__, mcp_server  # noqa: E402


def _text(result):
    """Flatten an SDK 1.x or 2.x call_tool result to text."""
    content = getattr(result, "content", result)
    if isinstance(content, tuple):
        content = content[0]
    if isinstance(content, dict):
        return json.dumps(content)
    return " ".join(getattr(c, "text", str(c)) for c in content)


def _call(server, name, args):
    try:
        res = asyncio.run(server.call_tool(name, args))
    except Exception as e:  # SDK 1.x raises ToolError from call_tool
        return True, str(e)
    return bool(getattr(res, "is_error", False) or getattr(res, "isError", False)), _text(res)


def test_tools_in_process(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("10\n11\n10\n12\n11\n")
    (tmp_path / "b.txt").write_text("20\n21\n20\n22\n21\n")
    server = mcp_server.build()
    assert getattr(server, "version", None) in (None, __version__)
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {"kb_search", "kb_get", "doctor", "capture_env", "compare", "verify_evidence", "ci_recipe"}

    err, text = _call(server, "kb_search", {"query": "coordinated omission"})
    assert not err and "latency.coordinated-omission" in text
    err, text = _call(server, "kb_get", {"card_id": "latency.coordinated-omission"})
    assert not err and "coordinated" in text.lower()
    err, text = _call(server, "capture_env", {})
    assert not err
    err, text = _call(server, "compare", {"baseline_path": "a.txt", "candidate_path": "b.txt"})
    assert not err and "ratio" in text
    (tmp_path / "go.mod").write_text("module example\n")
    err, text = _call(server, "ci_recipe", {})
    assert not err and "RyanJHamby/benchsane@v0" in text and "tool: go" in text

    for name, args, reason in [
        ("kb_get", {"card_id": "no.such.card"}, "unknown card"),
        ("verify_evidence", {"text": "nothing here"}, "block found"),
        ("verify_evidence", {"text": "x", "samples_path": "/etc/hostname"}, "outside the allowed"),
        ("compare", {"baseline_path": "/etc/passwd", "candidate_path": "/etc/passwd"}, "outside the allowed"),
        ("ci_recipe", {"project_dir": "/etc"}, "outside the allowed"),
        ("ci_recipe", {"ecosystem": "cobol"}, "unknown ecosystem"),
        ("compare", {"baseline_path": "missing.txt", "candidate_path": "missing.txt"}, "missing.txt"),
    ]:
        err, text = _call(server, name, args)
        assert err and reason in text, (name, text)


def test_python_m_benchsane(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["benchsane", "--version"])
    with pytest.raises(SystemExit) as e:
        runpy.run_module("benchsane", run_name="__main__")
    assert e.value.code in (0, None) and __version__ in capsys.readouterr().out
