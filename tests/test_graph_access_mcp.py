# ruff: noqa: E501, SIM117 - long schema descriptions and literal fixtures read better unwrapped
"""MCP-level tests: tool contract, legacy compatibility and read-only enforcement."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from src.agent.mcp_graph_access import GRAPH_ACCESS_TOOL_NAMES, register_graph_access_tools
from src.agent.mcp_server import register_mcp_tools
from src.graph.access.index import reset_graph_indexes_for_tests

from tests.graph_access_support import (
    ID_DECISION,
    ID_RECORD,
    RECORD_TYPE,
    build_graph,
    revision,
    tree_digest,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
LEGACY_TOOLS = [
    "import_tana", "ingest_document", "mutate_graph", "read_graph_data",
    "refactor_blocks", "run_linter", "search_graph", "store_fact",
]  # fmt: skip
MUTATING = {"create_page", "append_blocks", "update_block", "move_block"}


@pytest.fixture(autouse=True)
def _fresh_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_graph_indexes_for_tests()
    monkeypatch.delenv("MATRYCA_READ_ONLY", raising=False)


@pytest.fixture
def graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = build_graph(tmp_path / "graph")
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(root))
    monkeypatch.setenv("MATRYCA_ALLOWED_GRAPH_ROOTS", str(tmp_path))
    return root


def make_app() -> FastMCP:
    app = FastMCP("matryca-test")
    register_mcp_tools(app)
    register_graph_access_tools(app)
    return app


def payload(result: Any) -> Any:
    """Normalise FastMCP ``call_tool`` output to the tool's own return value."""
    if isinstance(result, tuple):
        structured = result[1]
        if isinstance(structured, dict) and set(structured) == {"result"}:
            return structured["result"]
        return structured
    if isinstance(result, dict):
        return result
    text = "\n".join(getattr(block, "text", "") for block in result)
    try:
        return json.loads(text)
    except ValueError:
        return text


async def call(app: FastMCP, name: str, **arguments: Any) -> Any:
    return payload(await app.call_tool(name, arguments))


async def test_tool_contract_is_explicit_and_legacy_tools_are_unchanged() -> None:
    legacy_only = FastMCP("legacy")
    register_mcp_tools(legacy_only)
    legacy_schemas = {
        t.name: (t.description, t.inputSchema) for t in await legacy_only.list_tools()
    }
    assert sorted(legacy_schemas) == LEGACY_TOOLS

    tools = {t.name: t for t in await make_app().list_tools()}
    assert sorted(tools) == sorted([*LEGACY_TOOLS, *GRAPH_ACCESS_TOOL_NAMES])
    for name, (description, schema) in legacy_schemas.items():
        assert (tools[name].description, tools[name].inputSchema) == (description, schema)
    for name in GRAPH_ACCESS_TOOL_NAMES:
        tool = tools[name]
        assert tool.description and len(tool.description) > 60, name
        for param, spec in tool.inputSchema.get("properties", {}).items():
            assert spec.get("description"), f"{name}.{param} lacks a description"
        if name in MUTATING:
            assert "MUTATION" in tool.description
            assert tool.inputSchema["properties"]["dry_run"]["default"] is True


async def test_new_tools_return_structured_results_over_mcp(graph: Path) -> None:
    app = make_app()
    overview = await call(app, "graph_overview")
    assert overview["ok"] and overview["contract"] == "matryca.graph.access/v1"
    assert overview["counts"] == {
        "pages": 2, "journals": 4, "journals_without_date": 0, "blocks": 23, "blocks_with_persisted_id": 3,
    }  # fmt: skip
    assert (
        overview["layout"]["journal_title_format"] == "yyyy/MM/dd"
        and overview["read_only"] is False
    )
    found = await call(
        app,
        "query_blocks",
        filter={"property": {"name": "type", "op": "references", "value": RECORD_TYPE}},
        detail="locator",
    )
    assert found["total"] == 3
    block = await call(app, "get_block", ref=ID_RECORD, include=["children"])
    assert [c["heading"] for c in block["block"]["children"]] == [
        "### Σχόλια",
        "Συνέχεια",
        "Συνέχεια",
    ]
    missing = await call(app, "read_pages", refs=["2031-01-11"])
    assert missing["items"][0]["status"] == "missing"
    bad = await call(app, "query_blocks", filter={"unknown": 1})
    assert bad == {**bad, "ok": False} and bad["error"]["code"] == "unknown_filter"
    assert (await call(app, "resolve_reference", reference="99/2031"))["matches"][0][
        "matched_via"
    ] == "alias"
    links = await call(app, "get_references", ref="99/2031", direction="incoming")
    assert links["incoming"][0]["document"]["kind"] == "journal"


def _stdio_params(graph: Path, tmp_path: Path) -> StdioServerParameters:
    env = {
        **os.environ,
        "MATRYCA_MCP_ENABLED": "true",
        "MATRYCA_READ_ONLY": "true",
        "MATRYCA_SHADOW_DB_ENABLED": "false",
        "MATRYCA_ALLOWED_GRAPH_ROOTS": str(tmp_path),
        "LOGSEQ_GRAPH_PATH": str(graph),
        "PYTHONPATH": str(_REPO_ROOT),
    }
    env.pop("MATRYCA_L1_PATH", None)
    env.pop("MATRYCA_WIKI_CONFIG", None)
    return StdioServerParameters(
        command=sys.executable, args=["-m", "src.main"], env=env, cwd=str(_REPO_ROOT)
    )


async def _text(session: ClientSession, name: str, arguments: dict[str, Any]) -> str:
    result = await session.call_tool(name, arguments)
    return "\n".join(getattr(block, "text", "") for block in result.content)


@pytest.mark.integration
async def test_scenario_h_legacy_tools_behave_as_before(tmp_path: Path) -> None:
    graph = build_graph(tmp_path / "graph")
    before = tree_digest(graph)
    async with (
        asyncio.timeout(90),
        stdio_client(_stdio_params(graph, tmp_path)) as (reader, writer),
    ):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            page = await _text(
                session, "read_graph_data", {"target_type": "page", "query": "99/2031"}
            )
            assert "# Spatial view: [[Δοκιμαστική Απόφαση]]" in page and ID_DECISION in page
            day = await _text(
                session, "read_graph_data", {"target_type": "journal_day", "query": "2031-01-10"}
            )
            assert '"status":"ok"' in day and "## 🚫 Πρώτο συμβάν με μήνυμα" in day
            block = await _text(
                session,
                "read_graph_data",
                {"target_type": "block_ast", "query": f"Δοκιμαστική Απόφαση|{ID_DECISION}"},
            )
            assert "- # Απόφαση 99/2031" in block
            journal_as_page = await _text(
                session, "read_graph_data", {"target_type": "page", "query": "2031_01_10"}
            )
            assert "Page not found" in journal_as_page, "legacy page read is unchanged (pages only)"
            regex = await _text(
                session, "search_graph", {"method": "regex", "query": "hl-color:: red"}
            )
            assert "pages/hls__decision_1.md" in regex
            resolved = await _text(
                session, "search_graph", {"method": "resolve_entity", "query": "99/2031"}
            )
            assert "Δοκιμαστική Απόφαση" in resolved and '"matched_via"' in resolved
            lint = await _text(session, "run_linter", {"linter_name": "block_refs"})
            assert "Issues:** 0" in lint
            dry = await _text(
                session,
                "mutate_graph",
                {
                    "action": "append_journal",
                    "target": "",
                    "payload": json.dumps({"markdown_body": "- δοκιμή", "dry_run": True}),
                },
            )
            # Upstream refuses even the preview under read-only (it takes the page lock first).
            assert '"graph_read_only"' in dry or '"dry_run_ok"' in dry
    assert tree_digest(graph) == before


async def test_scenario_f_every_mcp_mutation_is_rejected_when_read_only(
    graph: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MATRYCA_READ_ONLY", "true")
    monkeypatch.setenv("MATRYCA_CACHE_PATH", str(tmp_path / "cache"))
    app = make_app()
    before = tree_digest(graph)
    outline = [{"text": "Απαγορευμένη εγγραφή"}]
    sha = revision(graph, "journals/2031_01_12.md")
    new_tool_attempts: list[tuple[str, dict[str, Any]]] = [
        ("create_page", {"title": "Νέα σελίδα", "dry_run": False}),
        ("create_page", {"journal_date": "2031-09-09", "dry_run": False}),
        ("append_blocks", {"target": ID_RECORD, "blocks": outline, "dry_run": False}),
        ("append_blocks", {"target": "2031-01-10", "blocks": outline, "dry_run": False}),
        ("update_block", {"ref": ID_RECORD, "text": "αλλαγή", "dry_run": False}),
        (
            "update_block",
            {
                "ref": "journals/2031_01_12.md#L11",
                "persist_id": True,
                "expected_sha256": sha,
                "dry_run": False,
            },
        ),
        (
            "move_block",
            {"ref": "journals/2031_01_12.md#L14", "expected_sha256": sha, "dry_run": False},
        ),
    ]
    for name, arguments in new_tool_attempts:
        result = await call(app, name, **arguments)
        assert result["ok"] is False and result["error"]["code"] == "graph_read_only", (
            name,
            result,
        )

    legacy_attempts: list[tuple[str, dict[str, Any]]] = [
        (
            "mutate_graph",
            {"action": "write_outline", "target": ID_RECORD, "payload": json.dumps({"text": "x"})},
        ),
        (
            "mutate_graph",
            {
                "action": "append_journal",
                "target": "",
                "payload": json.dumps({"markdown_body": "- x", "dry_run": False}),
            },
        ),
        ("mutate_graph", {"action": "append_journal", "target": "", "payload": "- raw markdown"}),
        (
            "mutate_graph",
            {
                "action": "edit_property",
                "target": f"Δοκιμαστική Απόφαση|{ID_DECISION}",
                "payload": json.dumps(
                    {"search": "date:: [[2031/01/05]]", "replacement": "date:: x", "dry_run": False}
                ),
            },
        ),
        (
            "mutate_graph",
            {
                "action": "inject_query",
                "target": ID_DECISION,
                "payload": json.dumps({"query_preset": "open_markers", "dry_run": False}),
            },
        ),
        (
            "mutate_graph",
            {
                "action": "generate_moc",
                "target": "Δοκιμαστική",
                "payload": json.dumps({"dry_run": False}),
            },
        ),
        (
            "refactor_blocks",
            {
                "action": "split_large",
                "target_uuid": "Δοκιμαστική Απόφαση",
                "payload": json.dumps({"dry_run": False}),
            },
        ),
        ("store_fact", {"fact": "δεν πρέπει να γραφτεί"}),
        ("ingest_document", {"source_name": "x", "raw_text": "- y"}),
        ("import_tana", {"export_path": str(tmp_path / "none.json"), "dry_run": False}),
    ]
    for name, arguments in legacy_attempts:
        result = await call(app, name, **arguments)
        text = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result
        assert "read-only" in text or "read_only" in text, (name, text[:200])
    assert tree_digest(graph) == before, (
        "read-only mode must leave the graph byte-for-byte unchanged"
    )


@pytest.mark.integration
async def test_stdio_server_exposes_both_tool_sets_and_serves_a_query(tmp_path: Path) -> None:
    graph = build_graph(tmp_path / "graph")
    before = tree_digest(graph)
    env = {
        **os.environ,
        "MATRYCA_MCP_ENABLED": "true",
        "MATRYCA_READ_ONLY": "true",
        "MATRYCA_SHADOW_DB_ENABLED": "false",
        "MATRYCA_ALLOWED_GRAPH_ROOTS": str(tmp_path),
        "LOGSEQ_GRAPH_PATH": str(graph),
        "PYTHONPATH": str(_REPO_ROOT),
    }
    env.pop("MATRYCA_L1_PATH", None)
    env.pop("MATRYCA_WIKI_CONFIG", None)
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "src.main"], env=env, cwd=str(_REPO_ROOT)
    )
    async with asyncio.timeout(60), stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            assert names == {*LEGACY_TOOLS, *GRAPH_ACCESS_TOOL_NAMES}
            result = await session.call_tool("list_pages", {"kind": "journal"})
            listing = json.loads(result.content[0].text)  # type: ignore[union-attr]
            assert [i["journal_date"] for i in listing["items"]][:2] == ["2031-01-10", "2031-01-12"]
            refused = await session.call_tool(
                "append_blocks", {"target": ID_RECORD, "blocks": [{"text": "x"}], "dry_run": False}
            )
            assert json.loads(refused.content[0].text)["error"]["code"] == "graph_read_only"  # type: ignore[union-attr]
    assert tree_digest(graph) == before, "start-up, reads and shutdown must not change the graph"
