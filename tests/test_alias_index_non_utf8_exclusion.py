"""The alias index excludes pages that are not valid UTF-8 instead of failing (GitHub #701).

``build_alias_index`` and ``index_aliases_from_file`` caught only ``OSError`` so a page that
is not valid UTF-8 aborted the whole index and every consumer. The page is now left out and
reported without its content; aliases of the remaining pages resolve. The UTF-8 contract is
unchanged: no replacement, no guessing, no conversion. All graphs are synthetic.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from loguru import logger
from src.graph.alias_index import (
    AliasIndex,
    build_alias_index,
    index_aliases_from_file,
    purge_stale_alias_entries,
)
from src.graph.generational_cache import (
    cached_build_alias_index,
    clear_generational_caches,
    gc_generational_alias_cache,
    patch_generational_caches_for_paths,
)

INVALID_BYTES = b"alias:: ba\n\n- caf\xe9 \xff\xfe secretmarker\n"
UTF16_BOM = "alias:: bu\n\n- hello secretmarker\n".encode("utf-16")
SECRET = "secretmarker"


@pytest.fixture(autouse=True)
def _fresh_caches() -> None:
    clear_generational_caches()


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    root = (tmp_path / "graph").resolve()
    (root / "pages").mkdir(parents=True)
    (root / "journals").mkdir(parents=True)
    for i in range(5):
        (root / "pages" / f"valid{i}.md").write_text(
            f"alias:: va{i}\n\n- block {i}\n", encoding="utf-8"
        )
    return root


def _with_broken(root: Path) -> None:
    (root / "pages" / "broken.md").write_bytes(INVALID_BYTES)
    (root / "pages" / "utf16.md").write_bytes(UTF16_BOM)


VALID_ALIASES = {f"va{i}" for i in range(5)}


def test_build_skips_invalid_bytes_and_utf16_pages(graph: Path) -> None:
    _with_broken(graph)

    idx = build_alias_index(graph)

    assert set(idx.alias_to_page) == VALID_ALIASES
    assert {"broken", "utf16"}.isdisjoint(idx.page_to_relpath)
    assert sorted(item.path for item in idx.excluded_pages.values()) == [
        "pages/broken.md",
        "pages/utf16.md",
    ]
    assert all(item.codec == "utf-8" and item.offset >= 0 for item in idx.excluded_pages.values())


def test_build_includes_valid_utf8_bom_page(graph: Path) -> None:
    (graph / "pages" / "bom.md").write_bytes(b"\xef\xbb\xbfalias:: bomalias\n\n- x\n")

    idx = build_alias_index(graph)

    assert idx.alias_to_page.get("bomalias") == "bom"
    assert idx.excluded_pages == {}


def test_notes_and_logs_never_contain_content_or_bytes(graph: Path) -> None:
    _with_broken(graph)
    messages: list[str] = []
    sink = logger.add(lambda m: messages.append(str(m)), level="DEBUG")
    try:
        idx = build_alias_index(graph)
        build_alias_index(graph)
    finally:
        logger.remove(sink)

    haystack = "\n".join([*messages, *idx.collision_notes])
    assert "pages/broken.md" in haystack
    assert "not valid UTF-8" in haystack
    for forbidden in (SECRET, "caf", "\xe9", "\xff", "ÿ", "\\xff", str(graph)):
        assert forbidden not in haystack
    # Same finding is warned about once, not on every rebuild.
    assert "\n".join(messages).count("Alias index excluded pages/broken.md") == 1


def test_incremental_call_skips_a_non_utf8_page_and_leaves_the_rest(graph: Path) -> None:
    idx = build_alias_index(graph)
    snapshot = dict(idx.alias_to_page)
    broken = graph / "pages" / "broken.md"
    broken.write_bytes(INVALID_BYTES)

    index_aliases_from_file(idx, graph, broken)  # does not raise

    assert idx.alias_to_page == snapshot
    assert "broken" in idx.excluded_pages


def test_incremental_call_on_empty_index_does_not_raise(graph: Path) -> None:
    _with_broken(graph)
    idx = AliasIndex(graph_root=str(graph))

    index_aliases_from_file(idx, graph, graph / "pages" / "broken.md")

    assert idx.alias_to_page == {}


def test_valid_page_turning_non_utf8_loses_its_aliases(graph: Path) -> None:
    idx = build_alias_index(graph)
    assert idx.alias_to_page["va0"] == "valid0"
    page = graph / "pages" / "valid0.md"
    page.write_bytes(INVALID_BYTES)

    index_aliases_from_file(idx, graph, page)

    assert "va0" not in idx.alias_to_page
    assert "valid0" not in idx.page_to_aliases
    assert "valid0" not in idx.page_to_relpath
    assert "valid0" in idx.excluded_pages
    assert set(idx.alias_to_page) == VALID_ALIASES - {"va0"}


def test_cached_build_survives_and_incremental_patch_drops_stale_aliases(graph: Path) -> None:
    _with_broken(graph)
    idx = cached_build_alias_index(graph)
    assert set(idx.alias_to_page) == VALID_ALIASES
    assert cached_build_alias_index(graph) is idx

    page = graph / "pages" / "valid1.md"
    page.write_bytes(INVALID_BYTES)
    assert patch_generational_caches_for_paths(graph, [page]) is True

    patched = cached_build_alias_index(graph)
    assert "va1" not in patched.alias_to_page
    assert "valid1" in patched.excluded_pages


def test_resaving_as_utf8_brings_the_aliases_back(graph: Path) -> None:
    _with_broken(graph)
    idx = cached_build_alias_index(graph)
    assert "ba" not in idx.alias_to_page
    broken = graph / "pages" / "broken.md"

    broken.write_text("alias:: ba\n\n- fixed\n", encoding="utf-8")
    patch_generational_caches_for_paths(graph, [broken])

    fresh = cached_build_alias_index(graph)
    assert fresh.alias_to_page["ba"] == "broken"
    assert "broken" not in fresh.excluded_pages
    assert fresh.resolve("ba").matched is True


def test_rebuild_after_resave_also_recovers(graph: Path) -> None:
    _with_broken(graph)
    assert cached_build_alias_index(graph).alias_to_page.get("ba") is None
    (graph / "pages" / "broken.md").write_text("alias:: ba\n\n- fixed\n", encoding="utf-8")

    assert cached_build_alias_index(graph).alias_to_page.get("ba") == "broken"


def test_deleting_an_excluded_page_clears_the_exclusion(graph: Path) -> None:
    _with_broken(graph)
    idx = cached_build_alias_index(graph)
    assert "broken" in idx.excluded_pages
    (graph / "pages" / "broken.md").unlink()

    gc_generational_alias_cache(graph)

    assert "broken" not in cached_build_alias_index(graph).excluded_pages


def test_purge_stale_entries_drops_exclusions_for_missing_pages(graph: Path) -> None:
    _with_broken(graph)
    idx = build_alias_index(graph)

    purge_stale_alias_entries(idx, {"valid0", "valid1", "valid2", "valid3", "valid4", "utf16"})

    assert set(idx.excluded_pages) == {"utf16"}


def test_aliases_of_excluded_pages_do_not_resolve_but_valid_ones_do(graph: Path) -> None:
    _with_broken(graph)
    idx = build_alias_index(graph)

    assert idx.resolve("va3").matched is True
    assert idx.resolve("va3").canonical_page_title == "valid3"
    for alias in ("ba", "bu"):
        assert idx.resolve(alias).matched is False


def test_resolve_marks_partial_coverage_and_protects_excluded_titles(graph: Path) -> None:
    _with_broken(graph)
    idx = build_alias_index(graph)

    unknown = idx.resolve("brand new entity")
    assert unknown.excluded_non_utf8_pages == 2
    assert any("PARTIAL COVERAGE" in note for note in unknown.collisions)
    assert unknown.as_dict()["excluded_non_utf8_pages"] == 2

    existing_but_unreadable = idx.resolve("broken")
    assert existing_but_unreadable.matched is False
    assert existing_but_unreadable.safe_to_create_new_page is False
    assert SECRET not in str(existing_but_unreadable.as_dict())


def test_complete_index_has_no_coverage_warning(graph: Path) -> None:
    result = build_alias_index(graph).resolve("brand new entity")

    assert result.excluded_non_utf8_pages == 0
    assert result.collisions == []
    assert result.safe_to_create_new_page is True


def test_non_utf8_page_bytes_unchanged_after_alias_build(graph: Path) -> None:
    _with_broken(graph)
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (graph / "pages").glob("*.md")
    }

    build_alias_index(graph)
    cached_build_alias_index(graph)
    index_aliases_from_file(AliasIndex(graph_root=str(graph)), graph, graph / "pages" / "broken.md")

    after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (graph / "pages").glob("*.md")
    }
    assert before == after
