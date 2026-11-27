"""MCP server exposing the agent's five read-only tools, so any MCP client (Claude Desktop, Claude Code, an
orchestrator) can use the supplier graph. Same functions, same descriptions, same results as the agent's own tool loop;
tests/test_mcp_server.py checks parity. Nothing here writes or calls a model.

  python -m supplier_graph.mcp_server     (make mcp; stdio transport)

Optional dependency: `pip install -e ".[mcp]"` (the official `mcp` Python SDK, v2).
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from supplier_graph.agent import tools as T

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
DESCRIPTIONS = {t["name"]: t["description"] for t in T.TOOL_SCHEMAS}
QueryName = Literal[tuple(T.RUN_QUERY_NAMES)]  # the named queries only: no free-form query generation

INSTRUCTIONS = ("Read-only tools over a knowledge graph of public DoD maintenance contracts (USAspending, PSC J, "
                "FY2023-FY2025). Resolve supplier names to UEIs first. Cite the record IDs tools return. Portfolio "
                "project; fictional customer; not used by, endorsed by, or built for the DoD or any company.")


def resolve_supplier(name: str, limit: int = 5) -> dict[str, Any]:
    return T.TOOL_FUNCS["resolve_supplier"]({"name": name, "limit": limit})


def run_query(query_name: QueryName, params: dict[str, Any]) -> dict[str, Any]:  # type: ignore[valid-type]
    return T.TOOL_FUNCS["run_query"]({"query_name": query_name, "params": params})


def what_if_remove(supplier_ids: list[str], limit: int = 25) -> dict[str, Any]:
    return T.TOOL_FUNCS["what_if_remove"]({"supplier_ids": supplier_ids, "limit": limit})


def country_risk(country_iso3: str) -> dict[str, Any]:
    return T.TOOL_FUNCS["country_risk"]({"country_iso3": country_iso3})


def award_details(award_id: str) -> dict[str, Any]:
    return T.TOOL_FUNCS["award_details"]({"award_id": award_id})


FUNCTIONS = (resolve_supplier, run_query, what_if_remove, country_risk, award_details)


def build() -> MCPServer:
    server = MCPServer("supplier-graph", instructions=INSTRUCTIONS)
    for fn in FUNCTIONS:
        server.add_tool(fn, name=fn.__name__, description=DESCRIPTIONS[fn.__name__], annotations=READ_ONLY)
    return server


def main() -> None:
    build().run("stdio")


if __name__ == "__main__":
    main()
