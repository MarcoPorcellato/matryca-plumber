"""Pages that are not valid UTF-8 are quarantined, not fatal, for the Shadow cache.

Regression for GitHub #698: one ``.md`` file that cannot be decoded as UTF-8 (invalid
bytes, UTF-16 with a BOM) used to abort the whole rebuild and leave the cache in
``error`` with no pages. The UTF-8 contract is unchanged and strict: nothing is
converted, replaced, or re-read with another encoding, and Markdown stays authoritative.
All graphs here are synthetic.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from loguru import logger
from src.shadow.bootstrap import rebuild_shadow_from_graph
from src.shadow.connection import open_shadow_db
from src.shadow.errors import ShadowPageParseError
from src.shadow.health import ShadowHealthState, resolve_shadow_health
from src.shadow.meta import (
    META_INDEXED_PAGE_COUNT,
    META_LAST_SYNC_ERROR,
    META_QUARANTINED_PAGE_COUNT,
    META_SOURCE_PAGE_COUNT,
    get_meta,
)
from src.shadow.quarantine import quarantined_file_paths
from src.shadow.sync import sync_page_to_shadow

INVALID_BYTES = b"- caf\xff\xfe broken\n"
UTF16_BOM = "- utf16 page secretmarker\n".encode("utf-16")  # starts with FF FE
SECRET = "secretmarker"


@pytest.fixture
def graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "graph"
    (root / "pages").mkdir(parents=True)
    (root / "journals").mkdir(parents=True)
    monkeypatch.setenv("MATRYCA_SHADOW_DB_ENABLED", "true")
    monkeypatch.delenv("MATRYCA_SHADOW_QUARANTINE_ENABLED", raising=False)
    return root


def _valid_pages(root: Path, count: int = 5) -> None:
    for i in range(count):
        (root / "pages" / f"valid{i}.md").write_text(f"- valid block {i}\n", encoding="utf-8")


def _meta(root: Path, key: str) -> str | None:
    conn = open_shadow_db(root)
    try:
        return get_meta(conn, key)
    finally:
        conn.close()


def _quarantined(root: Path) -> list[str]:
    conn = open_shadow_db(root)
    try:
        return quarantined_file_paths(conn)
    finally:
        conn.close()


def _page_count(root: Path) -> int:
    conn = open_shadow_db(root)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0])
    finally:
        conn.close()


def _fts_hits(root: Path, term: str) -> int:
    conn = open_shadow_db(root)
    try:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM blocks_fts WHERE blocks_fts MATCH ?", (term,)
            ).fetchone()[0]
        )
    finally:
        conn.close()


def _digest(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_full_rebuild_quarantines_non_utf8_files(graph: Path) -> None:
    _valid_pages(graph)
    (graph / "pages" / "Broken.md").write_bytes(INVALID_BYTES)
    (graph / "pages" / "Utf16.md").write_bytes(UTF16_BOM)

    rebuild_shadow_from_graph(graph)

    assert resolve_shadow_health(graph) is ShadowHealthState.READY
    assert _page_count(graph) == 5
    assert _quarantined(graph) == ["pages/Broken.md", "pages/Utf16.md"]
    assert _meta(graph, META_SOURCE_PAGE_COUNT) == "7"
    assert _meta(graph, META_INDEXED_PAGE_COUNT) == "5"
    assert _meta(graph, META_QUARANTINED_PAGE_COUNT) == "2"
    assert not (_meta(graph, META_LAST_SYNC_ERROR) or "").strip()


def test_incremental_sync_quarantines_new_non_utf8_file(graph: Path) -> None:
    _valid_pages(graph)
    rebuild_shadow_from_graph(graph)
    assert resolve_shadow_health(graph) is ShadowHealthState.READY

    bad = graph / "pages" / "Late.md"
    bad.write_bytes(INVALID_BYTES)
    sync_page_to_shadow(graph, bad)

    assert resolve_shadow_health(graph) is not ShadowHealthState.ERROR
    assert _quarantined(graph) == ["pages/Late.md"]
    assert _page_count(graph) == 5


def test_overwriting_indexed_page_with_non_utf8_removes_stale_content(graph: Path) -> None:
    page = graph / "pages" / "Changing.md"
    page.write_text("- staleneedle content\n", encoding="utf-8")
    _valid_pages(graph, 2)
    rebuild_shadow_from_graph(graph)
    assert _fts_hits(graph, "staleneedle") == 1

    page.write_bytes(INVALID_BYTES)
    sync_page_to_shadow(graph, page)

    assert _fts_hits(graph, "staleneedle") == 0
    assert _quarantined(graph) == ["pages/Changing.md"]
    assert _page_count(graph) == 2


def test_rewriting_as_utf8_releases_page_from_quarantine(graph: Path) -> None:
    _valid_pages(graph, 2)
    page = graph / "pages" / "Fixed.md"
    page.write_bytes(INVALID_BYTES)
    rebuild_shadow_from_graph(graph)
    assert _quarantined(graph) == ["pages/Fixed.md"]

    page.write_text("- recoveredneedle\n", encoding="utf-8")
    sync_page_to_shadow(graph, page)

    assert _quarantined(graph) == []
    assert _page_count(graph) == 3
    assert _fts_hits(graph, "recoveredneedle") == 1


def test_deleting_quarantined_page_clears_quarantine(graph: Path) -> None:
    _valid_pages(graph, 2)
    page = graph / "pages" / "Gone.md"
    page.write_bytes(UTF16_BOM)
    rebuild_shadow_from_graph(graph)
    assert _quarantined(graph) == ["pages/Gone.md"]

    page.unlink()
    sync_page_to_shadow(graph, page)

    assert _quarantined(graph) == []
    assert _page_count(graph) == 2

    rebuild_shadow_from_graph(graph)
    assert _meta(graph, META_SOURCE_PAGE_COUNT) == "2"
    assert _meta(graph, META_QUARANTINED_PAGE_COUNT) == "0"
    assert resolve_shadow_health(graph) is ShadowHealthState.READY


def test_valid_utf8_bom_is_indexed_normally(graph: Path) -> None:
    _valid_pages(graph, 2)
    (graph / "pages" / "Bom.md").write_bytes(b"\xef\xbb\xbf- bomneedle\n")

    rebuild_shadow_from_graph(graph)

    assert resolve_shadow_health(graph) is ShadowHealthState.READY
    assert _quarantined(graph) == []
    assert _page_count(graph) == 3
    assert _fts_hits(graph, "bomneedle") == 1


def test_rebuild_never_writes_to_the_graph(graph: Path) -> None:
    """Read-only against Markdown: bytes of every source file are untouched."""
    _valid_pages(graph)
    (graph / "pages" / "Broken.md").write_bytes(INVALID_BYTES)
    (graph / "pages" / "Utf16.md").write_bytes(UTF16_BOM)
    before = _digest(graph)

    rebuild_shadow_from_graph(graph)
    sync_page_to_shadow(graph, graph / "pages" / "Broken.md")

    assert _digest(graph) == before
    assert (graph / "pages" / "Broken.md").read_bytes() == INVALID_BYTES


def test_disabled_quarantine_keeps_strict_failure(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With quarantine off the old strict behaviour holds: explicit failure, no conversion."""
    monkeypatch.setenv("MATRYCA_SHADOW_QUARANTINE_ENABLED", "false")
    _valid_pages(graph, 2)
    (graph / "pages" / "Broken.md").write_bytes(INVALID_BYTES)

    with pytest.raises(ShadowPageParseError) as excinfo:
        rebuild_shadow_from_graph(graph)

    assert "category=decode_error" in str(excinfo.value)
    assert resolve_shadow_health(graph) is ShadowHealthState.ERROR
    assert _quarantined(graph) == []
    assert _page_count(graph) == 0
    assert (graph / "pages" / "Broken.md").read_bytes() == INVALID_BYTES


def test_diagnostics_never_contain_page_content_or_bytes(graph: Path) -> None:
    _valid_pages(graph, 2)
    (graph / "pages" / "Utf16.md").write_bytes(UTF16_BOM)
    (graph / "pages" / "Broken.md").write_bytes(INVALID_BYTES)
    messages: list[str] = []
    sink = logger.add(lambda m: messages.append(str(m)), level="DEBUG")
    try:
        rebuild_shadow_from_graph(graph)
    finally:
        logger.remove(sink)

    joined = "\n".join(messages)
    assert "pages/Utf16.md" in joined
    assert "not valid UTF-8" in joined
    assert "at byte" in joined
    for forbidden in (SECRET, "caf", "broken", "\\xff", "\xff", "ÿ"):
        assert forbidden not in joined.replace("Broken.md", "")
    persisted = _meta(graph, META_LAST_SYNC_ERROR) or ""
    assert SECRET not in persisted
    assert str(graph) not in joined
