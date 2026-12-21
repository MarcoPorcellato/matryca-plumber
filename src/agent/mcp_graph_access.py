# ruff: noqa: E501 - long schema descriptions and literal fixtures read better unwrapped
"""Typed MCP tools for unified page-and-journal access (``matryca.graph.access/v1``).

These tools sit beside the original Matryca tools and leave them unchanged.
Each has an explicit parameter schema and returns a JSON object:
``{"ok": true, ...}`` or ``{"ok": false, "error": {"code", "message"}}``.

Read tools never write to the graph. Mutation tools preview by default
(``dry_run=true``) and honour ``MATRYCA_READ_ONLY`` on every write path.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..graph.access import mutations, service
from ..graph.access.index import GraphIndex, get_graph_index
from ..graph.graph_path_validate import validate_logseq_graph_path
from .graph_tool_helpers import graph_path_from_env

GRAPH_ACCESS_TOOL_NAMES: tuple[str, ...] = (
    "graph_overview",
    "list_pages",
    "read_pages",
    "get_block",
    "query_blocks",
    "get_references",
    "resolve_reference",
    "create_page",
    "append_blocks",
    "update_block",
    "move_block",
)

_PAGE_REF = (
    "A page title, alias, journal date (ISO YYYY-MM-DD, the graph's journal title such as "
    "2026/12/04, or the file stem), or a graph-relative path like journals/2026_12_04.md."
)
_BLOCK_REF = (
    "A persisted block UUID (the block's id:: value), or a locator 'path#Lline' as returned in "
    "'ref' / 'id.locator' by the read tools. A locator has no version and shifts when the file "
    "is edited, so a mutation that uses one must also pass the revision it was read at."
)
_OUTLINE = (
    'List of blocks to write. Each is {"text": str, "properties": {name: value}, '
    '"children": [...], "persist_id": bool}. Only \'text\' is required. Multi-line text becomes '
    "one block; use 'children' for nesting."
)
_DRY_RUN = "true (default) returns the exact diff without writing; false applies it."
_EXPECTED_BLOCK = (
    "sha256 of the target block as you last read it (the block's own 'sha256' field); a mismatch "
    "is reported as conflict_modified. An extra precondition only: it never replaces "
    "expected_sha256 for a locator, because blocks with the same text share this hash."
)
_EXPECTED = (
    "document.sha256 of the file as you last read it. Required when a block is addressed by a "
    "locator, in any written form. If the file has changed since, nothing is written "
    "and the error code is conflict_modified."
)


async def _call(fn: Callable[[GraphIndex], dict[str, Any]]) -> dict[str, Any]:
    raw = graph_path_from_env()
    if not raw:
        return service.error("graph_not_configured", "LOGSEQ_GRAPH_PATH is not set")

    def run() -> dict[str, Any]:
        root = validate_logseq_graph_path(raw)
        index = get_graph_index(root, refresh=False)
        with index.exclusive():
            return fn(index)

    return await asyncio.to_thread(run)


def register_graph_access_tools(mcp: FastMCP) -> None:
    """Register the ``matryca.graph.access/v1`` tools on ``mcp``."""
    from .mcp_tool_guard import guard_mcp_tool

    def tool(fn: Any) -> Any:
        return mcp.tool()(guard_mcp_tool(fn))

    @tool
    async def graph_overview() -> dict[str, Any]:
        """Describe the graph: directories, journal date formats, counts, health, limits.

        Call this first. It reports the configured pages and journals directories, how
        journal dates map to titles and file names, how many pages, journals and blocks
        exist, which property names are in use, files that could not be parsed, duplicate
        id:: values, whether the server is read-only, and every filter query_blocks accepts.
        It returns no note content.
        """
        return await _call(service.graph_overview)

    @tool
    async def list_pages(
        kind: Annotated[str, Field(description="'all', 'page' or 'journal'.")] = "all",
        date_from: Annotated[
            str | None, Field(description="First journal date, ISO YYYY-MM-DD, inclusive.")
        ] = None,
        date_to: Annotated[
            str | None, Field(description="Last journal date, ISO YYYY-MM-DD, inclusive.")
        ] = None,
        name_contains: Annotated[
            str | None,
            Field(
                description="Keep entries whose title or alias contains this (accents and case ignored)."
            ),
        ] = None,
        include_missing_dates: Annotated[
            bool,
            Field(
                description="With both dates set, also list days that have no journal file (status 'missing')."
            ),
        ] = False,
        descending: Annotated[bool, Field(description="Newest journal first.")] = False,
        limit: Annotated[int, Field(description="Entries per call, 1-500.")] = 50,
        cursor: Annotated[
            str | None, Field(description="next_cursor from the previous call.")
        ] = None,
    ) -> dict[str, Any]:
        """List pages and journals with identity, status and size; no content.

        Pages sort by title; journals sort by journal date. A date range selects journals by
        the date in their file name (not by date:: properties; use query_blocks for those).
        Each entry has path, kind, title, journal_date, aliases, status ('ok', 'empty',
        'parse_error', or 'missing' when include_missing_dates is set), block_count, sha256
        and page_properties.
        """
        return await _call(
            lambda index: service.list_pages(
                index, kind, date_from, date_to, name_contains, include_missing_dates,
                descending, limit, cursor,
            )
        )  # fmt: skip

    @tool
    async def read_pages(
        refs: Annotated[
            list[str] | None,
            Field(description="Pages or journals to read. Each item: " + _PAGE_REF),
        ] = None,
        date_from: Annotated[
            str | None,
            Field(description="Read every journal from this ISO date (instead of refs)."),
        ] = None,
        date_to: Annotated[
            str | None, Field(description="Read every journal up to this ISO date, inclusive.")
        ] = None,
        content: Annotated[
            str,
            Field(
                description="'markdown' returns the file text verbatim; 'outline' returns the block "
                "tree with properties, dates and references; 'none' returns metadata only."
            ),
        ] = "markdown",
        max_depth: Annotated[
            int | None,
            Field(description="For 'outline': deepest nesting level to include (0 = top level)."),
        ] = None,
        max_chars: Annotated[
            int, Field(description="Budget of Markdown characters for this call (200-60000).")
        ] = 20000,
        cursor: Annotated[
            str | None, Field(description="next_cursor from the previous call.")
        ] = None,
    ) -> dict[str, Any]:
        """Read one or more pages or journals, or all journals in a date range.

        Give either refs or a date range. Journals come back in chronological order. A ref
        that names no file is returned with status 'missing' (a journal that does not exist),
        which is distinct from status 'empty' (the file exists but has no content). Markdown
        is verbatim with markdown_lines {start, end}; when the budget runs out the last item
        has truncated=true and next_cursor continues exactly where it stopped.
        """
        return await _call(
            lambda index: service.read_pages(
                index, refs, date_from, date_to, content, max_depth, max_chars, cursor
            )
        )

    @tool
    async def get_block(
        ref: Annotated[str, Field(description=_BLOCK_REF)],
        include: Annotated[
            list[str] | None,
            Field(
                description="Extra sections: 'ancestors' (root to parent), 'children' (direct "
                "children, summarised), 'subtree' (verbatim Markdown of the block and everything "
                "nested under it), 'following_siblings' (later blocks at the same level; for an "
                "unbulleted first block these are the page's other top-level blocks)."
            ),
        ] = None,
        max_chars: Annotated[
            int, Field(description="Budget for subtree Markdown (200-60000).")
        ] = 20000,
        date_property: Annotated[
            str, Field(description="Property read as the block's explicit date.")
        ] = "date",
    ) -> dict[str, Any]:
        """Return one block verbatim, with provenance and optional context.

        The block carries its file path, line range, properties with line numbers, persisted
        id (or null), references, a sha256 of its own text, and its dates: journal_date (file),
        block_date (own property) and effective_date with the source that supplied it.
        """
        return await _call(
            lambda index: service.get_block(index, ref, include, max_chars, date_property)
        )

    @tool
    async def query_blocks(
        filter: Annotated[  # noqa: A002 - contract parameter name
            dict[str, Any],
            Field(
                description='Filter object with exactly one key. Combine with {"all": [...]}, '
                '{"any": [...]}, {"not": f}, {"ancestor": f}, {"descendant": f}. Leaves: '
                '{"property": {"name", "op": exists|equals|contains|references|matches, "value"}}, '
                '{"page_property": {...}}, {"tag": name}, {"links_to": page}, {"text": str or '
                '{"value", "match": normalized|casefold|exact|regex, "in": any|content|properties}}, '
                '{"block_ref": uuid}, {"id": uuid}, {"has_id": bool}, {"attachment": true or '
                '{"path", "extension"}}, {"source": pages|journals}, {"page": ref}, '
                '{"journal_date": {"from", "to"}}, {"block_date": {"property", "from", "to"}}, '
                '{"effective_date": {...}}, {"depth": {"min", "max"}}, {"is_pre_block": bool}, '
                '{"has_children": bool}. graph_overview lists them under supported_filters.'
            ),
        ],
        sort: Annotated[
            str,
            Field(
                description="'source' (pages by title, then journals by date, then line) or 'effective_date'."
            ),
        ] = "source",
        descending: Annotated[bool, Field(description="Reverse the sort order.")] = False,
        detail: Annotated[
            str,
            Field(
                description="'locator' (ids and lines), 'summary' (plus heading, properties, dates, references) or 'full' (plus verbatim Markdown)."
            ),
        ] = "summary",
        include: Annotated[
            list[str] | None,
            Field(
                description="Per result: 'ancestors', 'children', 'subtree', 'following_siblings'."
            ),
        ] = None,
        date_property: Annotated[
            str, Field(description="Property read as a block's explicit date in results.")
        ] = "date",
        limit: Annotated[int, Field(description="Results per call, 1-500.")] = 50,
        cursor: Annotated[
            str | None, Field(description="next_cursor from the previous call.")
        ] = None,
        max_chars: Annotated[
            int,
            Field(description="Budget of verbatim Markdown characters for this call (200-60000)."),
        ] = 20000,
    ) -> dict[str, Any]:
        """Find blocks in pages and journals with structured filters.

        Property filters test parsed key:: value entries, not raw text. 'references' matches a
        page named in a property value through its title or any alias; 'equals' compares the
        whole value. Text matching defaults to 'normalized' (accents and case ignored, so
        Greek 'διατροφη' finds 'Διατροφή'). Dates are separate: journal_date is the file's
        day, block_date is a date in the block's own property, effective_date falls back from
        own property to ancestor to page property to journal date and reports which was used.
        To get later developments nested under an earlier entry, filter on block_date and add
        include=['ancestors'].
        """
        return await _call(
            lambda index: service.query_blocks(
                index,
                filter,
                sort,
                descending,
                detail,
                include,
                date_property,
                limit,
                cursor,
                max_chars,
            )
        )

    @tool
    async def get_references(
        ref: Annotated[
            str,
            Field(
                description="A page or journal (" + _PAGE_REF + ") or a block (" + _BLOCK_REF + ")"
            ),
        ],
        direction: Annotated[str, Field(description="'incoming', 'outgoing' or 'both'.")] = "both",
        scope: Annotated[
            str,
            Field(
                description="For a block target: 'block' (its own links) or 'subtree' (also its descendants')."
            ),
        ] = "block",
        limit: Annotated[int, Field(description="Incoming entries per call, 1-500.")] = 50,
        cursor: Annotated[
            str | None, Field(description="next_cursor from the previous call.")
        ] = None,
    ) -> dict[str, Any]:
        """Show what links to a page, journal or block, and what it links to.

        Incoming links come from both pages and journals and resolve through aliases and
        journal-date links such as [[2026/12/04]]. Outgoing results list linked pages
        (resolved or unresolved), referenced blocks with their text, and attachments under
        assets/ with whether each file exists.
        """
        return await _call(
            lambda index: service.get_references(index, ref, direction, scope, limit, cursor)
        )

    @tool
    async def resolve_reference(
        reference: Annotated[
            str,
            Field(
                description="A title, alias, journal date in any supported form, block UUID or locator."
            ),
        ],
    ) -> dict[str, Any]:
        """Say what a name, alias, date, UUID or locator refers to, without reading content.

        Returns every match (so ambiguity is visible), and for a date the journal's title,
        expected path and whether the file exists.
        """
        return await _call(lambda index: service.resolve_reference(index, reference))

    @tool
    async def create_page(
        title: Annotated[
            str | None, Field(description="Title of the ordinary page to create.")
        ] = None,
        journal_date: Annotated[
            str | None, Field(description="ISO date of the journal to create (instead of title).")
        ] = None,
        blocks: Annotated[list[dict[str, Any]] | None, Field(description=_OUTLINE)] = None,
        properties: Annotated[
            dict[str, Any] | None,
            Field(description="Page-level properties written at the top of the file."),
        ] = None,
        dry_run: Annotated[bool, Field(description=_DRY_RUN)] = True,
    ) -> dict[str, Any]:
        """Create a new page or journal file. Never replaces an existing file.

        Fails with already_exists when a page, alias or journal of that name exists.
        MUTATION: writes only when dry_run=false and the server is not read-only.
        """
        return await _call(
            lambda index: mutations.create_page(
                index, title, journal_date, blocks, properties, dry_run
            )
        )

    @tool
    async def append_blocks(
        target: Annotated[
            str,
            Field(
                description="Where to append. A block ("
                + _BLOCK_REF
                + ") makes the new blocks its "
                "last children. A page or journal ("
                + _PAGE_REF
                + ") appends at the end of that file."
            ),
        ],
        blocks: Annotated[list[dict[str, Any]], Field(description=_OUTLINE)],
        create_journal_if_missing: Annotated[
            bool, Field(description="If target is a journal date with no file, create the journal.")
        ] = False,
        expected_sha256: Annotated[str | None, Field(description=_EXPECTED)] = None,
        expected_block_sha256: Annotated[str | None, Field(description=_EXPECTED_BLOCK)] = None,
        dry_run: Annotated[bool, Field(description=_DRY_RUN)] = True,
    ) -> dict[str, Any]:
        """Append new blocks under an existing block or at the end of a page or journal.

        Only the inserted lines change; indentation follows the file's own style. Existing
        blocks are never rewritten and no id:: is added unless a block sets persist_id.
        MUTATION: writes only when dry_run=false and the server is not read-only.
        """
        return await _call(
            lambda index: mutations.append_blocks(
                index,
                target,
                blocks,
                create_journal_if_missing,
                expected_sha256,
                expected_block_sha256,
                dry_run,
            )
        )

    @tool
    async def update_block(
        ref: Annotated[str, Field(description=_BLOCK_REF)],
        text: Annotated[
            str | None,
            Field(description="New text of the block (its properties and children stay)."),
        ] = None,
        set_properties: Annotated[
            dict[str, Any] | None, Field(description="Properties to add or change, {name: value}.")
        ] = None,
        remove_properties: Annotated[
            list[str] | None, Field(description="Property names to delete (id cannot be removed).")
        ] = None,
        persist_id: Annotated[
            bool,
            Field(
                description="Add an id:: UUID to the block if it has none, so it can be referenced."
            ),
        ] = False,
        expected_block_sha256: Annotated[
            str | None,
            Field(description="sha256 of the block as you last read it; mismatch is a conflict."),
        ] = None,
        expected_sha256: Annotated[str | None, Field(description=_EXPECTED)] = None,
        dry_run: Annotated[bool, Field(description=_DRY_RUN)] = True,
    ) -> dict[str, Any]:
        """Change one block's text or properties, or give it a persisted id.

        Child blocks and every other line of the file are left byte-identical.
        MUTATION: writes only when dry_run=false and the server is not read-only.
        """
        return await _call(
            lambda index: mutations.update_block(
                index, ref, text, set_properties, remove_properties, persist_id,
                expected_block_sha256, expected_sha256, dry_run,
            )
        )  # fmt: skip

    @tool
    async def move_block(
        ref: Annotated[str, Field(description="Block to move. " + _BLOCK_REF)],
        new_parent: Annotated[
            str | None,
            Field(
                description="Block in the same file to move under; omit to move to the end of the file's top level."
            ),
        ] = None,
        expected_sha256: Annotated[str | None, Field(description=_EXPECTED)] = None,
        expected_block_sha256: Annotated[str | None, Field(description=_EXPECTED_BLOCK)] = None,
        dry_run: Annotated[bool, Field(description=_DRY_RUN)] = True,
    ) -> dict[str, Any]:
        """Move a block and its subtree to another place in the same file.

        Moves between files are not supported (error cross_document_move_not_supported).
        MUTATION: writes only when dry_run=false and the server is not read-only.
        """
        return await _call(
            lambda index: mutations.move_block(
                index, ref, new_parent, expected_sha256, expected_block_sha256, dry_run
            )
        )


__all__ = ["GRAPH_ACCESS_TOOL_NAMES", "register_graph_access_tools"]
