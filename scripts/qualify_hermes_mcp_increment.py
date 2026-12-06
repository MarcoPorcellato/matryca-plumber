"""Exercise Phase A failure and Shadow controls in the disposable Linux image."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import signal
import stat
import sys
import zipfile
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Any

from scripts import qualify_hermes_mcp as base

_MAIN = Path("/opt/plumber-source")
_HERMES = Path("/opt/hermes/source")
_STABLE = Path("/opt/plumber-stable/lib/python3.13/site-packages")
_WHEEL = Path("/qualification-inputs/stable/matryca_plumber-2.0.0-py3-none-any.whl")
_SOURCE = "6ed2965694e09c0479fdabc7194e4157e0f493d4"
_CASES = (
    "handshake-timeout",
    "call-timeout",
    "disconnect",
    "shadow-absent",
    "shadow-ready",
    "shadow-stale",
    "hermes-read",
)
_INIT = {
    "protocolVersion": "2025-11-25",
    "capabilities": {},
    "clientInfo": {"name": "phase-a-control", "version": "1"},
}
_RECALL_PREFIX = {
    "schema_version",
    "state",
    "code",
    "graph_generation",
    "normalized_query",
    "method",
    "filters",
    "limit",
    "embedding_index_version",
    "retrieval_instruction_version",
    "results",
    "per_turn_expansion_budget",
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_sha256(root: Path) -> str:
    """Hash the complete file set for a pinned, read-only source subtree."""
    base._require(root.is_dir() and root.resolve() == root, "identity_root")
    rows: list[tuple[str, str]] = []
    size = 0
    for path in root.rglob("*"):
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            continue
        base._require(stat.S_ISREG(info.st_mode), "identity_file_type")
        size += info.st_size
        base._require(size <= 32 * 1024**2 and len(rows) < 4096, "identity_limits")
        rows.append((path.relative_to(root).as_posix(), _sha(path.read_bytes())))
    base._require(bool(rows), "identity_empty")
    return _sha("".join(f"{p}\0{h}\n" for p, h in sorted(rows)).encode())


def _identity(cohort: str) -> dict[str, str]:
    hermes_tree = tree_sha256(_HERMES / "tools")
    hermes_lock = _sha((_HERMES / "uv.lock").read_bytes())
    base._require(
        hermes_tree == "c5882b432cc1e8f0cd57acd12e68939388ac06d2410e0297f301cb004e071154"
        and hermes_lock == "16300cf807347b7fcfa3c19963f5fe950913fdb3e41e3c649ea724bc7dc997da",
        "hermes_source",
    )
    if cohort == "main":
        producer = tree_sha256(_MAIN / "src")
        lock = _sha((_MAIN / "uv.lock").read_bytes())
        base._require(
            producer == "01bf5126b1b46c96a4b1edb40507464fc1decc6739c974eb25881fd858fed25c"
            and lock == "6e28f42d2232a19c35dff9cb9378d949944d763147010b2fdb95e8f1e6e3579a",
            "main_source",
        )
    else:
        producer = _sha(_WHEEL.read_bytes())
        lock = _sha((_WHEEL.parent / "uv.lock").read_bytes())
        base._require(
            producer == "d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653"
            and lock == "1f30432ca26c140ea1934b19358b28e888aa926e942ed7b85c738d58673f686d",
            "stable_wheel",
        )
        with zipfile.ZipFile(_WHEEL) as wheel:
            members = sorted(n for n in wheel.namelist() if n.startswith("src/"))
            base._require("src/plumber_entry.py" in members, "wheel_entry")
            for name in members:
                path = _STABLE / name
                base._require(
                    path.resolve() == path and path.read_bytes() == wheel.read(name),
                    "installed_source",
                )
    return {
        "hermes_revision": base._HERMES_LOCK,
        "hermes_tools_sha256": hermes_tree,
        "hermes_lock_sha256": hermes_lock,
        "producer_revision": _SOURCE if cohort == "main" else "2.0.0",
        "producer_input_sha256": producer,
        "producer_lock_sha256": lock,
    }


def _launch(cohort: str, action: str) -> tuple[Path, tuple[str, ...]]:
    root = _MAIN if cohort == "main" else _STABLE
    interpreter = Path(f"/opt/plumber-{cohort}/bin/python")
    # Check the imported package before its code runs; no editable or ambient path.
    code = (
        "import importlib.util,sys; from pathlib import Path; "
        f"root=Path({str(root)!r}); "
        + ("sys.path.insert(0,str(root)); " if cohort == "main" else "")
        + "spec=importlib.util.find_spec('src'); "
        + "spec and spec.origin and Path(spec.origin).resolve()==root/'src/__init__.py' "
        + "or sys.exit('unexpected producer package'); "
        + action
    )
    return interpreter, ("-I", "-B", "-c", code)


def rpc_result(raw: bytes, request: int) -> dict[str, Any]:
    data = json.loads(raw)
    if not (
        isinstance(data, dict)
        and data.get("jsonrpc") == "2.0"
        and type(data.get("id")) is int
        and data["id"] == request
        and "error" not in data
        and isinstance(data.get("result"), dict)
    ):
        raise ValueError("rpc_response")
    result: dict[str, Any] = data["result"]
    return result


async def require_timeout(reader: asyncio.StreamReader, deadline: float) -> None:
    try:
        await asyncio.wait_for(reader.readline(), deadline)
    except TimeoutError:
        return
    raise ValueError("expected_timeout")


async def _send(proc: asyncio.subprocess.Process, message: dict[str, Any]) -> None:
    pipe = proc.stdin
    if pipe is None:
        raise ValueError("no_stdin")
    pipe.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
    await asyncio.wait_for(pipe.drain(), 2)


async def _rpc(
    proc: asyncio.subprocess.Process,
    identifier: int,
    method: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    await _send(proc, {"id": identifier, "method": method, "params": params})
    if proc.stdout is None:
        raise ValueError("no_stdout")
    return rpc_result(await asyncio.wait_for(proc.stdout.readline(), 15), identifier)


async def _init(proc: asyncio.subprocess.Process) -> str:
    row = await _rpc(proc, 1, "initialize", _INIT)
    base._require(
        row.get("protocolVersion") == _INIT["protocolVersion"]
        and isinstance(row.get("serverInfo"), dict),
        "wire_initialize",
    )
    await _send(proc, {"method": "notifications/initialized"})
    return str(row["protocolVersion"])


async def _tool(
    proc: asyncio.subprocess.Process,
    identifier: int,
    name: str,
    args: dict[str, str],
) -> dict[str, Any]:
    return await _rpc(proc, identifier, "tools/call", {"name": name, "arguments": args})


def _tool_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if result.get("isError") is not False or not isinstance(content, list) or not content:
        raise ValueError("wire_tool_error")
    return base._text("\n".join(x["text"] for x in content if x.get("type") == "text"))


def _pids() -> set[int]:
    return {int(p.name) for p in Path("/proc").iterdir() if p.name.isdecimal()}


async def require_reaped(
    baseline: set[int],
    budget: float,
    sample: Callable[[], set[int]] = _pids,
) -> None:
    """Wait for naturally exiting descendants; never signal a discovered PID."""
    try:
        async with asyncio.timeout(budget):
            while sample() - baseline:  # noqa: ASYNC110 - procfs snapshots have no event source.
                await asyncio.sleep(0.02)
    except TimeoutError:
        raise ValueError("owned_cleanup_unproven") from None


@asynccontextmanager
async def _owned(
    argv: list[str],
    env: dict[str, str],
    exits: list[int],
) -> AsyncIterator[asyncio.subprocess.Process]:
    baseline = _pids()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=64 * 1024,
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            if proc.stdin is not None:
                proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except TimeoutError:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 3)
        if proc.returncode is None:
            raise ValueError("owned_cleanup_unproven")
        exits.append(proc.returncode)
        await require_reaped(baseline, 2)


async def _stop(proc: asyncio.subprocess.Process) -> None:
    # The PID belongs to this direct, unreaped child in a fresh PID namespace.
    proc.send_signal(signal.SIGSTOP)
    async with asyncio.timeout(2):
        while True:
            value = (Path("/proc") / str(proc.pid) / "stat").read_text()
            if value.rsplit(") ", 1)[1][0] == "T":
                return
            await asyncio.sleep(0.01)


async def _fault(
    argv: list[str],
    env: dict[str, str],
    case: str,
    receipt: dict[str, Any],
    exits: list[int],
) -> None:
    async with _owned(argv, env, exits) as proc:
        if proc.stdout is None:
            raise ValueError("no_stdout")
        if case == "handshake-timeout":
            await _stop(proc)
            await _send(proc, {"id": 1, "method": "initialize", "params": _INIT})
            await require_timeout(proc.stdout, 0.25)
        else:
            receipt["protocol"] = await _init(proc)
            base._read_expected(_tool_text(await _tool(proc, 2, *base._READ)))
            await _stop(proc)
            name, args = base._READ
            await _send(
                proc,
                {"id": 3, "method": "tools/call", "params": {"name": name, "arguments": args}},
            )
            if case == "disconnect":
                proc.kill()
                base._require(
                    await asyncio.wait_for(proc.stdout.readline(), 3) == b"",
                    "expected_eof",
                )
            else:
                await require_timeout(proc.stdout, 0.25)
        if case != "disconnect":
            proc.kill()
        base._require(await asyncio.wait_for(proc.wait(), 3) == -signal.SIGKILL, "fault_exit")
    async with _owned(argv, env, exits) as proc:
        receipt["protocol"] = await _init(proc)
        base._read_expected(_tool_text(await _tool(proc, 2, *base._READ)))
        receipt["fresh_connection_read"] = True
    base._require(exits == [-signal.SIGKILL, 0], "fault_exit_sequence")
    receipt["fault"] = "eof" if case == "disconnect" else "deadline"


def _stable_digest(document: object) -> str:
    return _sha(json.dumps(document, sort_keys=True, separators=(",", ":")).encode())


def check_recall(bundle: dict[str, Any], *, case: str) -> dict[str, Any]:
    if case == "shadow-ready":
        expected = [{"block_uuid": base._UUID, "content_hash": _sha(base._MARKER.encode())}]
        generation = bundle.get("graph_generation")
        base._require(
            bundle.get("state") == "completed"
            and bundle.get("code") == "recall_completed"
            and type(generation) is int
            and generation == 1
            and bundle.get("results") == expected,
            "recall_provenance",
        )
    else:
        code = (
            "recall_freshness_unproven" if case == "shadow-stale" else "recall_shadow_unavailable"
        )
        base._require(
            bundle.get("state") == "unavailable"
            and bundle.get("code") == code
            and "graph_generation" in bundle
            and bundle["graph_generation"] is None
            and bundle.get("results") == [],
            "recall_negative",
        )
    base._require(
        set(bundle) == _RECALL_PREFIX | {"fingerprint", "no_progress_signature", "volatile"}
        and bundle.get("schema_version") == "recall-bundle.v1"
        and bundle.get("method") == "recall"
        and bundle.get("normalized_query") == "phasexylophone",
        "recall_envelope",
    )
    fingerprint = _stable_digest({key: bundle[key] for key in _RECALL_PREFIX})
    base._require(
        bundle["fingerprint"] == fingerprint
        and bundle["no_progress_signature"]
        == _stable_digest({"protocol": "recall-no-progress.v1", "fingerprint": fingerprint}),
        "recall_fingerprint",
    )
    return {k: bundle[k] for k in ("code", "graph_generation", "results", "fingerprint")}


async def _prepare(
    cohort: str,
    graph: Path,
    env: dict[str, str],
    case: str,
    exits: list[int],
) -> str:
    before = base._digest(base.graph_manifest(graph))
    if case not in {"shadow-ready", "shadow-stale"}:
        return before
    py, args = _launch(
        cohort,
        "from src.shadow.bootstrap import rebuild_shadow_from_graph; import os; "
        "rebuild_shadow_from_graph(os.environ['LOGSEQ_GRAPH_PATH'])",
    )
    async with _owned([str(py), *args], {**env, "MATRYCA_READ_ONLY": "false"}, exits) as proc:
        base._require(await asyncio.wait_for(proc.wait(), 45) == 0, "shadow_prepare")
    base._require(before == base._digest(base.graph_manifest(graph)), "shadow_prepare_wrote_graph")
    if case == "shadow-stale":
        page = graph / "pages" / f"{base._TITLE}.md"
        original = page.read_bytes()
        base._require(base._MARKER.encode() in original, "stale_fixture")
        page.write_bytes(original.replace(base._MARKER.encode(), b"replacement synthetic text"))
        base._require(before != base._digest(base.graph_manifest(graph)), "stale_fixture_unchanged")
    return before


def detach_cache(root: Path) -> None:
    """Move only the task-owned external cache; preserve it for inspection."""
    cache, detached = root / "cache", root / "detached-cache"
    base._require(
        root.resolve() == root
        and cache.is_dir()
        and cache.resolve() == cache
        and not os.path.lexists(detached)
        and len(list(cache.rglob("shadow.sqlite"))) == 1,
        "cache_detach_boundary",
    )
    cache.rename(detached)
    cache.mkdir(mode=0o700)


async def _shadow_status(proc: asyncio.subprocess.Process, identifier: int) -> dict[str, Any]:
    result = await _tool(
        proc,
        identifier,
        "read_graph_data",
        {
            "target_type": "shadow_status",
            "query": "",
        },
    )
    status = json.loads(_tool_text(result))
    if not isinstance(status, dict) or status.get("enabled") is not True:
        raise ValueError("shadow_not_enabled")
    return status


async def _shadow(
    argv: list[str],
    env: dict[str, str],
    case: str,
    root: Path,
    receipt: dict[str, Any],
    exits: list[int],
) -> None:
    async with _owned(argv, env, exits) as proc:
        receipt["protocol"] = await _init(proc)
        status = await _shadow_status(proc, 2)
        if case == "shadow-absent":
            # Normal startup can bootstrap the enabled cache. Capture that observation
            # before exercising a cache that is actually absent at request time.
            base._require(status.get("state") == "ready", "shadow_startup_bootstrap")
            receipt["startup_from_empty_cache"] = "ready"
            detach_cache(root)
            status = await _shadow_status(proc, 3)
        base._require(
            status.get("state") == ("stale" if case.endswith("absent") else "ready"),
            "shadow_status",
        )
        receipt["shadow_global_state"] = status["state"]
        args = {"method": "recall", "query": "phasexylophone"}
        first = check_recall(
            json.loads(_tool_text(await _tool(proc, 4, "search_graph", args))),
            case=case,
        )
        second = check_recall(
            json.loads(_tool_text(await _tool(proc, 5, "search_graph", args))),
            case=case,
        )
        base._require(first == second, "recall_repeat")
        receipt["recall"] = first
    base._require(all(code == 0 for code in exits), "shadow_exit")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("main", "stable"), required=True)
    parser.add_argument("--case", choices=_CASES, required=True)
    options = parser.parse_args(argv)
    root = Path("/scratch/attempt")
    receipt: dict[str, Any] = {"cohort": options.cohort, "case": options.case, "status": "blocked"}
    exits: list[int] = []
    try:
        base._require(
            sys.platform == "linux"
            and {x.name for x in Path("/sys/class/net").iterdir()} == {"lo"}
            and root.parent.resolve() == root.parent
            and root.parent.stat().st_uid == os.getuid()
            and not any(root.parent.iterdir())
            and os.getenv("HOME") == str(root / "home")
            and os.getenv("HERMES_HOME") == str(root / "hermes"),
            "disposable_fixture_required",
        )
        receipt["identity"] = _identity(options.cohort)
        receipt["runtime"] = {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "mcp": version("mcp"),
        }
        graph = base.create_fixture(root)
        py, args = _launch(options.cohort, "from src.plumber_entry import main; main()")
        config = base.hermes_config(root, py, args)
        server = config["mcp_servers"][base._NAME]
        is_shadow = options.case.startswith("shadow-")
        if is_shadow:
            server["env"].update(
                MATRYCA_SHADOW_DB_ENABLED="true", MATRYCA_MEMORY_GRAPH_ENABLED="true"
            )
        owner_before = _pids()
        receipt["graph_provision_sha256"] = asyncio.run(
            _prepare(options.cohort, graph, server["env"], options.case, exits),
        )
        cache_before = sorted(p.name for p in (root / "cache").rglob("shadow.sqlite"))
        base._require(
            len(cache_before) == int(options.case in {"shadow-ready", "shadow-stale"}),
            "shadow_db_provision",
        )
        frozen = base.graph_manifest(graph)
        receipt["graph_before_sha256"] = base._digest(frozen)
        if options.case == "hermes-read":
            base._hermes(root, config, receipt)
        elif is_shadow:
            asyncio.run(
                _shadow([str(py), *args], server["env"], options.case, root, receipt, exits)
            )
        else:
            asyncio.run(_fault([str(py), *args], server["env"], options.case, receipt, exits))
        receipt["graph_after_sha256"] = base._digest(base.graph_manifest(graph))
        base._require(
            receipt["graph_before_sha256"] == receipt["graph_after_sha256"], "graph_changed"
        )
        base._require(
            cache_before == sorted(p.name for p in (root / "cache").rglob("shadow.sqlite")),
            "shadow_db_materialization_changed",
        )
        asyncio.run(require_reaped(owner_before, 2))
        receipt["cleanup_before_exit"] = True
        receipt["status"] = "observations_complete"
    except Exception as exc:
        receipt["error_type"] = type(exc).__name__
        if (
            isinstance(exc, ValueError)
            and len(exc.args) == 1
            and exc.args[0]
            in {
                "rpc_response",
                "wire_initialize",
                "wire_tool_error",
                "shadow_status",
                "shadow_startup_bootstrap",
                "cache_detach_boundary",
                "recall_provenance",
                "recall_negative",
                "recall_envelope",
                "recall_fingerprint",
                "owned_cleanup_unproven",
                "unreaped_namespace_children",
                "expected_timeout",
                "shadow_db_provision",
                "stable_wheel",
                "main_source",
                "installed_source",
                "hermes_source",
                "shadow_prepare",
                "graph_changed",
                "canonical_block",
            }
        ):
            receipt["error_category"] = exc.args[0]
    finally:
        receipt["child_exit_codes"] = exits
        print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["status"] == "observations_complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
