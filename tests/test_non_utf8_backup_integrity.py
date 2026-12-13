"""Backup and alias integrity for pages that are not valid UTF-8 (review of PR #702).

A mutation refused because the page is not valid UTF-8 must leave every existing ``.bak``
untouched (also when the page turns non-UTF-8 between the caller's read and the backup), must
report a clear ``non_utf8_page`` result over MCP, and the alias index must never redirect the
title of an excluded page to another page. All graphs are synthetic.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from src.agent.daemon_semantic_write import _rewrite_wikilinks_with_alias_index
from src.agent.dispatch_mutate_handlers import dispatch_mutate_target
from src.agent.dispatch_refactor_handlers import dispatch_refactor_target
from src.agent.plumber_modules._shared import page_file_exists, resolve_page_path
from src.agent.plumber_modules.backlink_backpropagator import (
    BacklinkCorrection,
    _new_wikilinks,
    run_backlink_backpropagator,
)
from src.graph import flashcards, property_line_edit, reparent_blocks, split_large_blocks
from src.graph import markdown_blocks as mb
from src.graph.alias_index import build_alias_index, resolve_canonical_page_title
from src.graph.decode_exclusions import NonUtf8PageError
from src.graph.generational_cache import clear_generational_caches
from src.graph.moc_page import write_moc_page
from src.graph.page_path import page_title_to_filename

LATIN1 = "- caffè perché\n".encode("latin-1")
UUID = "11111111-2222-4333-8444-555555555555"
OLD_BAK = b"- OLD VALID BACKUP\n"
VALID_CARDS = f"- deck\n  id:: {UUID}\n  - Q1 :: A1\n"
LONG = " ".join(f"Sentence number {i} has some words." for i in range(40))
VALID_SPLIT = f"- {LONG}\n  id:: {UUID}\n"
VALID_PARENT = f"- parent\n  id:: {UUID}\n- child\n  id:: 22222222-2222-4333-8444-555555555555\n"
VALID_PROP = f"- block\n  id:: {UUID}\n  status:: todo\n"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(autouse=True)
def _clear() -> None:
    clear_generational_caches()


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    root = (tmp_path / "g").resolve()
    (root / "pages").mkdir(parents=True)
    (root / "journals").mkdir()
    (root / "logseq").mkdir()
    (root / "logseq" / "config.edn").write_text("{}", encoding="utf-8")
    return root


def _files(graph: Path) -> list[str]:
    """Page files (``.md`` and ``.bak``) plus any leaked temp file; advisory locks ignored."""
    return sorted(p.name for p in (graph / "pages").iterdir() if not p.name.endswith(".lock"))


def _page_with_bak(graph: Path, name: str, text: str) -> tuple[Path, Path]:
    page = graph / "pages" / f"{name}.md"
    page.write_text(text, encoding="utf-8")
    bak = page.with_suffix(".md.bak")
    bak.write_bytes(OLD_BAK)
    return page, bak


def _race_on_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The page turns non-UTF-8 right before the backup step (TOCTOU)."""
    real_copy = shutil.copy2

    def racing_copy(src, dst, *args, **kwargs):  # type: ignore[no-untyped-def]
        Path(src).write_bytes(LATIN1)
        return real_copy(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copy2", racing_copy)


# R1: generate_moc onto an existing non-UTF-8 page.
def test_moc_page_existing_non_utf8_target_keeps_bak_and_page(graph: Path) -> None:
    (graph / "pages" / "ns___a.md").write_text("- a\n", encoding="utf-8")
    target = graph / "pages" / page_title_to_filename("MOC ns")
    target.write_bytes(LATIN1)
    bak = target.with_suffix(".md.bak")
    bak.write_bytes(OLD_BAK)
    before = (sha(target), sha(bak))
    with pytest.raises(NonUtf8PageError):
        write_moc_page(graph, "ns", dry_run=False)
    assert (sha(target), sha(bak)) == before


def test_mcp_generate_moc_non_utf8_target_is_clear_error(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (graph / "pages" / "ns___a.md").write_text("- a\n", encoding="utf-8")
    target = graph / "pages" / page_title_to_filename("MOC ns")
    target.write_bytes(LATIN1)
    bak = target.with_suffix(".md.bak")
    bak.write_bytes(OLD_BAK)
    before = (sha(target), sha(bak))
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    out = asyncio.run(dispatch_mutate_target("generate_moc", "ns", json.dumps({"dry_run": False})))
    assert out["ok"] is False and out["code"] == "non_utf8_page"
    assert "caff" not in json.dumps(out)
    assert (sha(target), sha(bak)) == before


# R2: TOCTOU with a pre-existing .bak in every module that backs a page up.
def test_flashcards_toctou_keeps_bak(graph: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, bak = _page_with_bak(graph, "cards", VALID_CARDS)
    _race_on_copy(monkeypatch)
    with pytest.raises(NonUtf8PageError):
        flashcards.append_logseq_flashcards_under_block(graph, "cards", UUID, dry_run=False)
    assert page.read_bytes() == LATIN1 and bak.read_bytes() == OLD_BAK


def test_split_large_blocks_toctou_keeps_bak(graph: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, bak = _page_with_bak(graph, "big", VALID_SPLIT)
    _race_on_copy(monkeypatch)
    with pytest.raises(NonUtf8PageError):
        split_large_blocks.refactor_large_blocks(graph, page_ref="big", min_chars=50, dry_run=False)
    assert page.read_bytes() == LATIN1 and bak.read_bytes() == OLD_BAK
    assert _files(graph) == ["big.md", "big.md.bak"]


def test_reparent_blocks_toctou_keeps_bak(graph: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, bak = _page_with_bak(graph, "tree", VALID_PARENT)
    _race_on_copy(monkeypatch)
    groups: list[dict[str, object]] = [
        {
            "category": "Group",
            "block_uuids": ["22222222-2222-4333-8444-555555555555"],
        }
    ]
    with pytest.raises(NonUtf8PageError):
        reparent_blocks.refactor_logseq_blocks(graph, "tree", groups, dry_run=False)
    assert page.read_bytes() == LATIN1 and bak.read_bytes() == OLD_BAK


def test_edit_property_toctou_keeps_bak(graph: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, bak = _page_with_bak(graph, "props", VALID_PROP)
    _race_on_copy(monkeypatch)
    with pytest.raises(NonUtf8PageError):
        property_line_edit.edit_block_property_lines(
            graph, "props", UUID, "status:: todo", "status:: done", dry_run=False
        )
    assert page.read_bytes() == LATIN1 and bak.read_bytes() == OLD_BAK


def test_append_page_alias_toctou_keeps_bak(graph: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, bak = _page_with_bak(graph, "al", "- body\n")
    _race_on_copy(monkeypatch)
    with pytest.raises(NonUtf8PageError):
        property_line_edit.append_page_alias_line(graph, "al", "Other", dry_run=False)
    assert page.read_bytes() == LATIN1 and bak.read_bytes() == OLD_BAK


def test_backup_helper_checks_before_copy(graph: Path) -> None:
    page, bak = _page_with_bak(graph, "h", "- ok\n")
    assert mb.backup_existing_page(page) == bak
    assert bak.read_bytes() == b"- ok\n"
    page.write_bytes(LATIN1)
    bak.write_bytes(OLD_BAK)
    with pytest.raises(NonUtf8PageError):
        mb.backup_existing_page(page)
    assert bak.read_bytes() == OLD_BAK


def test_every_backup_goes_through_the_helper() -> None:
    """No page-mutation module may call ``shutil.copy2`` on a page directly."""
    src = Path(__file__).resolve().parents[1] / "src" / "graph"
    for name in (
        "flashcards",
        "split_large_blocks",
        "reparent_blocks",
        "property_line_edit",
        "moc_page",
        "journal_task_scan",
        "tag_unify",
    ):
        assert "shutil" not in (src / f"{name}.py").read_text(encoding="utf-8"), name


# Clear MCP errors (requirement 7): typed ``non_utf8_page``, no content, no side effect.
@pytest.mark.parametrize(
    ("action", "page", "text", "target", "payload"),
    [
        ("split_large", "bad", VALID_SPLIT, "bad", {"dry_run": False, "min_chars": 50}),
        (
            "reparent",
            "bad",
            VALID_PARENT,
            "bad",
            {
                "dry_run": False,
                "groups": [
                    {"category": "Group", "block_uuids": ["22222222-2222-4333-8444-555555555555"]}
                ],
            },
        ),
        ("generate_flashcards", "bad", VALID_CARDS, f"bad|{UUID}", {"dry_run": False}),
    ],
    ids=["split_large", "reparent", "generate_flashcards"],
)
def test_mcp_refactor_non_utf8_page_is_clear_error(
    graph: Path,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    page: str,
    text: str,
    target: str,
    payload: dict[str, object],
) -> None:
    path, bak = _page_with_bak(graph, page, text)
    path.write_bytes((text + "- perché\n").encode("latin-1"))
    before = (sha(path), sha(bak))
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    out = asyncio.run(dispatch_refactor_target(action, target, json.dumps(payload)))  # type: ignore[arg-type]
    assert out["ok"] is False and out["code"] == "non_utf8_page"
    assert "d�ck" not in json.dumps(out)
    assert (sha(path), sha(bak)) == before
    assert _files(graph) == [f"{page}.md", f"{page}.md.bak"]


def test_mcp_edit_property_non_utf8_page_is_clear_error(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, bak = _page_with_bak(graph, "props", VALID_PROP)
    path.write_bytes(VALID_PROP.replace("block", "blòck").encode("latin-1"))
    before = (sha(path), sha(bak))
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    payload = {"search": "todo", "replacement": "done", "dry_run": False}
    out = asyncio.run(dispatch_mutate_target("edit_property", f"props|{UUID}", json.dumps(payload)))
    assert out["ok"] is False and out["code"] == "non_utf8_page"
    assert (sha(path), sha(bak)) == before
    assert _files(graph) == ["props.md", "props.md.bak"]


# R3: alias index precedence and partial coverage.
def test_excluded_title_is_not_redirected_to_alias_holder(graph: Path) -> None:
    (graph / "pages" / "broken.md").write_bytes(LATIN1)
    (graph / "pages" / "valid.md").write_text("alias:: broken\n- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    res = idx.resolve("broken")
    assert not res.matched and res.canonical_page_title is None
    assert res.safe_to_create_new_page is False
    assert res.excluded_non_utf8_pages == 1
    assert any("broken.md" in note and "not valid UTF-8" in note for note in res.collisions)
    assert resolve_canonical_page_title(idx, "broken") == "broken"


def test_successful_resolution_reports_partial_coverage(graph: Path) -> None:
    (graph / "pages" / "broken.md").write_bytes(LATIN1)
    (graph / "pages" / "valid.md").write_text("alias:: v-alias\n- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    by_title = idx.resolve("valid")
    by_alias = idx.resolve("v-alias")
    assert by_title.matched and by_title.excluded_non_utf8_pages == 1
    assert by_alias.matched and by_alias.matched_via == "alias"
    assert by_alias.excluded_non_utf8_pages == 1
    assert by_alias.as_dict()["excluded_non_utf8_pages"] == 1
    for res in (by_title, by_alias):
        assert any("PARTIAL COVERAGE" in note and "broken.md" in note for note in res.collisions)


def test_full_coverage_resolution_is_unchanged(graph: Path) -> None:
    (graph / "pages" / "valid.md").write_text("alias:: v-alias\n- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    res = idx.resolve("v-alias")
    assert res.matched and res.excluded_non_utf8_pages == 0 and res.collisions == []
    assert resolve_canonical_page_title(idx, "v-alias") == "valid"


def test_writers_do_not_redirect_alias_that_names_an_excluded_page(graph: Path) -> None:
    """Back-propagation and semantic routing keep the written target for an excluded title."""
    (graph / "pages" / "broken.md").write_bytes(LATIN1)
    (graph / "pages" / "valid.md").write_text("alias:: broken\n- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    assert _new_wikilinks("none", "see [[broken]]", alias_index=idx) == ["broken"]
    assert _rewrite_wikilinks_with_alias_index("see [[broken]]", idx) == "see [[broken]]"


def test_unrelated_excluded_page_does_not_stop_alias_routing(graph: Path) -> None:
    (graph / "pages" / "unrelated.md").write_bytes(LATIN1)
    (graph / "pages" / "valid.md").write_text("alias:: shortcut\n- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    assert resolve_canonical_page_title(idx, "shortcut") == "valid"
    assert _new_wikilinks("none", "see [[shortcut]]", alias_index=idx) == ["valid"]
    assert _rewrite_wikilinks_with_alias_index("see [[shortcut]]", idx) == "see [[valid]]"


def test_alias_whose_canonical_target_is_excluded_is_not_followed(graph: Path) -> None:
    (graph / "pages" / "broken.md").write_bytes(LATIN1)
    (graph / "pages" / "valid.md").write_text("- v\n", encoding="utf-8")
    idx = build_alias_index(graph)
    idx.alias_to_page["ghost"] = "broken"  # stale entry pointing at a page now excluded
    assert resolve_canonical_page_title(idx, "ghost") == "ghost"


def test_backprop_alias_with_unrelated_excluded_page(graph: Path) -> None:
    """Review probe P9: the backlink lands on the canonical page, nothing raises."""
    source = graph / "pages" / "Source.md"
    source.write_text(f"- parla di [[Nick]]\n  id:: {UUID}\n", encoding="utf-8")
    canon = graph / "pages" / "Canon.md"
    canon.write_text("alias:: Nick\n- body\n", encoding="utf-8")
    (graph / "pages" / "unrelated.md").write_bytes(LATIN1)
    corrections = [
        BacklinkCorrection(
            block_uuid=UUID,
            original_text="parla di Nick",
            corrected_text="parla di [[Nick]]",
            lint_type="auto_wikilink",
            reason="r",
        )
    ]
    idx = build_alias_index(graph)
    out = run_backlink_backpropagator(
        graph, source, "Source", corrections, [f"auto_wikilink:{UUID}:x"], alias_index=idx
    )
    assert out.pages_modified == ["Canon"]
    assert "Source" in canon.read_text(encoding="utf-8")
    assert not (graph / "pages" / "Nick.md").exists()


def test_backprop_unresolvable_target_is_skipped_after_source_write(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A target that cannot be opened is skipped and noted; no error reaches the caller."""
    source = graph / "pages" / "Source.md"
    source.write_text(f"- parla di [[Nick]]\n  id:: {UUID}\n", encoding="utf-8")
    (graph / "pages" / "Nick.md").write_text("- x\n", encoding="utf-8")
    from src.agent.plumber_modules import backlink_backpropagator as bp

    monkeypatch.setattr(bp, "resolve_page_path", lambda root, title: root / "pages" / "gone.md")
    corrections = [
        BacklinkCorrection(
            block_uuid=UUID,
            original_text="a",
            corrected_text="a [[Nick]]",
            lint_type="auto_wikilink",
            reason="r",
        )
    ]
    out = run_backlink_backpropagator(
        graph, source, "Source", corrections, [f"auto_wikilink:{UUID}:x"]
    )
    assert out.pages_modified == []
    assert "backprop-skipped-unresolvable:Nick" in out.details


def test_resolve_page_path_follows_the_existing_title_lookup(graph: Path) -> None:
    (graph / "pages" / "Canon.md").write_text("alias:: Nick\n- body\n", encoding="utf-8")
    assert page_file_exists(graph, "Nick")
    assert resolve_page_path(graph, "Nick") == graph / "pages" / "Canon.md"
    assert resolve_page_path(graph, "Brand New") == graph / "pages" / "Brand New.md"
