import asyncio
import json
import sys

import pytest

pytest.importorskip("mcp")


def test_stdio_roundtrip():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "benchsane.mcp_server"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert names == {"kb_search", "kb_get", "doctor", "capture_env", "compare", "verify_evidence", "ci_recipe"}
                found = await s.call_tool("kb_search", {"query": "coordinated omission"})
                assert "latency.coordinated-omission" in found.content[0].text
                doc = await s.call_tool("doctor", {})
                assert "grade" in doc.content[0].text

    asyncio.run(go())


def test_errors_annotations_and_version_reach_the_client(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    import benchsane

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "benchsane.mcp_server"], cwd=str(tmp_path))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                init = await s.initialize()
                info = getattr(init, "server_info", None) or init.serverInfo  # SDK 2.x renamed fields to snake_case
                assert info.version == benchsane.__version__
                for t in (await s.list_tools()).tools:
                    a = t.annotations
                    assert a is not None, t.name
                    hint = lambda snake, camel: getattr(a, snake, None) if hasattr(a, snake) else getattr(a, camel)  # noqa: E731
                    assert hint("read_only_hint", "readOnlyHint") is True, t.name
                    assert hint("destructive_hint", "destructiveHint") is False, t.name
                    assert hint("open_world_hint", "openWorldHint") is False, t.name
                # Each refusal must carry its reason, not a bare "Error executing tool X".
                for name, args, reason in [
                    ("kb_get", {"card_id": "no.such.card"}, "unknown card"),
                    ("verify_evidence", {"text": "nothing here"}, "block found"),
                    ("compare", {"baseline_path": "/etc/passwd", "candidate_path": "/etc/passwd"}, "outside the allowed"),
                    ("compare", {"baseline_path": "missing.json", "candidate_path": "missing.json"}, "missing.json"),
                ]:
                    res = await s.call_tool(name, args)
                    assert getattr(res, "is_error", None) or getattr(res, "isError", False), name
                    assert reason in res.content[0].text, (name, res.content[0].text)

    asyncio.run(go())
