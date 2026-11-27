"""MCP server: exposes exactly the agent's five read-only tools, with the same required inputs, and returns the same
results as the agent's own tool calls."""

import asyncio
import json

import pytest

pytest.importorskip("mcp.server.mcpserver")

from supplier_graph.agent import tools as T  # noqa: E402
from supplier_graph.mcp_server import build  # noqa: E402


@pytest.fixture(scope="module")
def server():
    return build()


def test_same_tools_same_inputs_all_read_only(server):
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    agent = {t["name"]: t for t in T.TOOL_SCHEMAS}
    assert set(tools) == set(agent)
    for name, t in tools.items():
        assert sorted(t.input_schema.get("required", [])) == sorted(agent[name]["input_schema"]["required"]), name
        assert t.annotations.read_only_hint and not t.annotations.destructive_hint, name
        assert t.description == agent[name]["description"]
    assert tools["run_query"].input_schema["properties"]["query_name"]["enum"] == T.RUN_QUERY_NAMES


CALLS = [
    ("resolve_supplier", {"name": "Sikorsky Aircraft"}, {"name": "Sikorsky Aircraft", "limit": 5}),
    ("run_query", {"query_name": "blast_radius", "params": {"supplier_id": "UTJWTSLMFNG4"}},
     {"query_name": "blast_radius", "params": {"supplier_id": "UTJWTSLMFNG4"}}),
    ("what_if_remove", {"supplier_ids": ["UTJWTSLMFNG4", "NJVNVWQJMPA4"]},
     {"supplier_ids": ["UTJWTSLMFNG4", "NJVNVWQJMPA4"], "limit": 25}),
    ("country_risk", {"country_iso3": "SAU"}, {"country_iso3": "SAU"}),
    ("country_risk", {"country_iso3": "JPN"}, {"country_iso3": "JPN"}),
    ("what_if_remove", {"supplier_ids": ["NOTAREALUEI1"]}, {"supplier_ids": ["NOTAREALUEI1"], "limit": 25}),
]


@pytest.mark.data
@pytest.mark.parametrize(("name", "args", "direct_args"), CALLS, ids=[f"{c[0]}-{i}" for i, c in enumerate(CALLS)])
def test_results_match_the_agents_tools(server, name, args, direct_args):
    r = asyncio.run(server.call_tool(name, args))
    assert not r.is_error
    assert r.structured_content == json.loads(json.dumps(T.TOOL_FUNCS[name](direct_args), default=str))


@pytest.mark.data
def test_award_details_matches(server):
    aid = T.TOOL_FUNCS["run_query"]({"query_name": "supplier_profile",
                                     "params": {"supplier_id": "UTJWTSLMFNG4"}})["rows"][0]["award_id"]
    r = asyncio.run(server.call_tool("award_details", {"award_id": aid}))
    assert r.structured_content == json.loads(json.dumps(T.TOOL_FUNCS["award_details"]({"award_id": aid}),
                                                         default=str))
