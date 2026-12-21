# ruff: noqa: E501 - literal fixtures and expected lines read better unwrapped
"""Mutation tests for ``src.graph.access``: previews, localized writes, guards."""

from __future__ import annotations

import multiprocessing
import os
from pathlib import Path
from typing import Any

import pytest
from src.graph.access import mutations, service
from src.graph.access.index import GraphIndex, get_graph_index, reset_graph_indexes_for_tests
from src.graph.safety import write_policy
from src.utils.platform_lock import flock_available

from tests.graph_access_support import (
    FILES,
    ID_HIGHLIGHT,
    ID_RECORD,
    RECORD_TYPE,
    append_from_another_process,
    append_with_id_when_released,
    build_graph,
    revision,
    tree_digest,
)

# Writes that add block ids, and lock-file assertions, need a lock that really excludes other
# processes. Without fcntl.flock (native Windows) those writes are refused by design.
needs_cross_process_lock = pytest.mark.skipif(
    not flock_available(), reason="needs fcntl.flock for cross-process locking"
)

RECORD_JOURNAL = "journals/2031_01_12.md"
FIRST_JOURNAL = "journals/2031_01_10.md"
NEW_ID = "12345678-1234-4234-8234-123456789abc"
FOLLOW_UP: list[dict[str, Any]] = [
    {
        "text": "Συνέχεια",
        "properties": {"date": "[[2031/03/01]]"},
        "children": [{"text": "Νέα εξέλιξη δοκιμής"}],
    }
]


@pytest.fixture(autouse=True)
def _fresh_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_graph_indexes_for_tests()
    monkeypatch.delenv("MATRYCA_READ_ONLY", raising=False)


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    return build_graph(tmp_path / "graph")


def read(graph: Path, rel: str) -> str:
    return (graph / rel).read_bytes().decode("utf-8")


def code(result: dict[str, Any]) -> str:
    assert not result["ok"], result
    return str(result["error"]["code"])


def assert_identities_intact(graph: Path) -> None:
    """Post-mutation invariant: every file parses and no block id occurs twice."""
    index = GraphIndex(graph)
    index.refresh()
    assert all(doc.parse_error is None for doc in index.documents())
    assert index.duplicate_ids() == {}


# -- core behaviour ------------------------------------------------------------------


def test_scenario_d_append_dated_child_without_touching_anything_else(graph: Path) -> None:
    index = get_graph_index(graph)
    found = service.query_blocks(
        index,
        {
            "all": [
                {"property": {"name": "type", "op": "references", "value": RECORD_TYPE}},
                {"text": {"value": "συνημμενο pdf", "in": "properties"}},
            ]
        },
    )
    assert [i["ref"] for i in found["items"]] == [ID_RECORD]
    assert found["items"][0]["document"]["sha256"] == revision(graph, RECORD_JOURNAL)
    before_tree = tree_digest(graph)
    original = read(graph, RECORD_JOURNAL)

    preview = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP)
    assert preview["ok"] and preview["dry_run"] and not preview["applied"]
    assert tree_digest(graph) == before_tree
    added = [
        ln[1:]
        for ln in preview["diff"].splitlines()
        if ln.startswith("+") and not ln.startswith("+++")
    ]
    removed = [
        ln for ln in preview["diff"].splitlines() if ln.startswith("-") and not ln.startswith("---")
    ]
    assert added == ["  - Συνέχεια", "    date:: [[2031/03/01]]", "    - Νέα εξέλιξη δοκιμής"]
    assert removed == []

    applied = mutations.append_blocks(
        index, ID_RECORD, FOLLOW_UP, expected_sha256=preview["sha256_before"], dry_run=False
    )
    assert (
        applied["ok"] and applied["applied"] and applied["sha256_after"] == preview["sha256_after"]
    )
    lines = original.split("\n")
    assert read(graph, RECORD_JOURNAL) == "\n".join(lines[:16] + added + lines[16:])
    after_tree = tree_digest(graph, include_locks=False)
    assert {k for k in after_tree if after_tree[k] != before_tree.get(k)} == {RECORD_JOURNAL}
    assert set(after_tree) == set(before_tree), "no temp or backup file may be left behind"

    index = get_graph_index(graph)
    records = service.query_blocks(
        index, {"property": {"name": "type", "op": "references", "value": RECORD_TYPE}}
    )
    assert records["total"] == 3, "the record must not be duplicated"
    new = service.query_blocks(index, {"block_date": {"on": "2031-03-01"}}, include=["ancestors"])
    assert new["items"][0]["ancestors"][0]["id"]["persisted"] == ID_RECORD
    assert new["items"][0]["id"]["persisted"] is None, "no id:: is added unless asked for"
    assert_identities_intact(graph)


def test_append_follows_tab_indentation_and_appends_to_page_end(graph: Path) -> None:
    index = get_graph_index(graph)
    rel = "journals/2031_02_03.md"
    tabbed = mutations.append_blocks(
        index, f"{rel}#L4", [{"text": "Παιδί"}], expected_sha256=revision(graph, rel), dry_run=False
    )
    assert tabbed["ok"], tabbed
    assert read(graph, rel).endswith(f"(({ID_RECORD})).\n\t- Παιδί\n")
    top = mutations.append_blocks(
        get_graph_index(graph),
        "2031-01-10",
        [{"text": "Γραμμή 1\nΓραμμή 2", "properties": {"κατάσταση": "νέο"}}],
        dry_run=False,
    )
    assert top["ok"] and top["parent"] is None
    assert (
        read(graph, FIRST_JOURNAL)
        == FILES[FIRST_JOURNAL] + "- Γραμμή 1\n  κατάσταση:: νέο\n  Γραμμή 2\n"
    )


def test_append_refuses_unbulleted_parent_and_unknown_targets(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    first, record = revision(graph, FIRST_JOURNAL), revision(graph, RECORD_JOURNAL)
    cases = [
        (f"{FIRST_JOURNAL}#L1", first, "unbulleted_block_has_no_children"),
        ("2031-06-01", None, "journal_missing"),
        ("Δεν υπάρχει", None, "target_not_found"),
        ("../../etc/passwd", None, "target_not_found"),
        (f"{RECORD_JOURNAL}#L2", record, "target_not_found"),
    ]
    for target, sha, expected in cases:
        result = mutations.append_blocks(
            index, target, [{"text": "x"}], expected_sha256=sha, dry_run=False
        )
        assert code(result) == expected, target
    bad_blocks: list[Any] = [
        [],
        [{"text": ""}],
        [{"text": "α\n- β"}],
        [{"text": "α\n## β"}],
        [{"text": "α", "properties": {"κλειδί με κενό": "x"}}],
        [{"text": "α", "properties": {"k": "γραμμή\nδεύτερη"}}],
        [{"text": "α", "properties": {"id": ID_RECORD}}],
        [{"text": "α", "properties": {"id": "not-a-uuid"}}],
        [{"text": "α", "extra": 1}],
    ]
    for blocks in bad_blocks:
        result = mutations.append_blocks(index, ID_RECORD, blocks, dry_run=False)
        assert code(result) in {"invalid_block", "invalid_property"}, blocks
    assert tree_digest(graph) == before


def test_append_can_create_a_missing_journal_only_when_asked(graph: Path) -> None:
    index = get_graph_index(graph)
    created = mutations.append_blocks(
        index,
        "2031/06/01",
        [{"text": "Πρώτη εγγραφή"}],
        create_journal_if_missing=True,
        dry_run=False,
    )
    assert created["ok"] and created["created_file"] and created["path"] == "journals/2031_06_01.md"
    assert read(graph, "journals/2031_06_01.md") == "- Πρώτη εγγραφή\n"


def test_update_block_changes_only_the_requested_lines(graph: Path) -> None:
    index = get_graph_index(graph)
    original = read(graph, RECORD_JOURNAL).split("\n")
    result = mutations.update_block(
        index,
        ID_RECORD,
        text="## 🚫 Δεύτερο συμβάν (διορθωμένο)",
        set_properties={"description": "Νέα περιγραφή", "status": "ελεγμένο"},
        remove_properties=["tags"],
        dry_run=False,
    )
    assert result["ok"] and result["applied"] and result["removed_properties"] == ["tags"]
    assert read(graph, RECORD_JOURNAL).split("\n") == [
        "- ## 🚫 Δεύτερο συμβάν (διορθωμένο)",
        original[1],
        original[2],
        "  description:: Νέα περιγραφή",
        original[5],
        original[6],
        "  status:: ελεγμένο",
        *original[7:],
    ]
    block = service.get_block(get_graph_index(graph), ID_RECORD)["block"]
    assert block["child_count"] == 3 and block["id"]["persisted"] == ID_RECORD
    assert_identities_intact(graph)


def test_update_block_on_unbulleted_first_block_and_multiline_text(graph: Path) -> None:
    index = get_graph_index(graph)
    first = mutations.update_block(
        index,
        f"{FIRST_JOURNAL}#L1",
        set_properties={"status": "ok"},
        expected_sha256=revision(graph, FIRST_JOURNAL),
        dry_run=False,
    )
    assert first["ok"], first
    assert read(graph, FIRST_JOURNAL).split("\n")[4:7] == [
        "description:: Συνθετική εγγραφή για έλεγχο ανάκτησης",
        "status:: ok",
        "- ### Κείμενο",
    ]
    index = get_graph_index(graph)
    block_hash = service.get_block(index, f"{FIRST_JOURNAL}#L8")["block"]["sha256"]
    quote = mutations.update_block(
        index,
        f"{FIRST_JOURNAL}#L8",
        text="**Πρόσωπο Α:**\n> Μία μόνο γραμμή.",
        expected_sha256=revision(graph, FIRST_JOURNAL),
        expected_block_sha256=block_hash,
        dry_run=False,
    )
    assert quote["ok"], quote
    assert read(graph, FIRST_JOURNAL).split("\n")[7:10] == [
        "\t- **Πρόσωπο Α:**",
        "\t  > Μία μόνο γραμμή.",
        "\t- **Πρόσωπο Β:**",
    ]


@needs_cross_process_lock
def test_ids_are_persisted_only_on_explicit_request(graph: Path) -> None:
    index = get_graph_index(graph)
    target = f"{RECORD_JOURNAL}#L11"
    sha = revision(graph, RECORD_JOURNAL)
    untouched = mutations.update_block(
        index, target, set_properties={"note": "x"}, expected_sha256=sha
    )
    assert untouched["persisted_id"] is None and "id::" not in untouched["diff"]
    persisted = mutations.update_block(
        index, target, persist_id=True, expected_sha256=sha, dry_run=False
    )
    new_id = persisted["persisted_id"]
    assert persisted["ok"] and new_id
    assert read(graph, RECORD_JOURNAL).split("\n")[10:13] == [
        "  - Συνέχεια",
        "    date:: [[2031/01/14]]",
        f"    id:: {new_id}",
    ]
    index = get_graph_index(graph)
    assert service.get_block(index, new_id)["block"]["heading"] == "Συνέχεια"
    again = mutations.update_block(index, new_id, persist_id=True, dry_run=False)
    assert again["persisted_id"] == new_id and again.get("no_change") is True
    assert (
        code(mutations.update_block(index, new_id, remove_properties=["id"], dry_run=False))
        == "invalid_property"
    )
    assert (
        code(mutations.update_block(index, new_id, set_properties={"id": NEW_ID}, dry_run=False))
        == "invalid_property"
    )
    with_id = mutations.append_blocks(
        index, RECORD_JOURNAL, [{"text": "Με ταυτότητα", "persist_id": True}], dry_run=False
    )
    assert len(with_id["persisted_ids"]) == 1
    assert_identities_intact(graph)


def test_create_page_and_journal_never_replace_existing_files(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    for kwargs, expected in [
        ({"title": "δοκιμαστική απόφαση"}, "already_exists"),
        ({"title": "99/2031"}, "already_exists"),
        ({"journal_date": "2031-01-10"}, "already_exists"),
        ({"journal_date": "2031-02-05"}, "already_exists"),
        ({"title": "2031/09/09"}, "invalid_parameter"),
        ({"title": "α", "journal_date": "2031-09-09"}, "invalid_parameter"),
        ({"journal_date": "09/09/2031"}, "invalid_date"),
        ({"title": "Νέα", "properties": {"id": NEW_ID}}, "invalid_property"),
    ]:
        result = mutations.create_page(index, dry_run=False, **kwargs)  # type: ignore[arg-type]
        assert code(result) == expected, kwargs
    assert tree_digest(graph) == before

    page = mutations.create_page(
        index,
        title="Νέα σελίδα/Υποσελίδα",
        properties={"type": "[[Σημείωση]]"},
        blocks=[{"text": "Πρώτο", "children": [{"text": "Δεύτερο"}]}],
        dry_run=False,
    )
    assert page["ok"] and page["path"] == "pages/Νέα σελίδα___Υποσελίδα.md"
    assert read(graph, page["path"]) == "type:: [[Σημείωση]]\n\n- Πρώτο\n\t- Δεύτερο\n"
    journal = mutations.create_page(
        get_graph_index(graph), journal_date="2031-09-09", dry_run=False
    )
    assert journal["ok"] and read(graph, "journals/2031_09_09.md") == "-\n"
    assert (
        service.resolve_reference(get_graph_index(graph), "Νέα σελίδα/Υποσελίδα")["matches"][0][
            "type"
        ]
        == "page"
    )


def test_move_block_within_a_file_reindents_the_subtree(graph: Path) -> None:
    index = get_graph_index(graph)
    original = read(graph, RECORD_JOURNAL).split("\n")
    sha = revision(graph, RECORD_JOURNAL)
    moved = mutations.move_block(
        index,
        f"{RECORD_JOURNAL}#L14",
        new_parent=f"{RECORD_JOURNAL}#L8",
        expected_sha256=sha,
        dry_run=False,
    )
    assert moved["ok"] and moved["moved_lines"] == 3, moved
    assert read(graph, RECORD_JOURNAL).split("\n") == [
        *original[:10],
        "    - Συνέχεια",
        "      date:: [[2031/02/10]]",
        "      - Πολύ μεταγενέστερη εξέλιξη.",
        *original[10:13],
        *original[16:],
    ]
    index = get_graph_index(graph)
    to_top = mutations.move_block(
        index,
        f"{RECORD_JOURNAL}#L11",
        expected_sha256=revision(graph, RECORD_JOURNAL),
        dry_run=False,
    )
    assert to_top["ok"] and read(graph, RECORD_JOURNAL).rstrip("\n").split("\n")[-3:] == [
        "- Συνέχεια",
        "  date:: [[2031/02/10]]",
        "  - Πολύ μεταγενέστερη εξέλιξη.",
    ]
    index = get_graph_index(graph)
    sha = revision(graph, RECORD_JOURNAL)
    assert (
        code(
            mutations.move_block(
                index, ID_RECORD, new_parent=f"{RECORD_JOURNAL}#L8", expected_sha256=sha
            )
        )
        == "unsupported_move"
    )
    assert (
        code(mutations.move_block(index, ID_RECORD, new_parent=ID_HIGHLIGHT))
        == "cross_document_move_not_supported"
    )
    assert (
        code(
            mutations.move_block(
                index, f"{FIRST_JOURNAL}#L1", expected_sha256=revision(graph, FIRST_JOURNAL)
            )
        )
        == "unsupported_move"
    )
    assert_identities_intact(graph)


def test_scenario_f_read_only_rejects_every_mutation_and_leaves_bytes_unchanged(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MATRYCA_READ_ONLY", "true")
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    index = get_graph_index(graph)
    before = tree_digest(graph)
    sha = revision(graph, RECORD_JOURNAL)
    attempts = [
        mutations.create_page(index, title="Νέα", dry_run=False),
        mutations.create_page(index, journal_date="2031-09-09", dry_run=False),
        mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False),
        mutations.append_blocks(index, "2031-01-10", FOLLOW_UP, dry_run=False),
        mutations.append_blocks(
            index, "2031-09-10", FOLLOW_UP, create_journal_if_missing=True, dry_run=False
        ),
        mutations.update_block(index, ID_RECORD, text="αλλαγή", dry_run=False),
        mutations.update_block(index, ID_RECORD, set_properties={"a": "b"}, dry_run=False),
        mutations.update_block(
            index, f"{RECORD_JOURNAL}#L11", persist_id=True, expected_sha256=sha, dry_run=False
        ),
        mutations.move_block(
            index,
            f"{RECORD_JOURNAL}#L14",
            new_parent=f"{RECORD_JOURNAL}#L8",
            expected_sha256=sha,
            dry_run=False,
        ),
    ]
    for result in attempts:
        assert code(result) == "graph_read_only", result
    assert tree_digest(graph) == before
    preview = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP)
    assert (
        preview["ok"]
        and preview["dry_run"]
        and preview["read_only"]
        and "+  - Συνέχεια" in preview["diff"]
    )
    assert tree_digest(graph) == before


def test_unparseable_and_symlinked_files_are_never_written(graph: Path, tmp_path: Path) -> None:
    (graph / "pages" / "broken.md").write_bytes(b"- \xff\xfe\n")
    outside = tmp_path / "outside.md"
    outside.write_text("- εκτός\n", encoding="utf-8")
    os.symlink(outside, graph / "pages" / "link.md")
    index = get_graph_index(graph)
    for target in ("pages/broken.md", "pages/link.md", "link"):
        result = mutations.append_blocks(index, target, [{"text": "x"}], dry_run=False)
        assert not result["ok"], target
    assert outside.read_text(encoding="utf-8") == "- εκτός\n"
    assert (graph / "pages" / "broken.md").read_bytes() == b"- \xff\xfe\n"


# -- identity and references (review regressions) ------------------------------------


def test_stale_locator_needs_a_revision_and_never_retargets(graph: Path) -> None:
    index = get_graph_index(graph)
    locator = f"{RECORD_JOURNAL}#L11"
    seen = service.get_block(index, locator)["block"]
    assert seen["heading"] == "Συνέχεια"
    doc_sha, block_sha = seen["document"]["sha256"], seen["sha256"]

    path = graph / RECORD_JOURNAL
    external = "- Block που πρόσθεσε άλλο πρόγραμμα στην αρχή\n" + read(graph, RECORD_JOURNAL)
    path.write_bytes(external.encode("utf-8"))
    index = get_graph_index(graph)
    now_there = service.get_block(index, locator)["block"]["heading"]
    assert now_there != "Συνέχεια", "line 11 is a different block after the insertion"

    assert (
        code(mutations.update_block(index, locator, text="x", dry_run=False)) == "revision_required"
    )
    assert code(mutations.update_block(index, locator, text="x")) == "revision_required", (
        "previews too"
    )
    assert (
        code(mutations.append_blocks(index, locator, [{"text": "x"}], dry_run=False))
        == "revision_required"
    )
    assert code(mutations.move_block(index, locator, dry_run=False)) == "revision_required"
    assert (
        code(mutations.move_block(index, ID_RECORD, new_parent=locator, dry_run=False))
        == "revision_required"
    )
    assert (
        code(
            mutations.move_block(
                index, locator, new_parent=f"{RECORD_JOURNAL}#L9", expected_block_sha256=block_sha
            )
        )
        == "revision_required"
    )

    assert (
        code(
            mutations.update_block(index, locator, text="x", expected_sha256=doc_sha, dry_run=False)
        )
        == "conflict_modified"
    )
    assert (
        code(
            mutations.update_block(
                index, locator, text="x", expected_block_sha256=block_sha, dry_run=False
            )
        )
        == "revision_required"
    )
    assert (
        code(
            mutations.append_blocks(
                index, locator, [{"text": "x"}], expected_sha256=doc_sha, dry_run=False
            )
        )
        == "conflict_modified"
    )
    assert read(graph, RECORD_JOURNAL) == external

    by_id = mutations.update_block(index, ID_RECORD, set_properties={"status": "ok"}, dry_run=False)
    assert by_id["ok"], "a persisted id stays valid across the insertion and needs no revision"
    assert read(graph, RECORD_JOURNAL).split("\n")[1] == "- ## 🚫 Δεύτερο συμβάν με έγγραφο"


@needs_cross_process_lock
def test_duplicate_ids_within_one_outline_are_rejected(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    siblings = [
        {"text": "Πρώτο", "properties": {"id": NEW_ID}},
        {"text": "Δεύτερο", "properties": {"id": NEW_ID}},
    ]
    nested = [
        {
            "text": "Γονέας",
            "properties": {"id": NEW_ID},
            "children": [{"text": "Παιδί", "properties": {"id": NEW_ID.upper()}}],
        }
    ]
    for blocks in (siblings, nested):
        assert (
            code(mutations.append_blocks(index, ID_RECORD, blocks, dry_run=False))
            == "invalid_property"
        )
        assert (
            code(mutations.create_page(index, title="Νέα σελίδα", blocks=blocks, dry_run=False))
            == "invalid_property"
        )
    assert tree_digest(graph) == before
    single = mutations.append_blocks(index, ID_RECORD, [siblings[0]], dry_run=False)
    assert single["ok"] and single["persisted_ids"] == [NEW_ID]
    assert_identities_intact(graph)


@needs_cross_process_lock
def test_same_new_id_from_two_writers_is_caught_at_commit(graph: Path) -> None:
    # Two server processes each validated the id against their own view before either wrote.
    first, second = GraphIndex(graph), GraphIndex(graph)
    first.refresh()
    second.refresh()
    block = [{"text": "Ίδια ταυτότητα", "properties": {"id": NEW_ID}}]
    assert mutations.append_blocks(first, FIRST_JOURNAL, block, dry_run=False)["ok"]
    before = revision(graph, RECORD_JOURNAL)
    late = mutations.append_blocks(second, RECORD_JOURNAL, block, dry_run=False)
    assert code(late) == "id_conflict"
    assert revision(graph, RECORD_JOURNAL) == before
    assert_identities_intact(graph)


def test_property_lines_cannot_be_smuggled_in_through_multiline_text(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    sneaky = f"Κανονικό κείμενο\nid:: {NEW_ID}"
    assert (
        code(mutations.append_blocks(index, ID_RECORD, [{"text": sneaky}], dry_run=False))
        == "invalid_block"
    )
    assert (
        code(mutations.update_block(index, ID_RECORD, text=sneaky, dry_run=False))
        == "invalid_block"
    )
    assert (
        code(
            mutations.update_block(
                index, ID_RECORD, text=f"Τίτλος\n  id:: {ID_HIGHLIGHT}", dry_run=False
            )
        )
        == "invalid_block"
    )
    assert (
        code(mutations.update_block(index, ID_RECORD, text="Τίτλος\ntype:: άλλο", dry_run=False))
        == "invalid_block"
    )
    assert tree_digest(graph) == before


def test_result_is_reparsed_and_refused_if_structure_or_identities_differ(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    # Disable the input check to prove the result check stands on its own.
    monkeypatch.setattr(mutations, "_validate_text", lambda text, _where: str(text).split("\n"))
    smuggled_id = mutations.append_blocks(
        index, ID_RECORD, [{"text": f"x\nid:: {NEW_ID}"}], dry_run=False
    )
    assert code(smuggled_id) == "result_validation_failed"
    extra_block = mutations.append_blocks(
        index, ID_RECORD, [{"text": "x\n- δεύτερο block"}], dry_run=False
    )
    assert code(extra_block) == "result_validation_failed"
    changed_id = mutations.update_block(
        index, ID_RECORD, text=f"Τίτλος\nid:: {NEW_ID}", dry_run=False
    )
    assert code(changed_id) == "result_validation_failed"
    assert tree_digest(graph) == before


@needs_cross_process_lock
def test_preview_and_apply_generate_the_same_persistent_ids(graph: Path) -> None:
    index = get_graph_index(graph)
    blocks = [
        {
            "text": "Με ταυτότητα",
            "persist_id": True,
            "children": [{"text": "Και αυτό", "persist_id": True}],
        }
    ]
    preview = mutations.append_blocks(index, ID_RECORD, blocks)
    applied = mutations.append_blocks(
        index, ID_RECORD, blocks, expected_sha256=preview["sha256_before"], dry_run=False
    )
    assert applied["applied"] and applied["persisted_ids"] == preview["persisted_ids"]
    assert applied["sha256_after"] == preview["sha256_after"] == revision(graph, RECORD_JOURNAL)
    assert len(set(applied["persisted_ids"])) == 2

    index = get_graph_index(graph)
    locator = f"{FIRST_JOURNAL}#L6"
    sha = revision(graph, FIRST_JOURNAL)
    preview_one = mutations.update_block(index, locator, persist_id=True, expected_sha256=sha)
    applied_one = mutations.update_block(
        index, locator, persist_id=True, expected_sha256=sha, dry_run=False
    )
    assert applied_one["persisted_id"] == preview_one["persisted_id"]
    assert applied_one["sha256_after"] == preview_one["sha256_after"]
    assert_identities_intact(graph)


# -- concurrency and integrity (review regressions) ----------------------------------


def test_scenario_g_external_edit_between_read_and_write_is_a_conflict(graph: Path) -> None:
    index = get_graph_index(graph)
    reviewed = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP)
    path = graph / RECORD_JOURNAL
    external = read(graph, RECORD_JOURNAL) + "- Γραμμή από εξωτερικό πρόγραμμα\n"
    path.write_bytes(external.encode("utf-8"))

    index = get_graph_index(graph)
    result = mutations.append_blocks(
        index, ID_RECORD, FOLLOW_UP, expected_sha256=reviewed["sha256_before"], dry_run=False
    )
    assert code(result) == "conflict_modified"
    assert read(graph, RECORD_JOURNAL) == external
    stale_block = mutations.update_block(
        index, ID_RECORD, text="x", expected_block_sha256="0" * 64, dry_run=False
    )
    assert code(stale_block) == "conflict_modified" and read(graph, RECORD_JOURNAL) == external

    merged = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)
    assert merged["ok"], "a persisted id without a pinned hash applies to the current content"
    final = read(graph, RECORD_JOURNAL)
    assert final.endswith("- Γραμμή από εξωτερικό πρόγραμμα\n") and "date:: [[2031/03/01]]" in final


def test_external_save_between_byte_check_and_mtime_capture_is_a_conflict(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mtime baseline must belong to the bytes that were verified, not to a later save."""
    index = get_graph_index(graph)
    path = graph / RECORD_JOURNAL
    external = (read(graph, RECORD_JOURNAL) + "- Αποθήκευση από άλλο πρόγραμμα\n").encode("utf-8")
    real_read = mutations._read_bytes
    reads = {"count": 0}

    def read_then_external_save(target: Path) -> bytes:
        data = real_read(target)
        if target == path:
            reads["count"] += 1
            if reads["count"] == 2:  # the commit-time read, already under the page lock
                path.write_bytes(external)
        return data

    monkeypatch.setattr(mutations, "_read_bytes", read_then_external_save)
    result = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)
    assert code(result) == "conflict_modified"
    assert path.read_bytes() == external, "the other program's save must survive"


def test_external_save_just_before_the_rename_is_a_conflict(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    path = graph / RECORD_JOURNAL
    external = (read(graph, RECORD_JOURNAL) + "- Ταυτόχρονη εξωτερική αλλαγή\n").encode("utf-8")
    real_write = mutations._write_checked

    def external_save_then_write(idx: GraphIndex, target: Path, data: bytes, baseline: int) -> None:
        path.write_bytes(external)
        os.utime(path, ns=(baseline + 5_000_000_000, baseline + 5_000_000_000))
        real_write(idx, target, data, baseline)

    monkeypatch.setattr(mutations, "_write_checked", external_save_then_write)
    result = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)
    assert code(result) == "conflict_modified"
    assert path.read_bytes() == external
    leftovers = [p.name for p in (graph / "journals").iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_edit_racing_the_commit_is_detected_under_the_lock(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    path = graph / RECORD_JOURNAL
    external = read(graph, RECORD_JOURNAL) + "- Ταυτόχρονη εξωτερική αλλαγή\n"
    real_guard = write_policy.ensure_graph_write_allowed

    def racing_guard(*args: Any, **kwargs: Any) -> None:
        real_guard(*args, **kwargs)
        path.write_bytes(external.encode("utf-8"))  # another writer wins after our read

    monkeypatch.setattr(mutations, "ensure_graph_write_allowed", racing_guard)
    result = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)
    assert code(result) == "conflict_modified"
    assert read(graph, RECORD_JOURNAL) == external


@needs_cross_process_lock
def test_lock_file_is_kept_after_a_write(graph: Path) -> None:
    """Unlinking the lock file would let two later writers lock different inodes."""
    index = get_graph_index(graph)
    sidecar = graph / "journals" / ".2031_01_12.md.matryca.lock"
    assert mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)["ok"]
    assert sidecar.exists()
    inode = sidecar.stat().st_ino
    assert mutations.append_blocks(get_graph_index(graph), ID_RECORD, FOLLOW_UP, dry_run=False)[
        "ok"
    ]
    assert sidecar.stat().st_ino == inode, "the same lock file is reused, never replaced"
    assert service.graph_overview(get_graph_index(graph))["counts"]["journals"] == 4, (
        "lock files are not pages"
    )


@pytest.mark.integration
@needs_cross_process_lock
def test_three_processes_appending_to_one_file_lose_nothing(graph: Path) -> None:
    labels = [f"Εγγραφή διεργασίας {n}" for n in (1, 2, 3)]
    original = read(graph, RECORD_JOURNAL)
    context = multiprocessing.get_context("spawn")
    with context.Pool(3) as pool:
        outcomes = pool.starmap(
            append_from_another_process, [(str(graph), RECORD_JOURNAL, label) for label in labels]
        )
    assert outcomes == ["applied", "applied", "applied"]
    final = read(graph, RECORD_JOURNAL)
    assert final.startswith(original)
    assert sorted(final[len(original) :].splitlines()) == sorted(f"- {label}" for label in labels)
    assert_identities_intact(graph)


# -- document preservation (review regressions) --------------------------------------


def test_mixed_line_endings_survive_byte_for_byte(tmp_path: Path) -> None:
    original = "- Α\r\n  k:: v\n\t- Β\r\n- Γ\n- Δ\r\n".encode()
    root = build_graph(tmp_path / "g", {"logseq/config.edn": FILES["logseq/config.edn"]})
    (root / "pages").mkdir()
    target = root / "pages" / "mixed.md"
    target.write_bytes(original)
    index = get_graph_index(root)
    sha = revision(root, "pages/mixed.md")

    appended = mutations.append_blocks(
        index, "pages/mixed.md#L1", [{"text": "Νέο"}], expected_sha256=sha, dry_run=False
    )
    assert appended["ok"], appended
    assert target.read_bytes() == "- Α\r\n  k:: v\n\t- Β\r\n\t- Νέο\r\n- Γ\n- Δ\r\n".encode()

    index = get_graph_index(root)
    updated = mutations.update_block(
        index,
        "pages/mixed.md#L1",
        set_properties={"k": "w", "m": "n"},
        expected_sha256=revision(root, "pages/mixed.md"),
        dry_run=False,
    )
    assert updated["ok"], updated
    assert (
        target.read_bytes()
        == "- Α\r\n  k:: w\r\n  m:: n\r\n\t- Β\r\n\t- Νέο\r\n- Γ\n- Δ\r\n".encode()
    )

    index = get_graph_index(root)
    moved = mutations.move_block(
        index, "pages/mixed.md#L6", expected_sha256=revision(root, "pages/mixed.md"), dry_run=False
    )
    assert moved["ok"], moved
    assert (
        target.read_bytes()
        == "- Α\r\n  k:: w\r\n  m:: n\r\n\t- Β\r\n\t- Νέο\r\n- Δ\r\n- Γ\n".encode()
    )


def test_trailing_blank_lines_and_missing_final_newline_are_preserved(tmp_path: Path) -> None:
    root = build_graph(tmp_path / "g", {"logseq/config.edn": FILES["logseq/config.edn"]})
    (root / "pages").mkdir()
    blank = root / "pages" / "blank.md"
    blank.write_bytes("- Α\n\n\n".encode())
    bare = root / "pages" / "bare.md"
    bare.write_bytes("- Α\r\n  k:: v\r\n\t- Β\r\n- Γ".encode())
    bom = root / "pages" / "bom.md"
    bom.write_bytes(b"\xef\xbb\xbf" + "- Α\n- Β\n".encode())
    index = get_graph_index(root)

    assert mutations.append_blocks(index, "blank", [{"text": "Νέο"}], dry_run=False)["ok"]
    assert blank.read_bytes() == "- Α\n\n\n- Νέο\n".encode(), "existing blank lines are not trimmed"

    child = mutations.append_blocks(
        index,
        "pages/bare.md#L1",
        [{"text": "Νέο"}],
        expected_sha256=revision(root, "pages/bare.md"),
        dry_run=False,
    )
    assert child["ok"], child
    assert bare.read_bytes() == "- Α\r\n  k:: v\r\n\t- Β\r\n\t- Νέο\r\n- Γ".encode()
    assert mutations.append_blocks(
        get_graph_index(root), "bare", [{"text": "Τέλος"}], dry_run=False
    )["ok"]
    assert bare.read_bytes() == "- Α\r\n  k:: v\r\n\t- Β\r\n\t- Νέο\r\n- Γ\r\n- Τέλος".encode()

    first = mutations.update_block(
        index,
        "pages/bom.md#L1",
        text="Άλφα",
        expected_sha256=revision(root, "pages/bom.md"),
        dry_run=False,
    )
    assert first["ok"], first
    assert bom.read_bytes() == b"\xef\xbb\xbf" + "- Άλφα\n- Β\n".encode()


# -- second review: identity, cross-process ids, structure, in-place edits -----------


def test_wrapped_or_padded_locators_need_a_revision_too(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    for ref in (
        f"(({RECORD_JOURNAL}#L11))",
        f"  (({RECORD_JOURNAL}#L11))  ",
        f"(( {RECORD_JOURNAL}#L11 ))",
        f" {RECORD_JOURNAL}#L11 ",
    ):
        assert (
            code(mutations.update_block(index, ref, text="x", dry_run=False)) == "revision_required"
        ), ref
        assert (
            code(mutations.append_blocks(index, ref, [{"text": "x"}], dry_run=False))
            == "revision_required"
        ), ref
        assert code(mutations.move_block(index, ref, dry_run=False)) == "revision_required", ref
        assert (
            code(mutations.move_block(index, ID_RECORD, new_parent=ref, dry_run=False))
            == "revision_required"
        ), ref
    assert tree_digest(graph) == before
    wrapped = mutations.update_block(
        index,
        f"(({RECORD_JOURNAL}#L11))",
        set_properties={"status": "ok"},
        expected_sha256=revision(graph, RECORD_JOURNAL),
    )
    assert wrapped["ok"], "with the document revision the wrapped form resolves like the plain one"
    assert mutations.update_block(index, f"(({ID_RECORD}))", set_properties={"status": "ok"})["ok"]


def test_identical_blocks_are_not_told_apart_by_block_hash(tmp_path: Path) -> None:
    root = build_graph(tmp_path / "g", {"logseq/config.edn": FILES["logseq/config.edn"]})
    (root / "pages").mkdir()
    page = root / "pages" / "πρότυπο.md"
    page.write_bytes("- Συμβάν Α\n  - Συνέχεια\n- Συμβάν Β\n  - Συνέχεια\n".encode())
    index = get_graph_index(root)
    locator = "pages/πρότυπο.md#L2"
    seen = service.get_block(index, locator, include=["ancestors"])["block"]
    assert seen["ancestors"][0]["heading"] == "Συμβάν Α"
    doc_sha, block_sha = seen["document"]["sha256"], seen["sha256"]

    reordered = "- Συμβάν Β\n  - Συνέχεια\n- Συμβάν Α\n  - Συνέχεια\n".encode()
    page.write_bytes(reordered)
    index = get_graph_index(root)
    now = service.get_block(index, locator, include=["ancestors"])["block"]
    assert now["sha256"] == block_sha and now["ancestors"][0]["heading"] == "Συμβάν Β", (
        "same locator, same block hash, different logical block"
    )

    only_block_hash = mutations.update_block(
        index,
        locator,
        set_properties={"date": "[[2031/05/01]]"},
        expected_block_sha256=block_sha,
        dry_run=False,
    )
    assert code(only_block_hash) == "revision_required"
    with_document = mutations.update_block(
        index,
        locator,
        set_properties={"date": "[[2031/05/01]]"},
        expected_sha256=doc_sha,
        expected_block_sha256=block_sha,
        dry_run=False,
    )
    assert code(with_document) == "conflict_modified"
    assert page.read_bytes() == reordered


@pytest.mark.integration
@needs_cross_process_lock
def test_two_processes_cannot_commit_the_same_new_id_to_different_files(graph: Path) -> None:
    context = multiprocessing.get_context("spawn")
    barrier, results = context.Barrier(2), context.Queue()
    workers = [
        context.Process(
            target=append_with_id_when_released, args=(str(graph), target, NEW_ID, barrier, results)
        )
        for target in (FIRST_JOURNAL, RECORD_JOURNAL)
    ]
    for worker in workers:
        worker.start()
    outcomes = sorted(results.get(timeout=120) for _ in workers)
    for worker in workers:
        worker.join(timeout=60)
    assert outcomes == ["applied", "id_conflict"]
    index = GraphIndex(graph)
    index.refresh()
    assert len(index.blocks_with_id(NEW_ID)) == 1 and index.duplicate_ids() == {}
    assert (graph / mutations.GRAPH_ID_LOCK_NAME).exists()
    assert service.graph_overview(index)["counts"]["journals"] == 4


def test_moved_subtree_really_ends_up_under_the_requested_parent(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    sha = revision(graph, RECORD_JOURNAL)
    before_outline = service.read_pages(index, refs=[RECORD_JOURNAL], content="outline")["items"][
        0
    ]["outline"]
    assert [c["heading"] for c in before_outline[0]["children"]] == [
        "### Σχόλια",
        "Συνέχεια",
        "Συνέχεια",
    ]

    # A move that would land the block beside its target instead of under it is refused.
    real_indent = mutations._child_indent
    monkeypatch.setattr(
        mutations,
        "_child_indent",
        lambda doc, parent: mutations._leading(doc.lines[parent.line_start - 1]),
    )
    wrong = mutations.move_block(
        index,
        f"{RECORD_JOURNAL}#L14",
        new_parent=f"{RECORD_JOURNAL}#L8",
        expected_sha256=sha,
        dry_run=False,
    )
    assert code(wrong) == "result_validation_failed"
    assert revision(graph, RECORD_JOURNAL) == sha
    monkeypatch.setattr(mutations, "_child_indent", real_indent)

    moved = mutations.move_block(
        index,
        f"{RECORD_JOURNAL}#L14",
        new_parent=f"{RECORD_JOURNAL}#L8",
        expected_sha256=sha,
        dry_run=False,
    )
    assert moved["ok"] and moved["applied"], moved
    outline = service.read_pages(get_graph_index(graph), refs=[RECORD_JOURNAL], content="outline")[
        "items"
    ][0]["outline"]
    record = outline[0]
    assert [c["heading"] for c in record["children"]] == ["### Σχόλια", "Συνέχεια"]
    comments = record["children"][0]
    assert [c["heading"] for c in comments["children"]] == [f"(({ID_HIGHLIGHT}))", "Συνέχεια"]
    arrived = comments["children"][1]
    assert arrived["dates"]["block_date"] == ["2031-02-10"], "its property travelled with it"
    assert [c["heading"] for c in arrived["children"]] == ["Πολύ μεταγενέστερη εξέλιξη."]
    assert record["children"][1]["dates"]["block_date"] == ["2031-01-14"], (
        "the sibling is untouched"
    )
    assert outline[1]["heading"].startswith("Άσχετη σημείωση")


def test_appended_children_join_the_right_parent_and_leave_the_tree_alone(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    sha = revision(graph, RECORD_JOURNAL)

    def shape(root: Path) -> list[tuple[int, str, list[str]]]:
        fresh = GraphIndex(root)
        fresh.refresh()
        doc = fresh.document(RECORD_JOURNAL)
        assert doc is not None
        return [(b.depth, doc.first_line(b), [p.key for p in b.properties]) for b in doc.blocks]

    before = shape(graph)
    # An append that would attach the new blocks one level too shallow is refused.
    real_indent = mutations._child_indent
    monkeypatch.setattr(
        mutations,
        "_child_indent",
        lambda doc, parent: mutations._leading(doc.lines[parent.line_start - 1]),
    )
    wrong = mutations.append_blocks(
        index, f"{RECORD_JOURNAL}#L11", FOLLOW_UP, expected_sha256=sha, dry_run=False
    )
    assert code(wrong) == "result_validation_failed"
    assert revision(graph, RECORD_JOURNAL) == sha
    monkeypatch.setattr(mutations, "_child_indent", real_indent)

    done = mutations.append_blocks(
        index, f"{RECORD_JOURNAL}#L11", FOLLOW_UP, expected_sha256=sha, dry_run=False
    )
    assert done["ok"] and done["applied"], done
    after = shape(graph)
    new = [(2, "Συνέχεια", ["date"]), (3, "Νέα εξέλιξη δοκιμής", [])]
    assert after == [*before[:6], *new, *before[6:]], (
        "existing blocks keep depth, order and properties"
    )
    parent = service.get_block(
        get_graph_index(graph), f"{RECORD_JOURNAL}#L11", include=["children"]
    )["block"]
    assert [c["heading"] for c in parent["children"]] == [
        "Μεταγενέστερη εξέλιξη, βλέπε [[2031/01/10]].",
        "Συνέχεια",
    ]


def test_property_edits_happen_in_place_without_regrouping_lines(tmp_path: Path) -> None:
    root = build_graph(tmp_path / "g", {"logseq/config.edn": FILES["logseq/config.edn"]})
    (root / "pages").mkdir()
    page = root / "pages" / "ανάμεικτο.md"
    original = [
        "- Τίτλος block",
        "  k1:: α",
        "  σώμα πρώτο",
        "  k2:: β",
        "  σώμα δεύτερο",
        "\t- παιδί",
        "\t  k1:: παιδιού",
        "- άλλο block",
    ]
    page.write_bytes(("\n".join(original) + "\n").encode())
    rel = "pages/ανάμεικτο.md"
    index = get_graph_index(root)

    changed = mutations.update_block(
        index,
        f"{rel}#L1",
        set_properties={"k1": "ω", "k3": "νέο"},
        expected_sha256=revision(root, rel),
        dry_run=False,
    )
    assert changed["ok"] and changed["applied"], changed
    lines = page.read_bytes().decode().rstrip("\n").split("\n")
    inserted = [n for n, line in enumerate(lines) if line == "  k3:: νέο"]
    assert len(inserted) == 1
    assert PROPERTY_AT(lines[inserted[0] - 1]), (
        "a new property goes right after an existing property"
    )
    without_new = lines[: inserted[0]] + lines[inserted[0] + 1 :]
    assert without_new == ["- Τίτλος block", "  k1:: ω", *original[2:]], (
        "every other line keeps its position; only the k1 line changed"
    )

    index = get_graph_index(root)
    removed = mutations.update_block(
        index,
        f"{rel}#L1",
        remove_properties=["k3"],
        expected_sha256=revision(root, rel),
        dry_run=False,
    )
    assert removed["ok"] and removed["removed_properties"] == ["k3"]
    assert page.read_bytes().decode().rstrip("\n").split("\n") == [
        "- Τίτλος block",
        "  k1:: ω",
        *original[2:],
    ]

    index = get_graph_index(root)
    retitled = mutations.update_block(
        index,
        f"{rel}#L1",
        text="Νέος τίτλος\nνέο σώμα",
        expected_sha256=revision(root, rel),
        dry_run=False,
    )
    assert retitled["ok"], retitled
    final = page.read_bytes().decode().rstrip("\n").split("\n")
    assert final[0] == "- Νέος τίτλος" and final[1] == "  k1:: ω" and "  νέο σώμα" in final
    assert final[-3:] == original[-3:], "children and later blocks are untouched"
    assert_identities_intact(root)


def PROPERTY_AT(line: str) -> bool:  # noqa: N802 - reads as a predicate in the assertion above
    return "::" in line


# -- third review: property-name normalisation, locking availability -----------------


def test_property_names_compare_the_same_way_for_reads_and_writes(tmp_path: Path) -> None:
    root = build_graph(tmp_path / "g", {"logseq/config.edn": FILES["logseq/config.edn"]})
    (root / "pages").mkdir()
    rel = "pages/ονόματα.md"
    page = root / rel
    page.write_bytes(
        "- Εγγραφή\n  Record_Date:: [[2031/05/01]]\n  ID:: 12345678-1234-4234-8234-123456789abc\n- Άλλη\n".encode()
    )
    index = get_graph_index(root)

    for name in ("record-date", "record_date", "RECORD_DATE", " Record-Date "):
        found = service.query_blocks(index, {"property": {"name": name}})
        assert [i["lines"]["start"] for i in found["items"]] == [1], name
    dated = service.query_blocks(
        index, {"block_date": {"property": "record-date", "on": "2031-05-01"}}
    )
    assert dated["total"] == 1
    assert service.get_block(index, NEW_ID)["block"]["heading"] == "Εγγραφή", "ID:: is the block id"
    assert service.graph_overview(index)["block_property_keys"] == {"record-date": 1, "id": 1}

    updated = mutations.update_block(
        index, NEW_ID, set_properties={"record-date": "[[2031/06/01]]"}, dry_run=False
    )
    assert updated["ok"] and updated["applied"], updated
    assert page.read_bytes().decode().split("\n")[:3] == [
        "- Εγγραφή",
        "  Record_Date:: [[2031/06/01]]",
        "  ID:: 12345678-1234-4234-8234-123456789abc",
    ], "the existing line is updated in its original spelling; no second property appears"

    index = get_graph_index(root)
    for other_spelling in ("ID", "Id", "id"):
        assert (
            code(mutations.update_block(index, NEW_ID, set_properties={other_spelling: NEW_ID}))
            == "invalid_property"
        )
        assert (
            code(mutations.update_block(index, NEW_ID, remove_properties=[other_spelling]))
            == "invalid_property"
        )
    twice = [{"text": "x", "properties": {"record_date": "a", "record-date": "b"}}]
    assert code(mutations.append_blocks(index, NEW_ID, twice)) == "invalid_property"
    assert (
        code(mutations.create_page(index, title="Νέα", properties={"ID": NEW_ID}))
        == "invalid_property"
    )
    assert (
        code(mutations.append_blocks(index, rel, [{"text": "x", "properties": {"ID": NEW_ID}}]))
        == "invalid_property"
    ), "an id in any spelling must still be unique"

    removed = mutations.update_block(
        index, NEW_ID, remove_properties=["record-date"], dry_run=False
    )
    assert removed["ok"] and removed["removed_properties"] == ["record-date"]
    assert (
        page.read_bytes().decode()
        == "- Εγγραφή\n  ID:: 12345678-1234-4234-8234-123456789abc\n- Άλλη\n"
    )
    assert_identities_intact(root)


def test_id_creating_writes_are_refused_without_reliable_cross_process_locking(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    with_id = [{"text": "Με ταυτότητα", "properties": {"id": NEW_ID}}]
    locator_sha = revision(graph, RECORD_JOURNAL)

    def attempts() -> list[dict[str, Any]]:
        return [
            mutations.append_blocks(index, ID_RECORD, with_id, dry_run=False),
            mutations.append_blocks(
                index, ID_RECORD, [{"text": "x", "persist_id": True}], dry_run=False
            ),
            mutations.create_page(index, title="Νέα σελίδα", blocks=with_id, dry_run=False),
            mutations.update_block(
                index,
                f"{RECORD_JOURNAL}#L11",
                persist_id=True,
                expected_sha256=locator_sha,
                dry_run=False,
            ),
        ]

    # No fcntl.flock, as on native Windows: the lock helper would only coordinate in-process.
    monkeypatch.setattr(mutations, "flock_available", lambda: False)
    assert not mutations.cross_process_locking_reliable()
    for result in attempts():
        assert code(result) == "id_lock_unavailable", result
    assert tree_digest(graph) == before
    preview = mutations.append_blocks(index, ID_RECORD, with_id)
    assert (
        preview["ok"]
        and preview["dry_run"]
        and "no reliable cross-process file lock" in preview["warning"]
    )
    assert tree_digest(graph) == before
    monkeypatch.undo()

    # Degraded locking explicitly allowed: flock failures would be ignored, so same refusal.
    monkeypatch.delenv("MATRYCA_READ_ONLY", raising=False)
    monkeypatch.setenv("MATRYCA_ALLOW_FLOCK_DEGRADATION", "true")
    for result in attempts():
        assert code(result) == "id_lock_unavailable", result
    assert tree_digest(graph) == before
    without_id = mutations.append_blocks(
        index, ID_RECORD, [{"text": "Χωρίς ταυτότητα"}], dry_run=False
    )
    assert without_id["ok"] and without_id["applied"], "writes that add no id are unaffected"
    assert service.graph_overview(get_graph_index(graph))["cross_process_locking"] is False

    monkeypatch.delenv("MATRYCA_ALLOW_FLOCK_DEGRADATION")
    overview_revision = revision(graph, RECORD_JOURNAL)
    # What follows depends on the platform: native Windows has no fcntl.flock at all.
    reliable = flock_available()
    overview = service.graph_overview(get_graph_index(graph))
    assert overview["cross_process_locking"] is reliable
    final = mutations.append_blocks(get_graph_index(graph), ID_RECORD, with_id, dry_run=False)
    if reliable:
        assert final["ok"] and final["applied"], final
    else:
        assert code(final) == "id_lock_unavailable"
        assert revision(graph, RECORD_JOURNAL) == overview_revision
