"""Write-path protection for Markdown pages that are not valid UTF-8 (GitHub #703).

Several daemon and mutation paths read pages with ``errors="replace"`` and wrote the result
back, silently replacing the original bytes with U+FFFD. These tests pin the contract:

* the atomic write primitive refuses to replace an existing ``*.md`` whose bytes are not strict
  UTF-8 (independent of ``validate_block_refs``), at write time (TOCTOU) as well;
* every mutation path reads strictly, so a rejected mutation changes no byte, creates or
  overwrites no ``.bak``, touches no linked page, creates no derived page and reports no success;
* the daemon queue records such pages as ``skipped`` (never ``processed``), sends no lossy text
  to the LLM, the catalog or the Master Index, and picks the page up again once re-saved as UTF-8.

All graphs are synthetic. No conversion, no guessing, no Shadow schema change.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from src.agent.daemon_llm_cycle import (
    process_llm_cycle_file,
    try_fast_track_cycle_file,
)
from src.agent.daemon_page_queue import compute_scan_metrics, list_pending_files
from src.agent.daemon_semantic_write import (
    SemanticIndexResult,
    append_semantic_index,
    append_structural_lint_warning,
    apply_semantic_page_result,
)
from src.agent.daemon_state import DaemonState, _daemon_file_key
from src.agent.l1_memory import read_l1_memory_text
from src.agent.plumber_config import PlumberLintConfig
from src.agent.plumber_llm import MarpaClassificationResult
from src.agent.plumber_modules.auto_split import run_auto_split
from src.agent.plumber_modules.backlink_backpropagator import (
    BacklinkCorrection,
    run_backlink_backpropagator,
)
from src.agent.plumber_modules.marpa_framework import run_marpa_framework
from src.agent.plumber_modules.property_hygiene import run_property_hygiene
from src.graph import bootstrap_harvest as bh
from src.graph.backlink_index import load_incoming_backlinks
from src.graph.bootstrap_harvest import run_bootstrap_harvest
from src.graph.cognitive_llm import BootstrapSummaryResult
from src.graph.decode_exclusions import NonUtf8PageError
from src.graph.generational_cache import clear_generational_caches
from src.graph.journal_task_scan import (
    append_journal_markdown_section,
    scan_journal_tasks,
    upsert_matryca_activity_block,
)
from src.graph.link_verification import (
    flag_block_hygiene_property,
    register_page_links_from_path,
    run_link_verification_cycle,
)
from src.graph.markdown_blocks import (
    atomic_write_bytes,
    atomic_write_bytes_if_unchanged,
    occ_snapshot,
)
from src.graph.master_catalog import entry_from_page_path, master_index_page_path
from src.graph.path_sandbox import read_graph_page_text_for_write
from src.graph.tag_unify import lint_unify_logseq_tags

journal_read_strict = read_graph_page_text_for_write
U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"
U3 = "33333333-3333-4333-8333-333333333333"
TODAY = date.today()
JOURNAL_REL = f"journals/{TODAY.strftime('%Y_%m_%d')}.md"
FFFD = "�"

PAGE_TEXT = (
    "- Intro caffé #Project #project [[Alpha]]\n"
    f"  id:: {U1}\n"
    "- Asset ![x](../assets/missing.png)\n"
    f"  id:: {U2}\n"
)

BAD_KINDS = ("latin1", "invalid_utf8", "utf16_bom")
GOOD_KINDS = ("utf8", "utf8_bom", "unicode")


def encode_page(kind: str, text: str = PAGE_TEXT) -> bytes:
    if kind == "latin1":
        return text.encode("latin-1")
    if kind == "invalid_utf8":
        return text.replace("é", "e").encode("utf-8") + b"- tail \xc3\x28 \xff\n"
    if kind == "utf16_bom":
        return text.encode("utf-16")
    if kind == "utf8":
        return text.encode("utf-8")
    if kind == "utf8_bom":
        return b"\xef\xbb\xbf" + text.encode("utf-8")
    if kind == "unicode":
        return (text + "- emoji 🚀 CJK 日本語 accenti àèìòù\n").encode("utf-8")
    raise AssertionError(kind)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(root: Path) -> dict[str, str]:
    """Digest of every file, ignoring the empty advisory lock files Plumber leaves behind."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.name.endswith((".matryca.lock", ".flock"))
    }


def user_tree(root: Path) -> dict[str, str]:
    """``tree`` without Plumber's own bookkeeping files (caches, registries)."""
    return {k: v for k, v in tree(root).items() if not k.rsplit("/", 1)[-1].startswith(".matryca")}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    for key in list(os.environ):
        if key.startswith("MATRYCA_"):
            monkeypatch.delenv(key)
    clear_generational_caches()


@pytest.fixture
def graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = (tmp_path / "graph").resolve()
    (root / "pages").mkdir(parents=True)
    (root / "journals").mkdir()
    (root / "logseq").mkdir()
    (root / "logseq" / "config.edn").write_text("{}\n", encoding="utf-8")
    for i, title in enumerate(("Alpha", "Beta", "Gamma")):
        (root / "pages" / f"{title}.md").write_text(
            f"- {title} page text #Project [[Beta]]\n"
            f"  id:: aaaaaaaa-0000-4000-8000-00000000000{i}\n",
            encoding="utf-8",
        )
    (root / JOURNAL_REL).write_text("- valid journal line\n", encoding="utf-8")
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(root))
    return root


def put_page(root: Path, kind: str, text: str = PAGE_TEXT, name: str = "Broken Page") -> Path:
    path = root / "pages" / f"{name}.md"
    path.write_bytes(encode_page(kind, text))
    return path


def put_journal(root: Path, kind: str, text: str = "- TODO task caffé\n") -> Path:
    path = root / JOURNAL_REL
    path.write_bytes(encode_page(kind, text))
    return path


# --------------------------------------------------------------------------------------------
# Central guard: atomic write primitive
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BAD_KINDS)
@pytest.mark.parametrize("validate", [True, False])
def test_atomic_write_refuses_to_replace_non_utf8_markdown(
    graph: Path, kind: str, validate: bool
) -> None:
    path = put_page(graph, kind)
    before = tree(graph)
    with pytest.raises(NonUtf8PageError) as info:
        atomic_write_bytes(path, b"- replaced\n", graph_root=graph, validate_block_refs=validate)
    assert info.value.exclusion.codec == "utf-8"
    assert str(path.name) in str(info.value)
    assert tree(graph) == before, "no byte changed, no temp file or backup left behind"


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_atomic_write_if_unchanged_refuses_too(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    baseline = occ_snapshot(path)
    assert baseline is not None
    before = tree(graph)
    with pytest.raises(NonUtf8PageError):
        atomic_write_bytes_if_unchanged(
            path, b"- replaced\n", graph_root=graph, baseline_mtime=baseline
        )
    assert tree(graph) == before


@pytest.mark.parametrize("kind", GOOD_KINDS)
def test_atomic_write_still_replaces_valid_utf8(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    atomic_write_bytes(path, "- nuovo é 🚀\n".encode(), graph_root=graph)
    assert path.read_bytes() == "- nuovo é 🚀\n".encode()


def test_atomic_write_exemptions(graph: Path) -> None:
    # New Markdown file, binary asset, database file and non-Markdown text: never blocked.
    new_page = graph / "pages" / "Fresh.md"
    atomic_write_bytes(new_page, b"- fresh\n", graph_root=graph)
    assert new_page.read_bytes() == b"- fresh\n"
    for name in ("asset.png", "store.db", "notes.txt", "page.md.bak"):
        target = graph / "assets" / name if name == "asset.png" else graph / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(b"\xff\xfe\x00 binary \xe9")
        atomic_write_bytes(target, b"\x89PNG\r\n\xff", graph_root=graph)
        assert target.read_bytes() == b"\x89PNG\r\n\xff"


def test_guard_runs_at_write_time_toctou(graph: Path) -> None:
    """A page valid when read that turns non-UTF-8 before the write is not overwritten."""
    path = put_page(graph, "utf8")
    text = read_graph_page_text_for_write(path, graph)
    assert "caffé" in text
    path.write_bytes(encode_page("latin1"))  # saved by another program in between
    latin1_sha = sha(path)
    with pytest.raises(NonUtf8PageError):
        atomic_write_bytes(path, (text + "- more\n").encode(), graph_root=graph)
    assert sha(path) == latin1_sha
    assert not list(graph.rglob("*.tmp"))


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_strict_read_helper_raises_typed_content_free_error(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    with pytest.raises(NonUtf8PageError) as info:
        read_graph_page_text_for_write(path, graph)
    message = str(info.value)
    assert "Broken Page.md" in message and "at byte" in message
    assert FFFD not in message and "caff" not in message


def test_strict_read_preserves_bom_roundtrip(graph: Path) -> None:
    path = put_page(graph, "utf8_bom")
    text = read_graph_page_text_for_write(path, graph)
    atomic_write_bytes(path, text.encode("utf-8"), graph_root=graph)
    assert path.read_bytes() == encode_page("utf8_bom")


# --------------------------------------------------------------------------------------------
# Daemon semantic write paths (default on)
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_structural_lint_warning_refused(graph: Path, kind: str) -> None:
    path = put_page(graph, kind, PAGE_TEXT + "- bad ref ((zzz))\n")
    before = tree(graph)
    with pytest.raises(NonUtf8PageError):
        append_structural_lint_warning(graph, path, ["zzz"])
    assert tree(graph) == before


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_apply_semantic_page_result_and_append_index_refused(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    before = tree(graph)
    result = SemanticIndexResult(summary="synthetic summary", suggested_tags=["x"])
    with pytest.raises(NonUtf8PageError):
        apply_semantic_page_result(graph, path, "Broken Page", result)
    with pytest.raises(NonUtf8PageError):
        append_semantic_index(graph, path, result)
    assert tree(graph) == before


@pytest.mark.parametrize("kind", GOOD_KINDS)
def test_apply_semantic_page_result_positive_controls(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    original = path.read_bytes()
    result = SemanticIndexResult(summary="synthetic summary", suggested_tags=["x"])
    outcome = apply_semantic_page_result(graph, path, "Broken Page", result)
    assert not outcome.write_aborted
    written = path.read_bytes()
    assert written.startswith(original.rstrip(b"\n"))
    assert b"Matryca Semantic Index" in written and b"synthetic summary" in written
    assert FFFD.encode() not in written
    written.decode("utf-8")


def _host(graph: Path) -> MagicMock:
    host = MagicMock()
    host.graph_root = graph
    host.bootstrap_complete = False
    host.token_logger.session_prompt_tokens = 0
    host.token_logger.session_completion_tokens = 0
    return host


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_fast_track_settles_non_utf8_page_as_skipped(graph: Path, kind: str) -> None:
    path = put_page(graph, kind, PAGE_TEXT + "- bad ref ((zzz))\n")
    before = tree(graph)
    state = DaemonState()
    host = SimpleNamespace(
        graph_root=graph,
        bootstrap_complete=False,
        token_logger=SimpleNamespace(log_structural_lint_warning=lambda **kw: None),
    )
    assert try_fast_track_cycle_file(host, path, state) is True
    rec = state.files[_daemon_file_key(graph, path)]
    assert rec.status == "skipped"
    assert rec.error is not None and "not valid UTF-8" in rec.error
    assert tree(graph) == before, "quarantine annotation must not rewrite the page"


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_llm_cycle_never_sends_lossy_text_and_records_skipped(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    before = tree(graph)
    host = _host(graph)
    seen: list[str] = []

    def index_page(
        title: str, content: str, **kw: object
    ) -> tuple[SemanticIndexResult, dict[str, int]]:
        seen.append(content)
        return SemanticIndexResult(summary="s"), {"prompt_tokens": 1, "completion_tokens": 1}

    host.llm_client.index_page = index_page
    state = DaemonState()
    called = process_llm_cycle_file(
        host, path, state, PlumberLintConfig(), reset_history_after=False
    )
    assert called is False and seen == []
    assert state.files[_daemon_file_key(graph, path)].status == "skipped"
    assert not any(r.status == "processed" for r in state.files.values())
    assert tree(graph) == before


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_journal_settle_records_skipped(graph: Path, kind: str) -> None:
    path = put_journal(graph, kind)
    before = tree(graph)
    state = DaemonState()
    process_llm_cycle_file(
        _host(graph), path, state, PlumberLintConfig(), reset_history_after=False
    )
    assert state.files[_daemon_file_key(graph, path)].status == "skipped"
    assert tree(graph) == before


@pytest.mark.parametrize("phase2", [False, True])
@pytest.mark.parametrize("kind", BAD_KINDS)
def test_queue_excludes_non_utf8_and_recovers_after_utf8_resave(
    graph: Path, kind: str, phase2: bool
) -> None:
    path = put_page(graph, kind)
    before = tree(graph)
    state = DaemonState()
    pending = list_pending_files(graph, state, bootstrap_complete=phase2)
    assert path not in pending
    assert {p.name for p in pending} >= {"Alpha.md", "Beta.md", "Gamma.md"}
    key = _daemon_file_key(graph, path)
    assert state.files[key].status == "skipped"
    metrics = compute_scan_metrics(graph, state)
    assert metrics.processed == 0 and metrics.pending == metrics.total - 1
    assert tree(graph) == before

    # Operator re-saves the page as UTF-8: it is pending again and processed normally.
    path.write_bytes(encode_page("utf8"))
    import os

    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 5))
    assert path in list_pending_files(graph, state, bootstrap_complete=phase2)
    host = _host(graph)
    host.llm_client.index_page = lambda title, content, **kw: (
        SemanticIndexResult(summary="recovered summary"),
        {"prompt_tokens": 1, "completion_tokens": 1},
    )
    process_llm_cycle_file(host, path, state, PlumberLintConfig(), reset_history_after=False)
    assert state.files[key].status == "processed"
    assert b"recovered summary" in path.read_bytes()
    assert not list(graph.rglob("*.bak"))


# --------------------------------------------------------------------------------------------
# Backpropagation, journals, tags, link hygiene, plumber modules
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_backprop_skips_non_utf8_target_and_updates_valid_one(graph: Path, kind: str) -> None:
    bad = put_page(graph, kind, PAGE_TEXT, name="Latin Target")
    good = graph / "pages" / "Good Target.md"
    good.write_text("- good target\n", encoding="utf-8")
    bad_sha = sha(bad)
    corr = BacklinkCorrection(
        block_uuid=U1,
        original_text="x",
        corrected_text="x [[Latin Target]] [[Good Target]]",
        lint_type="auto_wikilink",
        reason="r",
    )
    outcome = run_backlink_backpropagator(
        graph, graph / "pages" / "Alpha.md", "Alpha", [corr], [f"auto_wikilink:{U1}:x"]
    )
    assert sha(bad) == bad_sha
    assert outcome.pages_modified == ["Good Target"]
    assert any(d.startswith("backprop-skipped-non-utf8:") for d in outcome.details)
    assert "Alpha" in good.read_text(encoding="utf-8")


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("kind", BAD_KINDS)
def test_journal_mutations_refuse_with_clear_error_and_keep_existing_bak(
    graph: Path, kind: str, dry_run: bool
) -> None:
    journal = put_journal(graph, kind)
    bak = journal.with_suffix(".md.bak")
    bak.write_bytes(b"- precious original\n")
    before = tree(graph)
    for result in (
        append_journal_markdown_section(graph, "- appended", as_of=TODAY, dry_run=dry_run),
        upsert_matryca_activity_block(graph, "- Matryca Activity: x", as_of=TODAY, dry_run=dry_run),
    ):
        assert result["ok"] is False
        assert result["code"] == "non_utf8_page"
        assert "not valid UTF-8" in str(result["hint"])
        assert FFFD not in json.dumps(result, ensure_ascii=False)
    assert tree(graph) == before
    assert bak.read_bytes() == b"- precious original\n"


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_mcp_append_journal_refuses_without_side_effects(graph: Path, kind: str) -> None:
    from src.agent.dispatch_mutate_handlers import dispatch_mutate_target

    put_journal(graph, kind)
    before = tree(graph)
    result = asyncio.run(
        dispatch_mutate_target(
            "append_journal", "", json.dumps({"markdown_body": "- appended", "dry_run": False})
        )
    )
    assert result["ok"] is False and result["code"] == "non_utf8_page"
    assert "write refused" in str(result["hint"])
    assert "backup was touched" not in str(result["hint"])
    assert tree(graph) == before


def test_mcp_append_journal_refusal_after_backup(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.agent.dispatch_mutate_handlers import dispatch_mutate_target
    from src.graph.markdown_blocks import backup_existing_page

    journal = graph / JOURNAL_REL
    original = journal.read_bytes()
    bak = journal.with_suffix(".md.bak")
    bak.write_bytes(b"- older backup\n")
    external = encode_page("invalid_utf8")

    def backup_then_swap(path: Path) -> Path:
        saved = backup_existing_page(path)
        path.write_bytes(external)
        return saved

    monkeypatch.setattr("src.graph.journal_task_scan.backup_existing_page", backup_then_swap)
    result = asyncio.run(
        dispatch_mutate_target(
            "append_journal", "", json.dumps({"markdown_body": "- appended", "dry_run": False})
        )
    )
    assert result["ok"] is False and result["code"] == "non_utf8_page"
    assert journal.read_bytes() == external
    assert bak.read_bytes() == original
    hint = str(result["hint"])
    assert "write refused" in hint and "UTF-8" in hint
    assert "Nothing was written" not in hint and "no backup was touched" not in hint


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_journal_toctou_does_not_touch_backup_or_page(
    graph: Path, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = graph / JOURNAL_REL
    bak = journal.with_suffix(".md.bak")
    bak.write_bytes(b"- precious original\n")
    real_read = journal_read_strict

    def read_then_swap(path: Path, root: Path) -> str:
        text = real_read(path, root)
        Path(path).write_bytes(encode_page(kind))  # becomes non-UTF-8 after the read
        return text

    monkeypatch.setattr(
        "src.graph.journal_task_scan.read_graph_page_text_for_write", read_then_swap
    )
    result = append_journal_markdown_section(graph, "- appended", as_of=TODAY, dry_run=False)
    assert result["ok"] is False and result["code"] == "non_utf8_page"
    assert journal.read_bytes() == encode_page(kind)
    assert bak.read_bytes() == b"- precious original\n"
    assert not list(graph.rglob("*.tmp"))


@pytest.mark.parametrize("kind", GOOD_KINDS)
def test_journal_positive_controls(graph: Path, kind: str) -> None:
    journal = put_journal(graph, kind, "- caffé 🚀 日本語\n")
    result = append_journal_markdown_section(graph, "- appended", as_of=TODAY, dry_run=False)
    assert result["ok"] is True and result["code"] == "applied"
    data = journal.read_bytes()
    assert data.decode("utf-8")  # valid
    assert b"- appended" in data and FFFD.encode() not in data
    if kind == "utf8_bom":
        assert data.startswith(b"\xef\xbb\xbf")
    assert journal.with_suffix(".md.bak").read_bytes() == encode_page(kind, "- caffé 🚀 日本語\n")


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_scan_journal_tasks_reports_skip_without_lossy_headlines(graph: Path, kind: str) -> None:
    put_journal(graph, kind)
    report = scan_journal_tasks(graph, days=1, as_of=TODAY)
    assert report.items == []
    assert any("not valid UTF-8" in note for note in report.notes)


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_tag_unify_apply_leaves_non_utf8_page_and_bak_alone(graph: Path, kind: str) -> None:
    bad = put_page(graph, kind, PAGE_TEXT + "- more #Tagx #tagx\n")
    bad_bak = bad.with_suffix(".md.bak")
    bad_bak.write_bytes(b"- precious original\n")
    (graph / "pages" / "Tags A.md").write_text("- #Tagx one\n", encoding="utf-8")
    (graph / "pages" / "Tags B.md").write_text("- #tagx two #tagx\n", encoding="utf-8")
    bad_sha = sha(bad)
    result = lint_unify_logseq_tags(graph, dry_run=False)
    assert sha(bad) == bad_sha
    assert bad_bak.read_bytes() == b"- precious original\n"
    assert result.total_replacements >= 1, "valid pages are still unified"
    assert "#Tagx" not in (graph / "pages" / "Tags A.md").read_text(encoding="utf-8") or (
        "#tagx" not in (graph / "pages" / "Tags B.md").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_link_hygiene_and_registry_ignore_non_utf8_page(graph: Path, kind: str) -> None:
    put_page(graph, kind)
    before = user_tree(graph)
    assert flag_block_hygiene_property(graph, "pages/Broken Page.md", U2, "missing-asset") is False
    assert register_page_links_from_path(graph, graph / "pages" / "Broken Page.md") == 0
    run_link_verification_cycle(graph)
    run_link_verification_cycle(graph)
    assert user_tree(graph) == before


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_plumber_modules_refuse_non_utf8_page(graph: Path, kind: str) -> None:
    path = put_page(graph, kind, PAGE_TEXT + f"- Big block\n  id:: {U3}\n" + "  - c\n" * 6)
    lossy = path.read_bytes().decode("utf-8", errors="replace")
    before = tree(graph)
    try:  # UTF-16 text has no recognisable tags, so the module may legitimately do nothing
        run_property_hygiene(
            graph, path, "Broken Page", lossy, llm=object(), rules_path=None, infer_missing=False
        )
    except NonUtf8PageError:
        pass
    else:
        assert kind == "utf16_bom"
    with pytest.raises(NonUtf8PageError):
        run_auto_split(graph, path, "Broken Page", threshold=3)
    marpa_llm = SimpleNamespace(
        classify_marpa_page=lambda **kw: MarpaClassificationResult(assigned_domain="risorsa")
    )
    with pytest.raises((NonUtf8PageError, UnicodeDecodeError)):
        run_marpa_framework(graph, path, "Broken Page", lossy, llm=marpa_llm)
    assert tree(graph) == before, "no rewrite, no extracted child page"


# --------------------------------------------------------------------------------------------
# Bootstrap harvest, catalog, derived indexes, L1 context
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_bootstrap_minimal_index_refused(graph: Path, kind: str) -> None:
    path = put_page(graph, kind)
    before = tree(graph)
    with pytest.raises(NonUtf8PageError):
        bh._append_minimal_semantic_index(
            graph, path, BootstrapSummaryResult(summary="synthetic", suggested_tags=[])
        )
    assert tree(graph) == before


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_bootstrap_harvest_skips_non_utf8_without_llm_catalog_or_rewrite(
    graph: Path, kind: str
) -> None:
    bad = put_page(graph, kind)
    bad_sha = sha(bad)
    seen: list[tuple[str, str]] = []

    class StubLLM:
        def harvest_page_summary(
            self, page_title: str, content: str, **kw: object
        ) -> BootstrapSummaryResult:
            seen.append((page_title, content))
            return BootstrapSummaryResult(summary="synthetic summary", suggested_tags=[])

    metrics = run_bootstrap_harvest(graph, llm=StubLLM(), incremental=False, rebuild_index=True)
    assert sha(bad) == bad_sha
    assert metrics.skipped_non_utf8 == 1 and metrics.errors == 0
    assert [e.path for e in metrics.excluded_pages] == ["pages/Broken Page.md"]
    assert "Broken Page" not in {title for title, _ in seen}
    assert seen and all(FFFD not in content for _, content in seen)
    assert metrics.llm_harvested == 4, "valid pages and journal are harvested normally"
    for title in ("Alpha", "Beta", "Gamma"):
        assert b"synthetic summary" in (graph / "pages" / f"{title}.md").read_bytes()
    catalog_file = graph / ".matryca_semantic_cache" / "master_catalog.json"
    assert catalog_file.is_file()
    derived = catalog_file.read_text(encoding="utf-8") + master_index_page_path(graph).read_text(
        encoding="utf-8"
    )
    assert FFFD not in derived and "Broken Page" not in derived


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_catalog_entry_not_derived_from_lossy_text(graph: Path, kind: str) -> None:
    path = put_page(
        graph, kind, PAGE_TEXT + "- ### Matryca Semantic Index\n- summary:: caffé summary\n"
    )
    assert entry_from_page_path(graph, path) is None


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_backlink_index_excludes_non_utf8_page(graph: Path, kind: str) -> None:
    put_page(graph, kind, "- caffé links [[Gamma]] [[Gamma]]\n")
    counts = load_incoming_backlinks(graph, force_rebuild=True)
    assert counts.get("Gamma", 0) == 0
    assert counts.get("Beta", 0) >= 1  # valid pages still counted


def test_l1_context_never_contains_replacement_characters(tmp_path: Path) -> None:
    good = tmp_path / "good.md"
    good.write_text("- ok caffé 🚀\n", encoding="utf-8")
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"- caff\xe9 \xff\n")
    cut = tmp_path / "cut.md"
    cut.write_text("é" * 100, encoding="utf-8")  # a size cap may split a 2-byte character
    labels, text = read_l1_memory_text([good, bad, cut], max_bytes_per_file=51)
    assert labels == ["good.md", "cut.md"]
    assert FFFD not in text and "skipped (not valid UTF-8): bad.md" in text
