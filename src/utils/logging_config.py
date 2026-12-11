"""Central Loguru configuration for Matryca Plumber (rotation + retention)."""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

_CONFIGURED = False


def resolve_loguru_log_path() -> Path:
    """Resolve the rotating Loguru file sink path from env or the default location."""
    from .config_paths import resolve_loguru_log_path as _resolve

    return _resolve()


def configure_loguru(*, level: str = "INFO", stderr: bool = True) -> None:
    """Register Loguru sinks once, keeping stderr if the file is unavailable."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    from ..agent.mcp_telemetry import clear_mcp_loguru_bridge
    from ..graph.safety.write_policy import GraphReadOnlyError
    from .config_paths import ensure_plumber_log_directories

    _ops_path, log_path = ensure_plumber_log_directories()
    logger.remove()
    clear_mcp_loguru_bridge()

    file_unavailable = log_path is None
    if log_path is not None:
        try:
            logger.add(
                str(log_path),
                level=level,
                rotation="10 MB",
                retention=5,
                compression="zip",
                encoding="utf-8",
                backtrace=False,
                diagnose=False,
            )
        except OSError as exc:
            # Only OS failures opening the sink permit fallback.
            if isinstance(exc, GraphReadOnlyError) or exc.errno is None:
                raise
            print(f"Matryca Plumber Loguru file unavailable (errno {exc.errno}).", file=sys.stderr)
            file_unavailable = True
    if file_unavailable:
        print("Matryca Plumber is sending application logs to stderr only.", file=sys.stderr)
    if stderr or file_unavailable:
        logger.add(
            sys.stderr,
            level=level,
            colorize=True,
            backtrace=False,
            diagnose=False,
        )

    _CONFIGURED = True


def reset_loguru_configuration() -> None:
    """Drop all Loguru sinks so a forked/subprocess daemon can reconfigure logging."""
    global _CONFIGURED
    logger.remove()
    from ..agent.mcp_telemetry import clear_mcp_loguru_bridge

    clear_mcp_loguru_bridge()
    _CONFIGURED = False


__all__ = ["configure_loguru", "reset_loguru_configuration", "resolve_loguru_log_path"]
