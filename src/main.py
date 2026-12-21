"""Application entrypoint: load config and run the headless MCP server (stdio)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from loguru import logger
from mcp.server.fastmcp import FastMCP

from .agent.mcp_graph_access import register_graph_access_tools
from .agent.mcp_server import AppContext, register_mcp_tools
from .agent.mcp_telemetry import install_loguru_mcp_bridge
from .config import load_matryca_wiki_config
from .graph.markdown_blocks import sweep_dangling_atomic_tmp_files
from .graph.page_write_lock import clear_page_write_locks
from .graph.path_sandbox import resolved_graph_root
from .graph.safety.write_policy import RuntimeWritePolicy
from .utils.logging_config import configure_loguru
from .utils.runtime_bootstrap import prepare_matryca_runtime

configure_loguru()
install_loguru_mcp_bridge()


@asynccontextmanager
async def app_lifespan(_server: FastMCP) -> AsyncIterator[AppContext]:
    """Prepare wiki config and graph hygiene for the stdio session lifetime.

    Args:
        _server: FastMCP instance (unused; reserved for future hooks).

    Yields:
        Application context holding :class:`MatrycaWikiConfig`.
    """
    load_dotenv()
    wiki_config = load_matryca_wiki_config()
    graph_path = os.environ.get("LOGSEQ_GRAPH_PATH", "").strip()
    resolved_root = None
    if graph_path:
        resolved_root = resolved_graph_root(graph_path)
        os.chdir(str(resolved_root))
    read_only = resolved_root is not None and RuntimeWritePolicy.from_env(resolved_root).read_only
    # Lazy AST: handshake must not block on full-vault parse (Hermes connect_timeout).
    # The bootstrap policy suppresses graph-local provisioning under Read Only while
    # still allowing the derived external Shadow cache to reconcile from Markdown.
    prepare_matryca_runtime(
        graph_root=resolved_root,
        wiki_config=wiki_config,
        eager_graph=False,
    )
    if resolved_root is not None and not read_only:
        swept = await asyncio.to_thread(sweep_dangling_atomic_tmp_files, str(resolved_root))
        if swept:
            logger.bind(graph=str(resolved_root), removed=swept).info(
                "Swept dangling atomic-write temp files at startup",
            )
    logger.bind(namespaces=len(wiki_config.namespaces)).info(
        "Matryca MCP lifespan started (headless stdio)",
    )
    try:
        yield AppContext(wiki_config=wiki_config)
    finally:
        clear_page_write_locks()
        logger.info("Matryca MCP lifespan stopped")


mcp = FastMCP("matryca-logseq-llm-wiki", lifespan=app_lifespan)
register_mcp_tools(mcp)
# Fork: unified page-and-journal access tools (matryca.graph.access/v1).
register_graph_access_tools(mcp)


async def _run_stdio_server() -> None:
    """Run the FastMCP stdio transport on the current event loop."""
    await mcp.run_stdio_async()


def main() -> None:
    """CLI entrypoint for ``python -m src.main``."""
    asyncio.run(_run_stdio_server())


if __name__ == "__main__":
    main()
