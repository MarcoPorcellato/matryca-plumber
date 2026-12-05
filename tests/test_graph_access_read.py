# ruff: noqa: E501 - long schema descriptions and literal fixtures read better unwrapped
"""Read-side tests for ``src.graph.access``: layout, index, queries, navigation."""

from __future__ import annotations

import os
import threading
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from src.graph.access import mutations, service
from src.graph.access.index import GraphIndex, get_graph_index, reset_graph_indexes_for_tests
from src.graph.access.layout import GraphLayout, JournalDateFormat
from src.graph.access.textnorm import TextMatcher, fold

from tests.graph_access_support import (
    FILES,
    ID_DECISION,
    ID_HIGHLIGHT,
    ID_RECORD,
    RECORD_TYPE,
    TAG_ALPHA,
    build_graph,
    tree_digest,
)


@pytest.fixture(autouse=True)
def _fresh_indexes() -> None:
    reset_graph_indexes_for_tests()


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    return build_graph(tmp_path / "graph")


def refs(result: dict[str, Any]) -> list[str]:
    assert result["ok"], result
    return [item["ref"] for item in result["items"]]


RECORDS = {"property": {"name": "type", "op": "references", "value": RECORD_TYPE}}


# -- text and layout -------------------------------------------------------------


def test_fold_ignores_greek_accents_case_and_final_sigma() -> None:
    assert fold("Διατροφή") == fold("ΔΙΑΤΡΟΦΗ") == fold("διατροφη")
    assert fold("Απόφασης") == fold("ΑΠΟΦΑΣΗΣ")
    assert TextMatcher("διατροφη").search("για τη ΔΙΑΤΡΟΦΉ του")
    assert not TextMatcher("διατροφη", "exact").search("Διατροφή")


@pytest.mark.parametrize(
    ("pattern", "text"),
    [
        ("yyyy/MM/dd", "2031/01/09"),
        ("yyyy_MM_dd", "2031_01_09"),
        ("MMM do, yyyy", "Jan 9th, 2031"),
        ("do MMM yyyy", "9th Jan 2031"),
        ("MMMM do, yyyy", "January 9th, 2031"),
        ("EEE, dd-MM-yyyy", "Thu, 09-01-2031"),
        ("EEEE, yyyy/MM/dd", "Thursday, 2031/01/09"),
    ],
)
def test_journal_date_formats_round_trip(pattern: str, text: str) -> None:
    fmt = JournalDateFormat.compile(pattern)
    assert fmt.format(date(2031, 1, 9)) == text
    assert fmt.parse(text) == date(2031, 1, 9)
    assert fmt.parse("not a date") is None


def test_layout_reads_configured_directories_and_formats(tmp_path: Path) -> None:
    root = build_graph(
        tmp_path / "g",
        {
            "logseq/config.edn": '{:pages-directory "notes" :journals-directory "daily"\n'
            ' :journal/page-title-format "MMM do, yyyy" :journal/file-name-format "yyyy-MM-dd"}',
            "daily/2031-03-04.md": "- Σημείωση ημέρας [[Θέμα]]\n",
            "notes/Θέμα.md": "- Περιεχόμενο\n",
            "pages/ignored.md": "- not part of this graph's pages directory\n",
        },
    )
    index = get_graph_index(root)
    assert index.layout.pages_dir == "notes" and index.layout.journals_dir == "daily"
    assert [d.rel_path for d in index.documents()] == ["daily/2031-03-04.md", "notes/Θέμα.md"]
    journal = index.resolve_document("Mar 4th, 2031")
    assert journal is not None and journal.journal_date == date(2031, 3, 4)
    assert index.resolve_document("2031-03-04") is journal
    backlinks = service.get_references(index, "Θέμα", direction="incoming")
    assert [i["document"]["path"] for i in backlinks["incoming"]] == ["daily/2031-03-04.md"]


def test_layout_defaults_without_config(tmp_path: Path) -> None:
    (tmp_path / "journals").mkdir()
    (tmp_path / "journals" / "2031_01_09.md").write_text("- x\n", encoding="utf-8")
    layout = GraphLayout.discover(tmp_path)
    assert not layout.config_found and layout.warnings
    assert layout.journal_title(date(2031, 1, 9)) == "Jan 9th, 2031"
    assert layout.journal_date_for_relpath("journals/2031_01_09.md") == date(2031, 1, 9)


# -- index -----------------------------------------------------------------------


def test_index_models_first_block_nesting_and_identity(graph: Path) -> None:
    index = get_graph_index(graph)
    first = index.document("journals/2031_01_10.md")
    assert first is not None and first.journal_date == date(2031, 1, 10)
    pre = first.blocks[0]
    assert pre.is_pre_block and not pre.bulleted and pre.persisted_id is None
    assert [p.key for p in pre.properties] == ["type", "date", "tags", "description"]
    assert [(p.key, p.line) for p in first.page_properties][:2] == [("type", 2), ("date", 3)]
    quote = first.blocks[2]
    assert (quote.line_start, quote.line_end, quote.depth) == (7, 9, 1)
    assert "Δεύτερη γραμμή με τόνους: άέήίόύώ." in first.own_text(quote)

    second = index.document("journals/2031_01_12.md")
    assert second is not None
    record = second.blocks[0]
    assert record.persisted_id == ID_RECORD and record.bulleted and not record.is_pre_block
    assert (record.line_start, record.line_end, record.subtree_end) == (1, 7, 16)
    assert record.refs.attachments == ("assets/decision_1.pdf",)
    assert [second.blocks[i].depth for i in record.children] == [1, 1, 1]
    assert (
        second.subtree_text(record).splitlines()
        == FILES["journals/2031_01_12.md"].splitlines()[:16]
    )


def test_reads_do_not_change_the_graph_and_do_not_persist_ids(graph: Path) -> None:
    before = tree_digest(graph)
    index = get_graph_index(graph)
    service.graph_overview(index)
    service.read_pages(index, date_from="2031-01-01", date_to="2031-12-31", content="outline")
    service.query_blocks(index, RECORDS, detail="full", include=["subtree", "ancestors"])
    service.get_references(index, "99/2031")
    assert tree_digest(graph) == before
    assert sorted(p.name for p in graph.iterdir()) == ["assets", "journals", "logseq", "pages"]


def test_index_sees_external_edits_new_files_and_deletions(graph: Path) -> None:
    index = get_graph_index(graph)
    generation = index.generation
    target = graph / "journals" / "2031_02_05.md"
    target.write_text("- Νέα γραμμή από άλλο πρόγραμμα\n", encoding="utf-8")
    (graph / "journals" / "2031_03_01.md").write_text("- Καινούργια ημέρα\n", encoding="utf-8")
    (graph / "journals" / "2031_02_03.md").unlink()
    index = get_graph_index(graph)
    assert index.generation > generation
    assert index.last_stats.parsed == 2 and index.last_stats.removed == 1
    assert refs(service.query_blocks(index, {"text": "αλλο προγραμμα"})) == [
        "journals/2031_02_05.md#L1"
    ]
    assert index.journal(date(2031, 2, 3)) is None and index.journal(date(2031, 3, 1)) is not None
    assert get_graph_index(graph).last_stats.parsed == 0


def test_index_skips_symlinks_and_reports_undecodable_files(graph: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("- μυστικό εκτός γραφήματος\n", encoding="utf-8")
    os.symlink(outside, graph / "pages" / "link.md")
    (graph / "pages" / "broken.md").write_bytes(b"- \xff\xfe invalid utf-8\n")
    index = get_graph_index(graph)
    assert index.document("pages/link.md") is None and index.last_stats.skipped_symlinks == 1
    overview = service.graph_overview(index)
    assert overview["diagnostics"]["unparsed_documents"] == [
        {"path": "pages/broken.md", "reason": "invalid_utf8"}
    ]
    assert refs(service.query_blocks(index, {"text": "μυστικό"})) == []


def test_malformed_markdown_is_indexed_without_error(tmp_path: Path) -> None:
    root = build_graph(
        tmp_path / "g",
        {
            "logseq/config.edn": FILES["logseq/config.edn"],
            "pages/odd.md": "no bullet at all\n\t\t- orphan deep child\n- ok\n  key::\n```\n- inside fence\n",
        },
    )
    index = get_graph_index(root)
    assert index.document("pages/odd.md") is not None
    assert service.read_pages(index, refs=["odd"])["items"][0]["markdown"].startswith("no bullet")


# -- journals ----------------------------------------------------------------------


def test_list_journals_is_chronological_and_marks_missing_and_empty(graph: Path) -> None:
    index = get_graph_index(graph)
    listing = service.list_pages(index, kind="journal")
    assert [i["journal_date"] for i in listing["items"]] == [
        "2031-01-10", "2031-01-12", "2031-02-03", "2031-02-05",
    ]  # fmt: skip
    assert [i["status"] for i in listing["items"]] == ["ok", "ok", "ok", "empty"]
    window = service.list_pages(
        index,
        kind="journal",
        date_from="2031-01-10",
        date_to="2031-01-12",
        include_missing_dates=True,
    )
    assert [(i["journal_date"], i["status"]) for i in window["items"]] == [
        ("2031-01-10", "ok"), ("2031-01-11", "missing"), ("2031-01-12", "ok"),
    ]  # fmt: skip
    newest = service.list_pages(index, kind="journal", descending=True, limit=1)
    assert newest["items"][0]["journal_date"] == "2031-02-05" and newest["next_cursor"] == "1"


def test_read_pages_distinguishes_missing_from_empty_and_accepts_any_date_form(graph: Path) -> None:
    index = get_graph_index(graph)
    result = service.read_pages(index, refs=["2031/01/10", "2031-01-11", "2031_02_05", "99/2031"])
    statuses = [(i.get("path"), i["status"]) for i in result["items"]]
    assert statuses == [
        ("journals/2031_01_10.md", "ok"),
        ("journals/2031_01_11.md", "missing"),
        ("journals/2031_02_05.md", "empty"),
        ("pages/Δοκιμαστική Απόφαση.md", "ok"),
    ]
    assert result["items"][0]["markdown"] == FILES["journals/2031_01_10.md"].rstrip("\n")


def test_read_pages_paginates_a_date_range_without_losing_lines(graph: Path) -> None:
    index = get_graph_index(graph)
    collected: dict[str, list[str]] = {}
    cursor: str | None = None
    calls = 0
    while True:
        page = service.read_pages(
            index, date_from="2031-01-01", date_to="2031-01-31", max_chars=200, cursor=cursor
        )
        assert page["ok"]
        calls += 1
        for item in page["items"]:
            collected.setdefault(item["path"], []).extend(item["markdown"].split("\n"))
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert calls > 2
    for rel in ("journals/2031_01_10.md", "journals/2031_01_12.md"):
        assert collected[rel] == FILES[rel].rstrip("\n").split("\n")


def test_outline_preserves_hierarchy_order_and_properties(graph: Path) -> None:
    index = get_graph_index(graph)
    outline = service.read_pages(index, refs=["2031-01-12"], content="outline")["items"][0][
        "outline"
    ]
    record = outline[0]
    assert record["id"]["persisted"] == ID_RECORD
    assert [c["heading"] for c in record["children"]] == ["### Σχόλια", "Συνέχεια", "Συνέχεια"]
    assert record["children"][1]["dates"]["block_date"] == ["2031-01-14"]
    assert record["children"][0]["children"][0]["references"]["blocks"] == [ID_HIGHLIGHT]
    shallow = service.read_pages(index, refs=["2031-01-12"], content="outline", max_depth=0)
    assert "children" not in shallow["items"][0]["outline"][0]


# -- structured queries ---------------------------------------------------------------


def test_scenario_a_records_by_type_and_tag_with_hierarchy_dates_and_documents(graph: Path) -> None:
    index = get_graph_index(graph)
    query = {"all": [RECORDS, {"tag": TAG_ALPHA}]}
    result = service.query_blocks(
        index, query, detail="full", include=["subtree", "following_siblings"]
    )
    assert refs(result) == ["journals/2031_01_10.md#L1", "journals/2031_02_03.md#L4"]
    first, third = result["items"]
    assert first["is_pre_block"] and first["id"]["persisted"] is None
    assert first["dates"]["journal_date"] == "2031-01-10" and first["dates"]["block_date"] == [
        "2031-01-10"
    ]
    assert [s["heading"] for s in first["following_siblings"]] == ["### Κείμενο", "### Αξιολόγηση"]
    assert third["dates"]["journal_date"] == "2031-02-03" and third["dates"]["block_date"] == [
        "2031-02-04"
    ]
    assert f"(({ID_RECORD}))" in third["subtree_markdown"]
    with_document = service.query_blocks(
        index, {"all": [RECORDS, {"attachment": {"extension": "pdf"}}]}
    )
    assert refs(with_document) == [ID_RECORD]
    assert with_document["items"][0]["references"]["attachments"] == ["assets/decision_1.pdf"]


def test_scenario_b_date_range_reaches_followups_nested_under_earlier_records(graph: Path) -> None:
    index = get_graph_index(graph)
    in_february = {"block_date": {"from": "2031-02-01", "to": "2031-02-28"}}
    record_or_followup = {"any": [RECORDS, {"ancestor": RECORDS}]}
    result = service.query_blocks(
        index,
        {"all": [in_february, record_or_followup]},
        sort="effective_date",
        include=["ancestors"],
    )
    assert [(i["ref"], i["dates"]["effective_date"]["value"]) for i in result["items"]] == [
        ("journals/2031_02_03.md#L4", "2031-02-04"),
        ("journals/2031_01_12.md#L14", "2031-02-10"),
    ]
    followup = result["items"][1]
    assert followup["document"]["journal_date"] == "2031-01-12"
    assert followup["ancestors"][0]["id"]["persisted"] == ID_RECORD
    by_journal = service.query_blocks(
        index, {"all": [{"journal_date": {"from": "2031-02-01", "to": "2031-02-28"}}, RECORDS]}
    )
    assert refs(by_journal) == ["journals/2031_02_03.md#L4"]


def test_date_kinds_are_kept_apart_and_effective_date_names_its_source(graph: Path) -> None:
    index = get_graph_index(graph)
    nested = service.get_block(index, "journals/2031_01_12.md#L13")["block"]
    assert nested["dates"]["journal_date"] == "2031-01-12"
    assert nested["dates"]["block_date"] == []
    assert nested["dates"]["effective_date"] == {
        "value": "2031-01-14", "source": "ancestor_property", "origin": "journals/2031_01_12.md#L11",
    }  # fmt: skip
    plain = service.get_block(index, "journals/2031_01_12.md#L17")["block"]
    assert plain["dates"]["effective_date"]["source"] == "journal"
    under_first_block = service.get_block(index, "journals/2031_01_10.md#L13")["block"]
    assert under_first_block["dates"]["effective_date"]["source"] == "page_property"
    assert "file_modified" not in nested["dates"]


def test_property_operators_and_boolean_combinators(graph: Path) -> None:
    index = get_graph_index(graph)

    def q(spec: dict[str, Any]) -> list[str]:
        return refs(service.query_blocks(index, spec))

    assert q({"property": {"name": "hl-color", "value": "RED"}}) == [ID_HIGHLIGHT]
    assert q({"property": {"name": "type", "op": "equals", "value": f"[[{RECORD_TYPE}]]"}}) == q(
        RECORDS
    )
    assert q({"property": {"name": "description", "op": "contains", "value": "συνημμενο pdf"}}) == [
        ID_RECORD
    ]
    assert q(
        {"property": {"name": "description", "op": "matches", "value": "^Εγγραφή .* PDF$"}}
    ) == [ID_RECORD]
    assert q({"property": {"name": "tags", "op": "equals", "value": TAG_ALPHA}}) == [
        "journals/2031_02_03.md#L4"
    ]
    assert len(q({"property": {"name": "date"}})) == 7
    assert q({"all": [RECORDS, {"not": {"tag": TAG_ALPHA}}]}) == [ID_RECORD]
    assert q({"any": [{"id": ID_DECISION}, {"block_ref": ID_RECORD}]}) == [
        ID_DECISION, "journals/2031_02_03.md#L8",
    ]  # fmt: skip
    assert q(
        {
            "all": [
                {"page_property": {"name": "type", "op": "references", "value": "Δικαστήριο"}},
                {"has_id": True},
            ]
        }
    ) == [ID_DECISION]
    assert q({"all": [{"source": "pages"}, {"depth": {"min": 3}}]}) == [
        "pages/Δοκιμαστική Απόφαση.md#L11"
    ]
    # A property filter is not a substring scan: the type name inside prose does not match.
    assert q({"property": {"name": "description", "op": "references", "value": RECORD_TYPE}}) == []


def test_scenario_e_greek_text_titles_aliases_and_tags(graph: Path) -> None:
    index = get_graph_index(graph)
    normalized = refs(service.query_blocks(index, {"text": "διατροφη"}))
    assert normalized == ["journals/2031_01_10.md#L7", "journals/2031_01_12.md#L17"]
    assert refs(service.query_blocks(index, {"text": {"value": "ΔΙΑΤΡΟΦΗ", "match": "exact"}})) == [
        "journals/2031_01_12.md#L17"
    ]
    assert refs(
        service.query_blocks(index, {"text": {"value": "τόνους: άέήίόύώ", "in": "content"}})
    ) == ["journals/2031_01_10.md#L7"]
    assert refs(service.query_blocks(index, {"tag": "ετικετα αλφα"})) == refs(
        service.query_blocks(index, {"tag": TAG_ALPHA})
    )
    for name in ("Δοκιμαστική Απόφαση", "δοκιμαστικη αποφαση", "99/2031", "ΔΟΚΙΜΑΣΤΙΚΗΣ ΑΠΟΦΑΣΗΣ"):
        resolved = service.resolve_reference(index, name)
        assert [m["path"] for m in resolved["matches"]] == ["pages/Δοκιμαστική Απόφαση.md"], name
    assert service.resolve_reference(index, "99/2031")["matches"][0]["matched_via"] == "alias"
    listed = service.list_pages(index, kind="page", name_contains="αποφαση")
    assert [i["title"] for i in listed["items"]] == ["Δοκιμαστική Απόφαση"]


def test_invalid_filters_return_structured_errors(graph: Path) -> None:
    index = get_graph_index(graph)
    cases: list[tuple[dict[str, Any], str]] = [
        ({"nope": 1}, "unknown_filter"),
        ({"all": []}, "invalid_filter"),
        ({"property": {"name": "type", "op": "like", "value": "x"}}, "invalid_filter"),
        ({"text": {"value": "(", "match": "regex"}}, "invalid_filter"),
        ({"journal_date": {"from": "2031/01/01"}}, "invalid_date"),
        ({"page": "Δεν υπάρχει"}, "page_not_found"),
        ({"tag": "a", "source": "pages"}, "invalid_filter"),
    ]
    for bad, code in cases:
        result = service.query_blocks(index, bad)
        assert not result["ok"] and result["error"]["code"] == code, bad
    assert service.query_blocks(index, RECORDS, limit=0)["error"]["code"] == "invalid_limit"
    assert (
        service.get_block(index, "journals/2031_01_12.md#L2")["error"]["code"] == "block_not_found"
    )


def test_query_pagination_is_stable(graph: Path) -> None:
    index = get_graph_index(graph)
    everything = refs(service.query_blocks(index, {"depth": {"min": 0}}, limit=500))
    paged: list[str] = []
    cursor: str | None = None
    while True:
        page = service.query_blocks(index, {"depth": {"min": 0}}, limit=4, cursor=cursor)
        paged += refs(page)
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert paged == everything and len(set(paged)) == len(paged) == page["total"]


# -- navigation -------------------------------------------------------------------


def test_scenario_c_navigation_from_a_decision_page(graph: Path) -> None:
    index = get_graph_index(graph)
    result = service.get_references(index, "Δοκιμαστική Απόφαση")
    assert result["ok"] and result["target"]["type"] == "page"
    incoming = [(i["document"]["path"], i["ref"], i["via"]) for i in result["incoming"]]
    assert incoming == [("journals/2031_01_12.md", "journals/2031_01_12.md#L10", "page_link")]
    outgoing = result["outgoing"]
    highlight = outgoing["blocks"][0]
    assert highlight["uuid"] == ID_HIGHLIGHT and highlight["status"] == "ok"
    assert highlight["resolved"]["document"]["path"] == "pages/hls__decision_1.md"
    assert highlight["resolved"]["markdown"].startswith("- Απόσπασμα της απόφασης")
    assert outgoing["attachments"] == [
        {"path": "assets/decision_1.pdf", "exists": True, "from": [ID_DECISION]}
    ]
    assert "99/2031" not in [p["name"] for p in outgoing["pages"]]

    block_links = service.get_references(index, ID_HIGHLIGHT, direction="incoming")
    assert sorted(i["document"]["path"] for i in block_links["incoming"]) == [
        "journals/2031_01_12.md", "pages/Δοκιμαστική Απόφαση.md",
    ]  # fmt: skip
    highlights_page = service.get_references(index, "hls__decision_1", direction="outgoing")
    assert highlights_page["outgoing"]["attachments"][0]["from"] == [
        "pages/hls__decision_1.md#page"
    ]


def test_journal_backlinks_resolve_through_the_configured_title_format(graph: Path) -> None:
    index = get_graph_index(graph)
    result = service.get_references(index, "2031-01-10", direction="incoming")
    sources = [(i["ref"], i["same_document"]) for i in result["incoming"]]
    assert ("journals/2031_01_12.md#L13", False) in sources
    assert ("journals/2031_01_10.md#L1", True) in sources
    subtree = service.get_references(index, ID_RECORD, direction="outgoing", scope="subtree")
    assert {p["name"] for p in subtree["outgoing"]["pages"]} >= {
        "99/2031",
        "2031/01/10",
        "2031/02/10",
    }
    unresolved = [p for p in subtree["outgoing"]["pages"] if p["resolved"] is None]
    assert "2031/02/10" in [p["name"] for p in unresolved]


def test_duplicate_ids_are_reported_and_not_silently_resolved(graph: Path) -> None:
    copy = (graph / "journals" / "2031_01_12.md").read_text(encoding="utf-8")
    (graph / "pages" / "αντίγραφο.md").write_text(copy, encoding="utf-8")
    index = GraphIndex(graph)
    index.refresh()
    assert list(index.duplicate_ids()) == [ID_RECORD]
    assert service.get_block(index, ID_RECORD)["error"]["code"] == "block_id_ambiguous"
    assert len(service.resolve_reference(index, ID_RECORD)["matches"]) == 2


# -- review regressions: identity, concurrency, configuration ------------------------


def test_accent_distinct_titles_resolve_exactly_and_loose_names_are_ambiguous(
    tmp_path: Path,
) -> None:
    root = build_graph(
        tmp_path / "g",
        {
            "logseq/config.edn": FILES["logseq/config.edn"],
            "pages/Νόμος.md": "alias:: [[Θεσμός]]\n\n- Κανόνας δικαίου\n",
            "pages/Νομός.md": "- Διοικητική περιφέρεια\n",
            "journals/2031_04_01.md": "- Επίσκεψη στον [[Νομός]] και μελέτη για τον [[Νόμος]].\n- Ασαφές [[ΝΟΜΟΣ]].\n",
        },
    )
    index = get_graph_index(root)
    law, region = index.resolve_document("Νόμος"), index.resolve_document("Νομός")
    assert law is not None and law.rel_path == "pages/Νόμος.md"
    assert region is not None and region.rel_path == "pages/Νομός.md"
    assert (
        index.resolve("Θεσμός").tier == "alias" and index.resolve("νόμος").tier == "title_casefold"
    )

    loose = index.resolve("νομος")
    assert loose.ambiguous and loose.doc is None and loose.tier == "normalized"
    assert sorted(d.rel_path for d in loose.candidates) == ["pages/Νομός.md", "pages/Νόμος.md"]

    for exact, expected_line in (("Νόμος", 1), ("Νομός", 1)):
        incoming = service.get_references(index, exact, direction="incoming")
        assert [(i["document"]["path"], i["lines"]["start"]) for i in incoming["incoming"]] == [
            ("journals/2031_04_01.md", expected_line)
        ]
    # The link written without accents names neither page; it is not attributed to the first match.
    assert [h.block.line_start for h in index.unresolved_backlinks("ΝΟΜΟΣ")] == [2]

    refused = service.get_references(index, "νομος")
    assert refused["error"]["code"] == "reference_ambiguous"
    assert sorted(c["path"] for c in refused["error"]["details"]["candidates"]) == [
        "pages/Νομός.md",
        "pages/Νόμος.md",
    ]
    read = service.read_pages(index, refs=["νομος", "Νομός"])
    assert [i["status"] for i in read["items"]] == ["ambiguous", "ok"]
    assert service.query_blocks(index, {"page": "ΝΟΜΟΣ"})["error"]["code"] == "page_ambiguous"
    assert service.query_blocks(index, {"page": "Νομός"})["total"] == 1
    resolved = service.resolve_reference(index, "νομος")
    assert resolved["ambiguous"] and len(resolved["matches"]) == 2
    strict = service.resolve_reference(index, "Νόμος")
    assert [m["path"] for m in strict["matches"]] == ["pages/Νόμος.md"]
    assert [s["path"] for s in strict["similar"]] == ["pages/Νομός.md"]

    before = tree_digest(root)
    appended = mutations.append_blocks(index, "νομος", [{"text": "x"}], dry_run=False)
    assert appended["error"]["code"] == "target_ambiguous"
    assert tree_digest(root) == before
    assert mutations.create_page(index, title="Νομος")["ok"], "a third spelling is a different page"
    assert mutations.create_page(index, title="νόμος")["error"]["code"] == "already_exists"


def test_queries_stay_consistent_while_files_change_underneath(graph: Path) -> None:
    index = get_graph_index(graph)
    target = graph / "journals" / "2031_02_05.md"
    stop = threading.Event()
    failures: list[BaseException] = []

    def writer() -> None:
        for round_number in range(40):
            lines = "".join(
                f"- Γραμμή {round_number}-{n} [[99/2031]]\n" for n in range(round_number % 5 + 1)
            )
            target.write_text(lines, encoding="utf-8")
        stop.set()

    def reader() -> None:
        try:
            while not stop.is_set():
                with index.exclusive():
                    found = service.query_blocks(index, {"links_to": "99/2031"}, limit=500)
                    assert found["ok"] and found["total"] == len(found["items"])
                    for item in found["items"]:
                        block = service.get_block(index, item["ref"])
                        assert block["ok"], (item["ref"], block)
                    links = service.get_references(index, "99/2031", limit=500)
                    assert links["ok"] and links["incoming_total"] == found["total"]
        except BaseException as exc:  # noqa: BLE001 - surfaced to the main thread below
            failures.append(exc)
            stop.set()

    threads = [threading.Thread(target=reader) for _ in range(4)] + [
        threading.Thread(target=writer)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not failures, failures[0]
    assert all(not thread.is_alive() for thread in threads)


def test_config_change_to_empty_directories_clears_every_lookup(graph: Path) -> None:
    index = get_graph_index(graph)
    generation = index.generation
    assert index.resolve_document("99/2031") is not None and index.page_backlinks(
        "pages/Δοκιμαστική Απόφαση.md"
    )
    (graph / "logseq" / "config.edn").write_text(
        '{:pages-directory "nowhere" :journals-directory "nothing-here"}', encoding="utf-8"
    )
    index = get_graph_index(graph)
    assert index.generation > generation
    assert index.documents() == [] and index.journal_dates() == []
    assert index.resolve_document("99/2031") is None and not index.resolve("2031-01-10").candidates
    assert index.blocks_with_id(ID_RECORD) == [] and index.attachment_references() == {}
    assert index.page_backlinks("pages/Δοκιμαστική Απόφαση.md") == []
    assert service.get_block(index, ID_RECORD)["error"]["code"] == "block_not_found"
    assert service.graph_overview(index)["counts"]["blocks"] == 0
    assert service.query_blocks(index, {"depth": {"min": 0}})["total"] == 0
