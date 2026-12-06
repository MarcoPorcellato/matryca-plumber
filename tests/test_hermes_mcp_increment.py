"""False-positive controls for the isolated Phase A probe."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from scripts import qualify_hermes_mcp_increment as probe


@pytest.mark.parametrize(
    "body",
    [
        {"jsonrpc": "2.0", "id": True, "result": {}},
        {"jsonrpc": "2.0", "id": 2, "result": {}},
        {"jsonrpc": "2.0", "id": 1, "result": {}, "error": {}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -1}},
    ],
)
def test_wrong_or_error_response_is_not_a_success(body: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="rpc_response"):
        probe.rpc_result(json.dumps(body).encode(), 1)


@pytest.mark.asyncio
async def test_live_response_and_eof_cannot_count_as_timeout() -> None:
    for data in (b"", b"not a timeout\n"):
        source = asyncio.StreamReader()
        source.feed_data(data)
        source.feed_eof()
        with pytest.raises(ValueError, match="expected_timeout"):
            await probe.require_timeout(source, 0.1)


def test_source_manifest_detects_changed_bytes_and_ignores_no_extra_files(tmp_path: Path) -> None:
    (tmp_path / "module.py").write_bytes(b"before")
    expected = hashlib.sha256(
        b"module.py\0" + hashlib.sha256(b"before").hexdigest().encode() + b"\n"
    ).hexdigest()
    assert probe.tree_sha256(tmp_path) == expected
    (tmp_path / "module.py").write_bytes(b"after!")
    assert probe.tree_sha256(tmp_path) != expected
    (tmp_path / "outside.py").symlink_to(tmp_path / "module.py")
    with pytest.raises(ValueError, match="identity_file_type"):
        probe.tree_sha256(tmp_path)


def test_unavailable_recall_cannot_smuggle_results_or_a_generation() -> None:
    with pytest.raises(ValueError, match="recall_negative"):
        probe.check_recall(
            {"results": [{"block_uuid": "unexpected"}], "graph_generation": 1},
            case="shadow-stale",
        )


@pytest.mark.asyncio
async def test_namespace_reap_waits_for_a_transient_child_but_rejects_a_survivor() -> None:
    states = iter([{1, 2, 3}, {1, 2}])
    await probe.require_reaped({1, 2}, 1, lambda: next(states))
    with pytest.raises(ValueError, match="owned_cleanup_unproven"):
        await probe.require_reaped({1, 2}, 0.02, lambda: {1, 2, 3})


def test_missing_cache_probe_preserves_detached_bytes_and_rejects_a_second_detach(
    tmp_path: Path,
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "shadow.sqlite").write_bytes(b"synthetic database")
    probe.detach_cache(tmp_path)
    assert list(cache.iterdir()) == []
    assert (tmp_path / "detached-cache" / "shadow.sqlite").read_bytes() == b"synthetic database"
    with pytest.raises(ValueError, match="cache_detach_boundary"):
        probe.detach_cache(tmp_path)
