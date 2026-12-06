"""Strengthened Phase A probe: independent filesystem and producer read-only checks."""

from __future__ import annotations

import argparse
import asyncio
import errno
import hashlib
import importlib
import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

from scripts import qualify_hermes_mcp as base
from scripts import qualify_hermes_mcp_increment as increment

_GRAPH = Path("/qualification-graph")
_SCRATCH = Path("/scratch")
_ATTEMPT = _SCRATCH / "attempt"
_SENTINEL = ".qualification-write-probe"
_SENTINEL_DATA = b"synthetic write sentinel\n"
_UNRESOLVED = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
_MTIME = 1_750_000_000_000_000_000
_EXPECTED_TREES = {
    "/opt/plumber-source": (
        1068,
        "90ef55c72f6c00c8b23dcbb77b61f8773cdb0ef78e56f769df97ee34da185acc",
    ),
    "/opt/hermes/source": (
        19680,
        "884b484d898dfad0b27b2a46da9554e21826dbab1a7228819bcfaa1aab6ac73b",
    ),
}
_ERRORS = {
    "block_contract",
    "lint_contract",
    "fixture_identity",
    "fixture_symlink",
    "mount_not_read_only",
    "sentinel_not_erofs",
    "sentinel_writable",
    "writable_control",
    "runtime_not_isolated",
    "source_tree_identity",
    "source_tree_limits",
    "source_file_type",
    "stable_wheel",
    "main_source",
    "installed_source",
    "hermes_source",
    "hermes_origin",
    "host_allowlist",
    "host_connection",
    "host_tool_result",
    "policy_denial",
    "raw_inventory",
    "graph_changed",
    "mount_disposition_changed",
    "owned_cleanup_unproven",
    "negotiated_protocol",
    "canonical_search_source",
    "unexpected_mcp_error",
}


def create_readonly_fixture(root: Path) -> Path:
    """Provision the synthetic graph outside the subject container."""
    graph = base.create_fixture(root)
    page = graph / "pages" / f"{base._TITLE}.md"
    with page.open("a", encoding="utf-8") as file:
        file.write(f"- Unrelated sibling (({_UNRESOLVED}))\n")
    os.utime(page, ns=(_MTIME, _MTIME))
    (graph / _SENTINEL).write_bytes(_SENTINEL_DATA)
    return graph


def require_block(payload: object) -> None:
    expected = (
        f"# Block AST excerpt\n\n- **Page:** [[{base._TITLE}]]\n"
        f"- **Block UUID:** `{base._UUID}`\n\n"
        f"```markdown\n- {base._MARKER}\n  id:: {base._UUID}\n```"
    )
    base._require(isinstance(payload, str) and payload.rstrip() == expected, "block_contract")


def require_lint(payload: object) -> None:
    lines = payload.splitlines() if isinstance(payload, str) else []
    prefix = "# Block reference lint (`((uuid))`)"
    finding = f"- `pages/{base._TITLE}.md` — `(({_UNRESOLVED}))` — **unresolved**"
    sections = [line for line in lines if line.startswith("- `")]
    base._require(
        bool(lines)
        and lines[0] == prefix
        and lines.count("## Findings") == 1
        and sum(line.startswith("- **Issues:**") for line in lines) == 1
        and sum(line.startswith("- **Block refs parsed:**") for line in lines) == 1
        and "- **Issues:** 1" in lines
        and "- **Block refs parsed:** 1" in lines
        and sections == [finding],
        "lint_contract",
    )


def require_write_denied(path: Path) -> None:
    """Probe open-for-write without changing bytes even if the mount is writable."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    except OSError as exc:
        if exc.errno == errno.EROFS:
            return
        raise ValueError("sentinel_not_erofs") from None
    os.close(fd)
    raise ValueError("sentinel_writable")


def mount_is_read_only() -> bool:
    # /qualification-graph has no escaped bytes in mountinfo.
    rows = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    exact = [row for row in rows if row[4] == str(_GRAPH)]
    return (
        len(exact) == 1
        and "ro" in exact[0][5].split(",")
        and bool(os.statvfs(_GRAPH).f_flag & os.ST_RDONLY)
        and not any(row[4].startswith(f"{_GRAPH}/") for row in rows)
    )


def source_tree_sha256(root: Path) -> tuple[int, str]:
    """Digest every regular file and executable bit in one read-only image tree."""
    pending = [root]
    rows: list[tuple[str, str, str]] = []
    size = 0
    while pending:
        for path in pending.pop().iterdir():
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
                continue
            base._require(stat.S_ISREG(info.st_mode), "source_file_type")
            size += info.st_size
            base._require(size <= 512 * 1024**2 and len(rows) < 25000, "source_tree_limits")
            mode = "100755" if info.st_mode & stat.S_IXUSR else "100644"
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            rows.append((path.relative_to(root).as_posix(), mode, digest))
    hashed = hashlib.sha256()
    for relative_path, mode, digest in sorted(rows):
        hashed.update(f"{mode}\0{relative_path}\0{digest}\n".encode())
    return len(rows), hashed.hexdigest()


def _identity(cohort: str, client: str) -> dict[str, Any]:
    result: dict[str, Any] = dict(increment._identity(cohort))
    roots: list[str] = []
    if cohort == "main":
        roots.append("/opt/plumber-source")
    if client == "hermes":
        roots.append("/opt/hermes/source")
    verified = {}
    for root in roots:
        observed = source_tree_sha256(Path(root))
        base._require(observed == _EXPECTED_TREES[root], "source_tree_identity")
        verified["hermes" if root.endswith("/hermes/source") else "plumber_main"] = {
            "files": observed[0],
            "manifest_sha256": observed[1],
        }
    result["verified_full_runtime_source_trees"] = verified
    return result


async def _direct(server: dict[str, Any], receipt: dict[str, Any]) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async with asyncio.timeout(75):
        async with (
            stdio_client(
                StdioServerParameters(
                    command=server["command"],
                    args=server["args"],
                    env=server["env"],
                )
            ) as streams,
            ClientSession(*streams) as client,
        ):
            receipt["protocol"] = base._protocol(await client.initialize())
            listed = [entry.name for entry in (await client.list_tools()).tools]
            base._require(
                len(listed) == len(set(listed)) and set(listed) == base._ALL_TOOLS, "raw_inventory"
            )
            for (name, args), verify in (
                (base._READ, require_block),
                (base._SEARCH, base._search_expected),
            ):
                verify(base._raw_text(await client.call_tool(name, arguments=args)))
            receipt["reads"] = ["block_page_uuid_excerpt", "regex_path_line"]
            require_lint(
                base._raw_text(
                    await client.call_tool(
                        "run_linter",
                        arguments={
                            "linter_name": "block_refs",
                        },
                    )
                )
            )
            receipt["linter"] = "one_expected_unresolved_reference"
            denied: list[str] = []
            receipt["policy_denied"] = denied
            for name, args in base._WRITE_CASES.items():
                outcome = json.loads(base._raw_text(await client.call_tool(name, arguments=args)))
                base._require(
                    isinstance(outcome, dict)
                    and outcome.get("ok") is False
                    and outcome.get("code") == "graph_read_only",
                    "policy_denial",
                )
                denied.append(name)


def _hermes(config: dict[str, Any], receipt: dict[str, Any]) -> None:
    source = base._HERMES_SOURCE
    sys.path.insert(0, str(source))
    modules = []
    for name in ("tools.mcp_tool_discovery", "tools.mcp_tool_lifecycle", "tools.registry"):
        spec = importlib.util.find_spec(name)
        base._require(
            spec is not None
            and spec.origin is not None
            and Path(spec.origin).resolve().is_relative_to(source),
            "hermes_origin",
        )
        modules.append(importlib.import_module(name))
    discovery, lifecycle, registry_module = modules
    (_ATTEMPT / "hermes" / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
    try:
        names = discovery.discover_mcp_tools([base._NAME])
        registered = {
            short: label
            for label in names
            for short in base._TOOLS
            if label in {f"mcp_{base._NAME}_{short}", f"mcp__{base._NAME}__{short}"}
        }
        base._require(
            len(names) == len(base._TOOLS) and set(registered) == base._TOOLS, "host_allowlist"
        )
        actual = discovery._get_connected_server_for_call(base._NAME)
        base._require(actual is not None, "host_connection")
        receipt["protocol"] = base._protocol(getattr(actual, "initialize_result", None))
        for (name, args), verify in (
            (base._READ, require_block),
            (base._SEARCH, base._search_expected),
        ):
            raw = registry_module.registry.dispatch(registered[name], args)
            outcome = json.loads(raw) if isinstance(raw, str) else raw
            base._require(isinstance(outcome, dict) and "error" not in outcome, "host_tool_result")
            verify(outcome.get("result"))
        receipt["reads"] = ["block_page_uuid_excerpt", "regex_path_line"]
        receipt["registered_tools"] = sorted(registered)
    finally:
        lifecycle.shutdown_mcp_servers(names={base._NAME})


def _writable_roots() -> list[str]:
    _ATTEMPT.mkdir(mode=0o700)
    roots = ("cache", "home", "hermes", "tmp", "home/logs")
    for name in roots:
        root = _ATTEMPT / name
        root.mkdir(mode=0o700)
        path = root / ".write-control"
        with path.open("xb") as stream:
            stream.write(_SENTINEL_DATA)
        base._require(path.read_bytes() == _SENTINEL_DATA, "writable_control")
    (_ATTEMPT / "tana.json").write_text('{"docs":[]}', encoding="utf-8")
    return list(roots)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("main", "stable"), required=True)
    parser.add_argument("--client", choices=("direct", "hermes"), required=True)
    parser.add_argument("--fixture-sha256", required=True)
    args = parser.parse_args(argv)
    receipt: dict[str, Any] = {
        "profile": "filesystem_read_only",
        "cohort": args.cohort,
        "client": args.client,
        "status": "blocked",
    }
    try:
        base._require(
            sys.platform == "linux"
            and {x.name for x in Path("/sys/class/net").iterdir()} == {"lo"}
            and _SCRATCH.resolve() == _SCRATCH
            and _SCRATCH.stat().st_uid == os.getuid()
            and not any(_SCRATCH.iterdir())
            and os.getenv("HOME") == str(_ATTEMPT / "home")
            and os.getenv("HERMES_HOME") == str(_ATTEMPT / "hermes"),
            "runtime_not_isolated",
        )
        base._require(mount_is_read_only(), "mount_not_read_only")
        baseline = base.graph_manifest(_GRAPH)
        base._require(
            all(item["kind"] != "symlink" for item in baseline.values()), "fixture_symlink"
        )
        before = base._digest(baseline)
        base._require(
            re.fullmatch(r"[a-f0-9]{64}", args.fixture_sha256) is not None
            and before == args.fixture_sha256
            and (_GRAPH / _SENTINEL).read_bytes() == _SENTINEL_DATA,
            "fixture_identity",
        )
        receipt["graph_before_sha256"] = before
        require_write_denied(_GRAPH / _SENTINEL)
        receipt["filesystem_write"] = "EROFS"
        receipt["writable_controls"] = _writable_roots()
        receipt["identity"] = _identity(args.cohort, args.client)
        interpreter, command = increment._launch(
            args.cohort,
            "from src.plumber_entry import main; main()",
        )
        config = base.hermes_config(_ATTEMPT, interpreter, command)
        owned_before = increment._pids()
        server = config["mcp_servers"][base._NAME]
        server["env"]["LOGSEQ_GRAPH_PATH"] = str(_GRAPH)
        if args.client == "direct":
            asyncio.run(_direct(server, receipt))
        else:
            _hermes(config, receipt)
        asyncio.run(increment.require_reaped(owned_before, 2))
        receipt["cleanup_before_exit"] = True
        receipt["graph_after_sha256"] = base._digest(base.graph_manifest(_GRAPH))
        base._require(before == receipt["graph_after_sha256"], "graph_changed")
        base._require(mount_is_read_only(), "mount_disposition_changed")
        receipt["status"] = "observations_complete"
    except Exception as exc:
        reason = exc.args[0] if isinstance(exc, ValueError) and len(exc.args) == 1 else None
        receipt["error_category"] = (
            reason if isinstance(reason, str) and reason in _ERRORS else "unexpected_failure"
        )
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["status"] == "observations_complete" else 2
