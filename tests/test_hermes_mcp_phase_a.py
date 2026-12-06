"""Verify the synthetic qualification boundary without launching either runtime."""

import hashlib
from pathlib import Path

import pytest
from scripts.qualify_hermes_mcp import create_fixture, graph_manifest, hermes_config


def test_fixture_owns_a_new_root_and_has_stable_independent_content(tmp_path: Path) -> None:
    root = tmp_path / "attempt"
    graph = create_fixture(root)
    with pytest.raises(FileExistsError):
        create_fixture(root)
    items = graph_manifest(graph)
    sample = b"- phasexylophone north archive\n  id:: aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa\n"
    assert items["pages/Qualification Alpha.md"] == {
        "kind": "file",
        "size": len(sample),
        "sha256": hashlib.sha256(sample).hexdigest(),
    }
    assert items["pages"]["kind"] == "directory"
    original = items["pages/Qualification Alpha.md"]
    (graph / "pages" / "Qualification Alpha.md").write_bytes(sample + b"- changed\n")
    assert graph_manifest(graph)["pages/Qualification Alpha.md"] != original


def test_manifest_records_links_without_opening_the_target(tmp_path: Path) -> None:
    graph = create_fixture(tmp_path / "attempt")
    link = graph / "pages" / "Missing.md"
    link.symlink_to("../does-not-exist")
    assert graph_manifest(graph)["pages/Missing.md"] == {
        "kind": "symlink",
        "target": "../does-not-exist",
    }
    link.unlink()
    assert "pages/Missing.md" not in graph_manifest(graph)


def test_hermes_configuration_limits_exposure_and_independently_denies_writes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "attempt"
    graph = create_fixture(root)
    servers = hermes_config(root, Path("/opt/plumber/bin/matryca-plumber"))["mcp_servers"]
    assert set(servers) == {"plumber_phase_a"}
    server = servers["plumber_phase_a"]
    assert server["lazy"] is False
    assert server["tools"] == {
        "include": ["read_graph_data", "search_graph"],
        "prompts": False,
        "resources": False,
    }
    assert server["env"]["MATRYCA_READ_ONLY"] == "true"
    assert server["env"]["LOGSEQ_GRAPH_PATH"] == str(graph)
    assert not Path(server["env"]["MATRYCA_CACHE_PATH"]).is_relative_to(graph)
    for key in ("MATRYCA_PLUMBER_LOG_PATH", "MATRYCA_LOGURU_LOG_PATH"):
        assert Path(server["env"][key]).is_relative_to(root / "home")
