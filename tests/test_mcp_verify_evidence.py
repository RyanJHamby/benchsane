import asyncio
import json
import os
import sys

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from benchsane import evidence  # noqa: E402
from benchsane.ab import run_ab  # noqa: E402

FAST = f"{sys.executable} -c 'pass'"


def call(cwd, args):
    """Run the real stdio server in cwd; returns (is_error, text)."""
    env = {k: v for k, v in os.environ.items() if k != "BENCHSANE_ALLOWED_DIRS"}

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "benchsane.mcp_server"], cwd=str(cwd), env=env)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                res = await s.call_tool("verify_evidence", args)
                err = getattr(res, "is_error", None)
                err = getattr(res, "isError", False) if err is None else err
                return err, "".join(c.text for c in res.content)

    return asyncio.run(go())


@pytest.fixture
def run_dir(tmp_path):
    work = tmp_path / "work"
    out = work / "r"
    run_ab(FAST, FAST, runs=3, warmup=0, seed=2, out=str(out))
    result = json.loads((out / "samples.json").read_text())
    env = json.loads((out / "env.json").read_text())
    return work, out, evidence.render(evidence.from_result(result, env))


def test_verifies_block_and_recomputes_from_samples_in_scope(run_dir):
    work, out, body = run_dir
    err, text = call(work, {"text": "PR body\n\n" + body, "samples_path": str(out / "samples.json")})
    assert not err
    report = json.loads(text)
    report = report[0] if isinstance(report, list) else report
    assert report["ok"] is True and report["problems"] == []


def test_refuses_samples_outside_allowed_dirs(run_dir, tmp_path):
    work, out, body = run_dir
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    err, _ = call(elsewhere, {"text": body, "samples_path": str(out / "samples.json")})
    assert err


def test_text_without_block_is_an_error(run_dir):
    work, _, _ = run_dir
    err, _ = call(work, {"text": "2x faster, trust me"})
    assert err
