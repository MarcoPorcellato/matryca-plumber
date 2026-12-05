# ruff: noqa: E501 - long schema descriptions and literal fixtures read better unwrapped
"""Mutation tests for ``src.graph.access``: previews, localized writes, guards."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from src.graph.access import mutations, service
from src.graph.access.index import get_graph_index, reset_graph_indexes_for_tests
from src.graph.safety import write_policy

from tests.graph_access_support import (
    FILES,
    ID_HIGHLIGHT,
    ID_RECORD,
    RECORD_TYPE,
    build_graph,
    tree_digest,
)

RECORD_JOURNAL = "journals/2031_01_12.md"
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
    expected = lines[:16] + added + lines[16:]
    assert read(graph, RECORD_JOURNAL) == "\n".join(expected)
    after_tree = tree_digest(graph)
    assert {k for k in after_tree if after_tree[k] != before_tree.get(k)} == {RECORD_JOURNAL}
    assert set(after_tree) == set(before_tree), "no lock, temp or backup files may be left behind"

    index = get_graph_index(graph)
    records = service.query_blocks(
        index, {"property": {"name": "type", "op": "references", "value": RECORD_TYPE}}
    )
    assert records["total"] == 3, "the record must not be duplicated"
    new = service.query_blocks(index, {"block_date": {"on": "2031-03-01"}}, include=["ancestors"])
    assert new["items"][0]["ancestors"][0]["id"]["persisted"] == ID_RECORD
    assert new["items"][0]["id"]["persisted"] is None, "no id:: is added unless asked for"


def test_append_follows_tab_indentation_and_appends_to_page_end(graph: Path) -> None:
    index = get_graph_index(graph)
    tabbed = mutations.append_blocks(
        index, "journals/2031_02_03.md#L4", [{"text": "Παιδί"}], dry_run=False
    )
    assert tabbed["ok"]
    assert read(graph, "journals/2031_02_03.md").endswith(f"(({ID_RECORD})).\n\t- Παιδί\n")
    top = mutations.append_blocks(
        get_graph_index(graph),
        "2031-01-10",
        [{"text": "Γραμμή 1\nΓραμμή 2", "properties": {"κατάσταση": "νέο"}}],
        dry_run=False,
    )
    assert top["ok"] and top["parent"] is None
    assert read(graph, "journals/2031_01_10.md") == (
        FILES["journals/2031_01_10.md"] + "- Γραμμή 1\n  κατάσταση:: νέο\n  Γραμμή 2\n"
    )


def test_append_refuses_unbulleted_parent_and_unknown_targets(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    cases = [
        ("journals/2031_01_10.md#L1", "unbulleted_block_has_no_children"),
        ("2031-06-01", "journal_missing"),
        ("Δεν υπάρχει", "target_not_found"),
        ("../../etc/passwd", "target_not_found"),
        ("journals/2031_01_12.md#L2", "target_not_found"),
    ]
    for target, code in cases:
        result = mutations.append_blocks(index, target, [{"text": "x"}], dry_run=False)
        assert not result["ok"] and result["error"]["code"] == code, target
    bad_blocks: list[Any] = [
        [],
        [{"text": ""}],
        [{"text": "α\n- β"}],
        [{"text": "α", "properties": {"κλειδί με κενό": "x"}}],
        [{"text": "α", "properties": {"k": "γραμμή\nδεύτερη"}}],
        [{"text": "α", "properties": {"id": ID_RECORD}}],
        [{"text": "α", "extra": 1}],
    ]
    for blocks in bad_blocks:
        result = mutations.append_blocks(index, ID_RECORD, blocks, dry_run=False)
        assert not result["ok"] and result["error"]["code"] in {
            "invalid_block",
            "invalid_property",
        }, blocks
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


def test_update_block_on_unbulleted_first_block_and_multiline_text(graph: Path) -> None:
    index = get_graph_index(graph)
    first = mutations.update_block(
        index, "journals/2031_01_10.md#L1", set_properties={"status": "ok"}, dry_run=False
    )
    assert first["ok"]
    assert read(graph, "journals/2031_01_10.md").split("\n")[4:7] == [
        "description:: Συνθετική εγγραφή για έλεγχο ανάκτησης",
        "status:: ok",
        "- ### Κείμενο",
    ]
    quote = mutations.update_block(
        get_graph_index(graph),
        "journals/2031_01_10.md#L8",
        text="**Πρόσωπο Α:**\n> Μία μόνο γραμμή.",
        dry_run=False,
    )
    assert quote["ok"]
    assert read(graph, "journals/2031_01_10.md").split("\n")[7:10] == [
        "\t- **Πρόσωπο Α:**",
        "\t  > Μία μόνο γραμμή.",
        "\t- **Πρόσωπο Β:**",
    ]


def test_ids_are_persisted_only_on_explicit_request(graph: Path) -> None:
    index = get_graph_index(graph)
    target = "journals/2031_01_12.md#L11"
    untouched = mutations.update_block(index, target, set_properties={"note": "x"})
    assert untouched["persisted_id"] is None and "id::" not in untouched["diff"]
    persisted = mutations.update_block(index, target, persist_id=True, dry_run=False)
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
    refused = mutations.update_block(index, new_id, remove_properties=["id"], dry_run=False)
    assert refused["error"]["code"] == "invalid_property"
    with_id = mutations.append_blocks(
        index, RECORD_JOURNAL, [{"text": "Με ταυτότητα", "persist_id": True}], dry_run=False
    )
    assert len(with_id["persisted_ids"]) == 1


def test_create_page_and_journal_never_replace_existing_files(graph: Path) -> None:
    index = get_graph_index(graph)
    before = tree_digest(graph)
    for kwargs, code in [
        ({"title": "δοκιμαστικη αποφαση"}, "already_exists"),
        ({"title": "99/2031"}, "already_exists"),
        ({"journal_date": "2031-01-10"}, "already_exists"),
        ({"journal_date": "2031-02-05"}, "already_exists"),
        ({"title": "2031/09/09"}, "invalid_parameter"),
        ({"title": "α", "journal_date": "2031-09-09"}, "invalid_parameter"),
        ({"journal_date": "09/09/2031"}, "invalid_date"),
    ]:
        result = mutations.create_page(index, dry_run=False, **kwargs)  # type: ignore[arg-type]
        assert not result["ok"] and result["error"]["code"] == code, kwargs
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
    moved = mutations.move_block(
        index, "journals/2031_01_12.md#L14", new_parent="journals/2031_01_12.md#L8", dry_run=False
    )
    assert moved["ok"] and moved["moved_lines"] == 3
    assert read(graph, RECORD_JOURNAL).split("\n") == [
        *original[:10],
        "    - Συνέχεια",
        "      date:: [[2031/02/10]]",
        "      - Πολύ μεταγενέστερη εξέλιξη.",
        *original[10:13],
        *original[16:],
    ]
    index = get_graph_index(graph)
    to_top = mutations.move_block(index, "journals/2031_01_12.md#L11", dry_run=False)
    assert to_top["ok"] and read(graph, RECORD_JOURNAL).rstrip("\n").split("\n")[-3:] == [
        "- Συνέχεια",
        "  date:: [[2031/02/10]]",
        "  - Πολύ μεταγενέστερη εξέλιξη.",
    ]
    index = get_graph_index(graph)
    assert (
        mutations.move_block(index, ID_RECORD, new_parent="journals/2031_01_12.md#L8")["error"][
            "code"
        ]
        == "unsupported_move"
    )
    assert (
        mutations.move_block(index, ID_RECORD, new_parent=ID_HIGHLIGHT)["error"]["code"]
        == "cross_document_move_not_supported"
    )
    assert (
        mutations.move_block(index, "journals/2031_01_10.md#L1")["error"]["code"]
        == "unsupported_move"
    )


def test_line_endings_and_missing_final_newline_are_preserved(tmp_path: Path) -> None:
    root = build_graph(
        tmp_path / "g",
        {
            "logseq/config.edn": FILES["logseq/config.edn"],
            "pages/crlf.md": "- Α\r\n  k:: v\r\n\t- Β\r\n- Γ",
        },
    )
    index = get_graph_index(root)
    result = mutations.append_blocks(index, "pages/crlf.md#L1", [{"text": "Νέο"}], dry_run=False)
    assert result["ok"]
    assert (
        root / "pages" / "crlf.md"
    ).read_bytes() == "- Α\r\n  k:: v\r\n\t- Β\r\n\t- Νέο\r\n- Γ".encode()


def test_scenario_f_read_only_rejects_every_mutation_and_leaves_bytes_unchanged(
    graph: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MATRYCA_READ_ONLY", "true")
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    index = get_graph_index(graph)
    before = tree_digest(graph)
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
        mutations.update_block(index, "journals/2031_01_12.md#L11", persist_id=True, dry_run=False),
        mutations.move_block(
            index,
            "journals/2031_01_12.md#L14",
            new_parent="journals/2031_01_12.md#L8",
            dry_run=False,
        ),
    ]
    for result in attempts:
        assert not result["ok"] and result["error"]["code"] == "graph_read_only", result
    assert tree_digest(graph) == before
    preview = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP)
    assert (
        preview["ok"]
        and preview["dry_run"]
        and preview["read_only"]
        and "+  - Συνέχεια" in preview["diff"]
    )
    assert tree_digest(graph) == before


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
    assert not result["ok"] and result["error"]["code"] == "conflict_modified"
    assert read(graph, RECORD_JOURNAL) == external

    stale_block = mutations.update_block(
        index, ID_RECORD, text="x", expected_block_sha256="0" * 64, dry_run=False
    )
    assert (
        stale_block["error"]["code"] == "conflict_modified"
        and read(graph, RECORD_JOURNAL) == external
    )

    merged = mutations.append_blocks(index, ID_RECORD, FOLLOW_UP, dry_run=False)
    assert merged["ok"], "without a pinned hash the change applies to the current content"
    final = read(graph, RECORD_JOURNAL)
    assert final.endswith("- Γραμμή από εξωτερικό πρόγραμμα\n") and "date:: [[2031/03/01]]" in final


def test_scenario_g_edit_racing_the_commit_is_detected_under_the_lock(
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
    assert not result["ok"] and result["error"]["code"] == "conflict_modified"
    assert read(graph, RECORD_JOURNAL) == external
    assert sorted(p.name for p in (graph / "journals").iterdir()) == sorted(
        k.split("/")[1] for k in FILES if k.startswith("journals/")
    )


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
