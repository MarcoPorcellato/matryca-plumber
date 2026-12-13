"""The AST cache excludes pages that are not valid UTF-8 instead of failing (GitHub #700).

A Markdown page that is not valid UTF-8 (invalid bytes, UTF-16 with a BOM) used to abort
``GraphAstCache.bootstrap`` and, with ``eager_graph=True``, daemon startup. The page is now
left out of the in-memory graph and reported without its content; the rest of the graph is
published. The UTF-8 contract stays strict and nothing is converted, replaced or re-encoded.
All graphs are synthetic.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from logseq_matryca_parser.graph import LogseqGraph
from loguru import logger
from src.daemon.config_layer import clear_identity_config_stores
from src.daemon.post_write_hooks import clear_post_write_hooks
from src.graph import ast_cache as ast_cache_module
from src.graph.ast_cache import GraphAstCache, GraphAstParseError, clear_graph_ast_cache
from src.graph.block_ref_lint import lint_block_refs_in_graph
from src.graph.bounded_ast_graph import BoundedGraphPageResult, BoundedGraphParseFailure
from src.graph.dashboard import build_dashboard_markdown, collect_dashboard_stats
from src.shadow.bootstrap import reset_shadow_bootstrap_checked_for_tests
from src.shadow.runtime_state import reset_shadow_runtime_state_for_tests
from src.utils.runtime_bootstrap import prepare_matryca_runtime

INVALID_BYTES = b"- caf\xe9 \xff\xfe secretmarker\n"
UTF16_BOM = "- hello secretmarker\n".encode("utf-16")  # starts with FF FE
SECRET = "secretmarker"


@pytest.fixture(autouse=True)
def _fresh_caches() -> Iterator[None]:
    """Fresh AST caches, and no runtime state (write hooks, Shadow flags) left to later tests."""
    clear_graph_ast_cache()
    reset_shadow_runtime_state_for_tests()
    reset_shadow_bootstrap_checked_for_tests()
    yield
    clear_post_write_hooks()
    clear_identity_config_stores()
    reset_shadow_runtime_state_for_tests()
    reset_shadow_bootstrap_checked_for_tests()
    clear_graph_ast_cache()


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    root = tmp_path / "graph"
    (root / "pages").mkdir(parents=True)
    (root / "journals").mkdir(parents=True)
    for i in range(5):
        (root / "pages" / f"valid{i}.md").write_text(f"- valid block {i}\n", encoding="utf-8")
    return root


def _with_broken(root: Path) -> None:
    (root / "pages" / "broken.md").write_bytes(INVALID_BYTES)
    (root / "pages" / "utf16.md").write_bytes(UTF16_BOM)


def _page_names(graph: LogseqGraph) -> set[str]:
    return {Path(page.source_path or "").name for page in graph.iter_canonical_pages()}


def test_bootstrap_skips_invalid_bytes_and_utf16_pages(graph: Path) -> None:
    _with_broken(graph)
    cache = GraphAstCache(graph)

    built = cache.bootstrap()

    assert _page_names(built) == {f"valid{i}.md" for i in range(5)}
    excluded = cache.excluded_pages()
    assert [item.path for item in excluded] == ["pages/broken.md", "pages/utf16.md"]
    assert all(item.codec == "utf-8" and item.offset >= 0 and item.reason for item in excluded)


def test_bootstrap_includes_valid_utf8_bom_page(graph: Path) -> None:
    (graph / "pages" / "bom.md").write_bytes(b"\xef\xbb\xbf- bom block\n")
    cache = GraphAstCache(graph)

    assert "bom.md" in _page_names(cache.bootstrap())
    assert cache.excluded_pages() == []


def test_valid_page_turning_non_utf8_leaves_no_stale_ast(graph: Path) -> None:
    page = graph / "pages" / "valid0.md"
    page.write_text("- staleneedle block\n", encoding="utf-8")
    cache = GraphAstCache(graph)
    before = cache.bootstrap()
    assert "valid0.md" in _page_names(before)

    page.write_bytes(INVALID_BYTES)
    cache.apply_file_event(page, "modified")

    after = cache.get_graph()
    assert "valid0.md" not in _page_names(after)
    assert not [n for n in after.query().execute() if "staleneedle" in (n.content or "")]
    assert [item.path for item in cache.excluded_pages()] == ["pages/valid0.md"]
    assert len(after.pages) == 4
    # The previously published graph object is not mutated (copy-on-write publication).
    assert "valid0.md" in _page_names(before)


def test_resaving_as_utf8_recovers_the_page(graph: Path) -> None:
    _with_broken(graph)
    cache = GraphAstCache(graph)
    cache.bootstrap()
    broken = graph / "pages" / "broken.md"

    broken.write_text("- fixed block\n", encoding="utf-8")
    cache.apply_file_event(broken, "modified")

    assert "broken.md" in _page_names(cache.get_graph())
    assert [item.path for item in cache.excluded_pages()] == ["pages/utf16.md"]


def test_deleting_an_excluded_page_clears_the_exclusion(graph: Path) -> None:
    _with_broken(graph)
    cache = GraphAstCache(graph)
    cache.bootstrap()
    broken = graph / "pages" / "broken.md"

    broken.unlink()
    cache.apply_file_event(broken, "deleted")

    assert [item.path for item in cache.excluded_pages()] == ["pages/utf16.md"]


def test_excluded_page_that_stays_broken_keeps_one_exclusion(graph: Path) -> None:
    _with_broken(graph)
    cache = GraphAstCache(graph)
    cache.bootstrap()
    broken = graph / "pages" / "broken.md"

    cache.apply_file_event(broken, "modified")
    cache.apply_file_event(broken, "modified")

    assert len(cache.excluded_pages()) == 2
    assert len(cache.get_graph().pages) == 5


def test_other_parse_failures_still_abort_bootstrap(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = BoundedGraphParseFailure(
        content_hash="h", byte_count=1, line_count=1, timed_out=True, elapsed_s=0.1, error="timeout"
    )
    monkeypatch.setattr(
        ast_cache_module,
        "parse_graph_page_bounded",
        lambda *_a, **_k: BoundedGraphPageResult(failure=failure),
    )

    with pytest.raises(GraphAstParseError):
        GraphAstCache(graph).bootstrap()


def test_runtime_with_eager_graph_survives_non_utf8_page(
    graph: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_broken(graph)
    monkeypatch.setenv("MATRYCA_PLUMBER_LOG_PATH", str(tmp_path / "ops.jsonl"))
    monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(tmp_path / "daemon.log"))
    monkeypatch.setenv("MATRYCA_L1_PATH", str(tmp_path / "l1"))

    prepare_matryca_runtime(graph_root=graph, eager_graph=True)

    from src.daemon.ast_cache import get_graph_ast_cache

    cache = get_graph_ast_cache(graph)
    valid = {f"valid{i}.md" for i in range(5)}
    assert valid <= _page_names(cache.get_graph())
    assert {"broken.md", "utf16.md"}.isdisjoint(_page_names(cache.get_graph()))
    assert len(cache.excluded_pages()) == 2


def test_diagnostics_never_contain_page_content_or_bytes(graph: Path) -> None:
    _with_broken(graph)
    messages: list[str] = []
    sink = logger.add(lambda m: messages.append(str(m)), level="DEBUG")
    try:
        cache = GraphAstCache(graph)
        cache.bootstrap()
        cache.apply_file_event(graph / "pages" / "broken.md", "modified")
    finally:
        logger.remove(sink)

    joined = "\n".join(messages)
    assert "pages/broken.md" in joined
    assert "not valid UTF-8" in joined
    assert "at byte" in joined
    for forbidden in (SECRET, "caf", "\xe9", "\xff", "ÿ", "\\xff", str(graph)):
        assert forbidden not in joined
    # One warning per distinct finding: the unchanged re-event does not repeat it.
    assert joined.count("AST cache excluded pages/broken.md") == 1


def test_non_utf8_page_bytes_unchanged_after_bootstrap(graph: Path) -> None:
    _with_broken(graph)
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (graph / "pages").glob("*.md")
    }
    cache = GraphAstCache(graph)
    cache.bootstrap()
    cache.apply_file_event(graph / "pages" / "utf16.md", "modified")
    after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (graph / "pages").glob("*.md")
    }
    assert before == after
    assert (graph / "pages" / "broken.md").read_bytes() == INVALID_BYTES


def test_block_ref_lint_reports_partial_coverage(graph: Path) -> None:
    _with_broken(graph)
    result = lint_block_refs_in_graph(graph)
    report = result.format_report()

    assert "PARTIAL COVERAGE" in report
    assert "pages/broken.md" in report and "pages/utf16.md" in report
    assert SECRET not in report


def test_block_ref_lint_has_no_warning_on_a_complete_graph(graph: Path) -> None:
    assert "PARTIAL COVERAGE" not in lint_block_refs_in_graph(graph).format_report()


def test_dashboard_reports_excluded_pages(graph: Path) -> None:
    _with_broken(graph)
    stats = collect_dashboard_stats(graph)
    markdown = build_dashboard_markdown(graph)

    assert stats.excluded_non_utf8_pages == 2
    assert "PARTIAL COVERAGE" in markdown
    assert SECRET not in markdown


def test_dashboard_is_unchanged_on_a_complete_graph(graph: Path) -> None:
    assert collect_dashboard_stats(graph).excluded_non_utf8_pages == 0
    assert "PARTIAL COVERAGE" not in build_dashboard_markdown(graph)
