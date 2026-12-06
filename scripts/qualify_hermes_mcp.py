"""Exercise Phase A against one preprovisioned Plumber cohort and an isolated client."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import importlib.util
import json
import os
import platform
import re
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

_NAME = "plumber_phase_a"
_TITLE = "Qualification Alpha"
_DECOY = "Qualification Decoy"
_UUID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_MARKER = "phasexylophone north archive"
_READ = ("read_graph_data", {"target_type": "block_ast", "query": f"{_TITLE}|{_UUID}"})
_SEARCH = ("search_graph", {"method": "regex", "query": r"\bphasexylophone\b"})
_TOOLS = {"read_graph_data", "search_graph"}
_STABLE_PRODUCER = Path("/opt/plumber-stable/bin/matryca-plumber")
_MAIN_PRODUCER = Path("/opt/plumber-main/bin/python")
_HERMES_SOURCE = Path("/opt/hermes/source")
_HERMES_LOCK = "297552a9d646119871391d202509822cd86330df"
_WRITE_CASES: dict[str, dict[str, Any]] = {
    "mutate_graph": {
        "action": "write_outline",
        "target": f"{_TITLE}|{_UUID}",
        "payload": '{"text":"deny"}',
    },
    "refactor_blocks": {
        "action": "split_large",
        "target_uuid": _TITLE,
        "payload": '{"min_chars":40,"max_blocks":2,"dry_run":false}',
    },
    "store_fact": {"fact": "Synthetic write denial"},
    "ingest_document": {"source_name": "sample.md", "raw_text": "- Synthetic text"},
    "import_tana": {"export_path": "/scratch/attempt/tana.json", "dry_run": False},
}
_ALL_TOOLS = _TOOLS | _WRITE_CASES.keys() | {"run_linter"}
_MAX_GRAPH_ENTRIES = 64
_MAX_GRAPH_BYTES = 64 * 1024


def _require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def create_fixture(root: Path) -> Path:
    """Provision only deterministic synthetic bytes in an exclusive attempt directory."""
    root.mkdir(mode=0o700)
    graph = root / "graph"
    pages = graph / "pages"
    catalog = graph / ".matryca_semantic_cache"
    for path in (pages, catalog):
        path.mkdir(parents=True)
    for name in ("cache", "home", "hermes", "tmp"):
        (root / name).mkdir(mode=0o700)
    rows = {
        _TITLE: f"- {_MARKER}\n  id:: {_UUID}\n",
        _DECOY: "- Ordinary unrelated material\n  id:: bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb\n",
        "Matryca Master Index": f"- [[{_TITLE}]]\n- [[{_DECOY}]]\n",
    }
    entries = {}
    for title, body in rows.items():
        path = pages / f"{title}.md"
        path.write_text(body, encoding="utf-8")
        os.utime(path, ns=(1_750_000_000_000_000_000,) * 2)
        if title != "Matryca Master Index":
            entries[title] = {"summary": "Synthetic page", "last_mtime": path.stat().st_mtime_ns}
    (catalog / "master_catalog.json").write_text(
        json.dumps({"version": 1, "pages": entries}, sort_keys=True), encoding="utf-8"
    )
    (root / "tana.json").write_text('{"docs":[]}', encoding="utf-8")
    return graph


def graph_manifest(root: Path) -> dict[str, dict[str, str | int]]:
    """Snapshot a bounded fixture without following file or directory symlinks."""
    _require(root.resolve(strict=True) == root and root.is_dir(), "graph_root")
    pending = [root]
    result: dict[str, dict[str, str | int]] = {}
    total = 0
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as children:
            for entry in children:
                _require(len(result) < _MAX_GRAPH_ENTRIES, "graph_entries")
                path = Path(entry.path)
                relative = path.relative_to(root).as_posix()
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode):
                    result[relative] = {"kind": "symlink", "target": os.readlink(path)}
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                    result[relative] = {"kind": "directory"}
                elif stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    _require(total <= _MAX_GRAPH_BYTES, "graph_bytes")
                    with os.fdopen(
                        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
                    ) as stream:
                        opened = os.fstat(stream.fileno())
                        _require(
                            stat.S_ISREG(opened.st_mode)
                            and (opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino),
                            "graph_file_replaced",
                        )
                        data = stream.read(info.st_size + 1)
                    _require(len(data) == info.st_size, "graph_file_size")
                    result[relative] = {
                        "kind": "file",
                        "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                else:
                    raise ValueError("graph_file_type")
    return result


def hermes_config(
    root: Path, producer: Path, args: tuple[str, ...] = ()
) -> dict[str, dict[str, dict[str, Any]]]:
    """Share the exact producer configuration across the exposed and raw clients."""
    return {
        "mcp_servers": {
            _NAME: {
                "command": str(producer),
                "args": list(args),
                "enabled": True,
                "lazy": False,
                "connect_timeout": 30,
                "timeout": 15,
                "env": {
                    "HOME": str(root / "home"),
                    "TMPDIR": str(root / "tmp"),
                    "LOGSEQ_GRAPH_PATH": str(root / "graph"),
                    "MATRYCA_CACHE_PATH": str(root / "cache"),
                    "MATRYCA_PLUMBER_LOG_PATH": str(root / "home" / "logs" / "ops.log"),
                    "MATRYCA_LOGURU_LOG_PATH": str(root / "home" / "logs" / "runtime.log"),
                    "MATRYCA_MCP_ENABLED": "true",
                    "MATRYCA_READ_ONLY": "true",
                    "MATRYCA_SHADOW_DB_ENABLED": "false",
                    "MATRYCA_DUAL_EMBEDDING_ENABLED": "false",
                    "LD_LIBRARY_PATH": "/opt/plumber-python/lib",
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
                "tools": {"include": sorted(_TOOLS), "prompts": False, "resources": False},
            }
        }
    }


def _text(payload: object) -> str:
    _require(isinstance(payload, str) and 0 < len(payload) <= 64 * 1024, "tool_output")
    return str(payload)


def _read_expected(payload: object) -> None:
    value = _text(payload)
    _require(_MARKER in value and _DECOY not in value, "canonical_block")


def _search_expected(payload: object) -> None:
    value = _text(payload)
    _require(
        f"`pages/{_TITLE}.md`:1 — - {_MARKER}" in value and _DECOY not in value,
        "canonical_search_source",
    )


def _timed(call: Callable[[], object], check: Callable[[object], None]) -> float:
    start = time.monotonic()
    result = call()
    check(result)
    return round(time.monotonic() - start, 6)


def _raw_text(result: Any) -> str:
    _require(
        not (getattr(result, "is_error", None) or getattr(result, "isError", False)),
        "unexpected_mcp_error",
    )
    return _text("\n".join(part.text for part in result.content if part.type == "text"))


async def _generic(config: dict[str, Any], receipt: dict[str, Any]) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    start = time.monotonic()
    async with asyncio.timeout(90):
        async with (
            stdio_client(
                StdioServerParameters(
                    command=config["command"], args=config["args"], env=config["env"]
                )
            ) as streams,
            ClientSession(*streams) as client,
        ):
            init = await client.initialize()
            receipt["protocol"] = _protocol(init)
            listed = await client.list_tools()
            names = [tool.name for tool in listed.tools]
            _require(len(names) == len(set(names)) and set(names) == _ALL_TOOLS, "raw_tools")
            receipt["raw_tools"] = sorted(names)
            receipt["connect_s"] = round(time.monotonic() - start, 6)
            for case, (tool, args), verify in (
                ("raw_read", _READ, _read_expected),
                ("raw_search", _SEARCH, _search_expected),
            ):
                started = time.monotonic()
                verify(_raw_text(await client.call_tool(tool, arguments=args)))
                receipt[case + "_s"] = round(time.monotonic() - started, 6)
            denied = []
            for tool, args in _WRITE_CASES.items():
                result = await client.call_tool(tool, arguments=args)
                envelope = json.loads(_raw_text(result))
                _require(
                    isinstance(envelope, dict)
                    and envelope.get("ok") is False
                    and envelope.get("code") == "graph_read_only",
                    f"write_policy_{tool}",
                )
                denied.append(tool)
                receipt["policy_denied"] = denied
            _raw_text(await client.call_tool("run_linter", arguments={"linter_name": "block_refs"}))
            receipt["linter"] = "block_refs_returned"
    receipt["client_closed"] = True


def _disabled(config: dict[str, Any]) -> None:
    argv = [config["command"], *config["args"]]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        disabled = subprocess.run(
            argv,
            env={**config["env"], "MATRYCA_MCP_ENABLED": "false"},
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            timeout=10,
            check=False,
        )
        _require(disabled.returncode == 2 and stdout.tell() == 0, "disabled_exit")
        _require(stderr.tell() <= 8192, "disabled_stderr_size")
        stderr.seek(0)
        _require(b"MCP stdio server is disabled" in stderr.read(8192), "disabled_message")


async def _controls(config: dict[str, Any], receipt: dict[str, Any]) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    await asyncio.to_thread(_disabled, config)
    receipt["disabled_mcp"] = "exit_2_no_protocol_stdout"
    async with asyncio.timeout(30):
        async with (
            stdio_client(
                StdioServerParameters(
                    command=config["command"], args=config["args"], env=config["env"]
                )
            ) as streams,
            ClientSession(*streams) as client,
        ):
            receipt["protocol"] = _protocol(await client.initialize())
            result = await client.call_tool(
                "read_graph_data",
                arguments={"target_type": {"not": "a string"}, "query": "synthetic"},
            )
            _require(getattr(result, "isError", False) is True, "malformed_not_rejected")
            receipt["malformed_tool_arguments"] = "structured_mcp_error"
            _read_expected(_raw_text(await client.call_tool(_READ[0], arguments=_READ[1])))
            receipt["valid_read_after_error"] = True
    receipt["client_closed"] = True


def _protocol(init: object) -> str:
    value = getattr(init, "protocol_version", None) or getattr(init, "protocolVersion", None)
    _require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
        "negotiated_protocol",
    )
    return str(value)


def _hermes(root: Path, config: dict[str, Any], receipt: dict[str, Any]) -> None:
    # These are readback/dispatch points of the exact host revision, not our own MCP client.
    sys.path.insert(0, str(_HERMES_SOURCE))
    modules = {}
    for mode in ("discovery", "lifecycle", "registry"):
        name = "tools.registry" if mode == "registry" else f"tools.mcp_tool_{mode}"
        origin = importlib.util.find_spec(name)
        _require(
            origin is not None
            and origin.origin is not None
            and Path(origin.origin).resolve().is_relative_to(_HERMES_SOURCE),
            "hermes_import_origin",
        )
        modules[mode] = importlib.import_module(name)
    mcp_tool_discovery = modules["discovery"]
    registry = modules["registry"].registry
    (root / "hermes" / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
    start = time.monotonic()
    try:
        discovered = mcp_tool_discovery.discover_mcp_tools([_NAME])
        registered = {
            public: name
            for name in discovered
            for public in _TOOLS
            if name in {f"mcp_{_NAME}_{public}", f"mcp__{_NAME}__{public}"}
        }
        _require(len(discovered) == len(_TOOLS) and set(registered) == _TOOLS, "host_allowlist")
        connected = mcp_tool_discovery._get_connected_server_for_call(_NAME)
        _require(connected is not None, "host_live_connection")
        receipt["protocol"] = _protocol(getattr(connected, "initialize_result", None))
        receipt["registered_tools"] = sorted(registered)
        receipt["connect_s"] = round(time.monotonic() - start, 6)

        def call(name: str, args: dict[str, str]) -> object:
            result = registry.dispatch(registered[name], args)
            envelope = json.loads(result) if isinstance(result, str) else result
            _require(isinstance(envelope, dict) and "error" not in envelope, "host_tool_result")
            return envelope.get("result")

        for sample in ("cold", "warm"):
            receipt[f"{sample}_read_s"] = _timed(lambda: call(*_READ), _read_expected)
            receipt[f"{sample}_search_s"] = _timed(lambda: call(*_SEARCH), _search_expected)
    finally:
        modules["lifecycle"].shutdown_mcp_servers(names={_NAME})
    receipt["client_closed"] = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("stable", "main"), required=True)
    parser.add_argument("--client", choices=("generic", "hermes", "controls"), required=True)
    args = parser.parse_args(argv)
    # The outer container must independently prove image, mounts, limits and terminal state.
    scratch = Path("/scratch")
    root = scratch / "attempt"
    receipt: dict[str, Any] = {"cohort": args.cohort, "client": args.client, "status": "blocked"}
    graph: Path | None = None
    before: dict[str, dict[str, str | int]] | None = None
    try:
        _require(
            sys.platform == "linux"
            and {x.name for x in Path("/sys/class/net").iterdir()} == {"lo"},
            "network_isolation_required",
        )
        _require(
            scratch.resolve(strict=True) == scratch
            and scratch.is_dir()
            and scratch.stat().st_uid == os.getuid()
            and not any(scratch.iterdir()),
            "fresh_scratch_required",
        )
        _require(
            os.environ.get("HOME") == str(root / "home")
            and os.environ.get("HERMES_HOME") == str(root / "hermes"),
            "isolated_home_required",
        )
        producer = _STABLE_PRODUCER if args.cohort == "stable" else _MAIN_PRODUCER
        producer_args = (
            ()
            if args.cohort == "stable"
            else (
                "-I",
                "-B",
                "-c",
                "import sys; sys.path.insert(0, '/opt/plumber-source'); "
                "from src.plumber_entry import main; raise SystemExit(main())",
            )
        )
        _require(producer.is_file() and os.access(producer, os.X_OK), "producer_missing")
        receipt.update(
            python=platform.python_version(),
            machine=platform.machine(),
            mcp=version("mcp"),
            hermes_source_expected=_HERMES_LOCK,
        )
        graph = create_fixture(root)
        _require(not any((root / "cache").iterdir()), "fresh_external_cache")
        before = graph_manifest(graph)
        receipt["graph_before_sha256"] = _digest(before)
        config = hermes_config(root, producer, producer_args)
        if args.client == "generic":
            asyncio.run(_generic(config["mcp_servers"][_NAME], receipt))
        elif args.client == "controls":
            asyncio.run(_controls(config["mcp_servers"][_NAME], receipt))
        else:
            _hermes(root, config, receipt)
        receipt["external_cache_entries"] = sorted(graph_manifest(root / "cache"))
        receipt["status"] = "observations_complete"
    except Exception as exc:
        # Do not publish exception strings produced by external package code.
        receipt["error_type"] = type(exc).__name__
        if isinstance(exc, ValueError) and len(exc.args) == 1 and isinstance(exc.args[0], str):
            reason = exc.args[0]
            if re.fullmatch(r"[a-z_]{1,60}", reason, flags=re.ASCII):
                receipt["error_category"] = reason
    finally:
        if graph is not None and before is not None:
            try:
                after = graph_manifest(graph)
                receipt["graph_after_sha256"] = _digest(after)
                receipt["graph_unchanged"] = before == after
                if before != after:
                    receipt["status"] = "blocked"
            except (OSError, ValueError):
                receipt["status"] = "blocked"
                receipt["graph_unchanged"] = None
        print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["status"] == "observations_complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
