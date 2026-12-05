"""Synthetic Greek-language graph used by the ``graph.access`` tests.

Every name and sentence here is invented for testing. The shapes are the ones
real Markdown graphs produce: an unbulleted first block with properties, tab-
and space-indented nesting, multi-line quotations, dated follow-up children,
persisted ids, block references, PDF highlights and attachments.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

ID_RECORD = "11111111-1111-4111-8111-111111111111"
ID_HIGHLIGHT = "22222222-2222-4222-8222-222222222222"
ID_DECISION = "33333333-3333-4333-8333-333333333333"
RECORD_TYPE = "Συμβάν δοκιμής"
TAG_ALPHA = "Ετικέτα άλφα"
TAG_BETA = "Ετικέτα βήτα"

CONFIG = (
    '{:meta/version 1\n :journal/page-title-format "yyyy/MM/dd"\n'
    " :file/name-format :triple-lowbar}\n"
)

JOURNAL_FIRST_BLOCK = (
    "## 🚫 Πρώτο συμβάν με μήνυμα\n"
    f"type:: [[{RECORD_TYPE}]]\n"
    "date:: [[2031/01/10]]\n"
    f"tags:: [[{TAG_ALPHA}]], [[{TAG_BETA}]]\n"
    "description:: Συνθετική εγγραφή για έλεγχο ανάκτησης\n"
    "- ### Κείμενο\n"
    "\t- **Πρόσωπο Α:**\n"
    "\t  > Πρώτη γραμμή για τη διατροφή.\n"
    "\t  > Δεύτερη γραμμή με τόνους: άέήίόύώ.\n"
    "\t- **Πρόσωπο Β:**\n"
    "\t  > Απάντηση δοκιμής.\n"
    "- ### Αξιολόγηση\n"
    "\t- Ερμηνεία του συντάκτη, όχι γεγονός.\n"
)

JOURNAL_BULLETED = (
    "- ## 🚫 Δεύτερο συμβάν με έγγραφο\n"
    f"  type:: [[{RECORD_TYPE}]]\n"
    "  date:: [[2031/01/12]]\n"
    f"  tags:: [[{TAG_BETA}]]\n"
    "  description:: Εγγραφή με συνημμένο PDF\n"
    "  document:: ![decision 1.pdf](../assets/decision_1.pdf)\n"
    f"  id:: {ID_RECORD}\n"
    "  - ### Σχόλια\n"
    f"    - (({ID_HIGHLIGHT}))\n"
    "      - Σχόλιο πάνω στο απόσπασμα της απόφασης [[99/2031]].\n"
    "  - Συνέχεια\n"
    "    date:: [[2031/01/14]]\n"
    "    - Μεταγενέστερη εξέλιξη, βλέπε [[2031/01/10]].\n"
    "  - Συνέχεια\n"
    "    date:: [[2031/02/10]]\n"
    "    - Πολύ μεταγενέστερη εξέλιξη.\n"
    "- Άσχετη σημείωση χωρίς ιδιότητες για τη ΔΙΑΤΡΟΦΗ.\n"
)

JOURNAL_MIXED = (
    "## 🩺 Επίσκεψη δοκιμής\n"
    "type:: [[Επίσκεψη]]\n"
    "date:: [[2031/02/03]]\n"
    "- ## 🚫 Τρίτο συμβάν\n"
    f"  type:: [[{RECORD_TYPE}]]\n"
    "  date:: [[2031/02/04]]\n"
    f"  tags:: [[{TAG_ALPHA}]]\n"
    f"\t- Λεπτομέρεια με αναφορά (({ID_RECORD})).\n"
)

DECISION_PAGE = (
    "type:: [[Δικαστήριο]]\n"
    "alias:: [[99/2031]], [[δοκιμαστικής απόφασης]]\n"
    "tags:: [[Δικαστήριο]]\n"
    "\n"
    "- # Απόφαση 99/2031\n"
    "  date:: [[2031/01/05]]\n"
    "  document:: ![decision 1.pdf](../assets/decision_1.pdf)\n"
    f"  id:: {ID_DECISION}\n"
    "\t- ## Highlights\n"
    f"\t\t- (({ID_HIGHLIGHT}))\n"
    "\t\t\t- Σχόλιο νομικού.\n"
)

HIGHLIGHTS_PAGE = (
    "file:: [decision_1.pdf](../assets/decision_1.pdf)\n"
    "file-path:: ../assets/decision_1.pdf\n"
    "\n"
    "- Απόσπασμα της απόφασης για τη συνεισφορά.\n"
    "  ls-type:: annotation\n"
    "  hl-page:: 3\n"
    "  hl-color:: red\n"
    f"  id:: {ID_HIGHLIGHT}\n"
)

FILES: dict[str, str] = {
    "logseq/config.edn": CONFIG,
    "journals/2031_01_10.md": JOURNAL_FIRST_BLOCK,
    "journals/2031_01_12.md": JOURNAL_BULLETED,
    "journals/2031_02_03.md": JOURNAL_MIXED,
    "journals/2031_02_05.md": "",
    "pages/Δοκιμαστική Απόφαση.md": DECISION_PAGE,
    "pages/hls__decision_1.md": HIGHLIGHTS_PAGE,
}


def build_graph(root: Path, files: dict[str, str] | None = None) -> Path:
    """Write the synthetic graph under ``root`` and return ``root``."""
    for rel, text in (files or FILES).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "decision_1.pdf").write_bytes(b"%PDF-1.4 synthetic test attachment\n")
    return root


def tree_digest(root: Path, *, include_locks: bool = True) -> dict[str, str]:
    """Map every file under ``root`` (hidden ones included) to its sha256.

    ``include_locks=False`` leaves out the ``.<name>.matryca.lock`` files that the
    upstream page lock keeps beside a page after a write.
    """
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and (include_locks or not path.name.endswith(".matryca.lock"))
    }


def revision(root: Path, rel: str) -> str:
    """sha256 of one file's bytes, as the read tools report it."""
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


def append_from_another_process(graph: str, target: str, label: str) -> str:
    """Append one block from a separate process, retrying when another writer got in first.

    Returns ``"applied"`` or the last error code. Used by the lock contention test.
    """
    from src.graph.access import mutations
    from src.graph.access.index import GraphIndex

    index = GraphIndex(graph)
    code = "not_attempted"
    for _attempt in range(40):
        index.refresh()
        result = mutations.append_blocks(index, target, [{"text": label}], dry_run=False)
        if result["ok"] and result["applied"]:
            return "applied"
        code = result["error"]["code"]
        if code != "conflict_modified":
            break
    return code


def append_with_id_when_released(
    graph: str, target: str, new_id: str, barrier: Any, results: Any
) -> None:
    """In a separate process: validate, wait at the barrier, then try to commit ``new_id``.

    The barrier sits immediately before the graph-wide id lock, so both processes have
    already passed their own id check when the race for the commit starts.
    """
    from src.graph.access import mutations
    from src.graph.access.index import GraphIndex

    index = GraphIndex(graph)
    index.refresh()
    real_lock = mutations._graph_id_lock

    def lock_after_barrier(idx: Any) -> Any:
        barrier.wait(timeout=60)
        return real_lock(idx)

    mutations._graph_id_lock = lock_after_barrier  # type: ignore[assignment]
    result = mutations.append_blocks(
        index, target, [{"text": "Ίδια ταυτότητα", "properties": {"id": new_id}}], dry_run=False
    )
    results.put("applied" if result["ok"] else result["error"]["code"])
