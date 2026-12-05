"""Discovery, parsing and a stat-validated in-process index of the whole graph.

The graph may be edited by Logseq or a sync client at any time, and the MCP
stdio process has no file watcher. ``GraphIndex.refresh`` therefore re-stats
every discovered file on each call and re-parses only files whose size or
nanosecond mtime changed. Nothing is persisted and nothing is written to the
graph.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_module
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from logseq_matryca_parser.logseq_markdown import detect_tab_size_from_markdown

from ..bounded_page_parse import parse_page_text_bounded
from ..path_sandbox import (
    PathTraversalSecurityError,
    assert_path_within_graph,
    resolved_graph_root,
)
from .layout import GraphLayout, PageKind
from .model import (
    BULLET_LINE,
    LOCATOR,
    PROPERTY_LINE,
    UUID_TEXT,
    BlockRecord,
    DocumentRecord,
    PropertyEntry,
    extract_references,
    split_reference_list,
)
from .textnorm import fold_key

MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
_SYNTHETIC_PARSER_KEYS = frozenset({"heading_level"})


def _norm_key(key: str) -> str:
    return key.strip().lower().replace("_", "-")


def _locate_properties(
    lines: list[str], first: int, last: int, parser_keys: set[str]
) -> tuple[PropertyEntry, ...]:
    """Return on-disk property lines in ``[first, last]`` the parser also saw."""
    found: list[PropertyEntry] = []
    seen: set[str] = set()
    for number in range(first, last + 1):
        match = PROPERTY_LINE.match(lines[number - 1])
        if match is None:
            continue
        key = match.group(1)
        if _norm_key(key) not in parser_keys or _norm_key(key) in seen:
            continue
        seen.add(_norm_key(key))
        found.append(PropertyEntry(key=key, value=match.group(2).strip(), line=number))
    return tuple(found)


def build_document(
    layout: GraphLayout,
    rel_path: str,
    kind: PageKind,
    data: bytes,
    mtime_ns: int,
) -> DocumentRecord:
    """Parse one file's bytes into a :class:`DocumentRecord` (never raises on content)."""
    sha = hashlib.sha256(data).hexdigest()
    file_title = layout.page_title_for_relpath(rel_path)
    journal_date = layout.journal_date_for_relpath(rel_path) if kind == "journal" else None
    base_title = layout.journal_title(journal_date) if journal_date else file_title
    parse_error: str | None = None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        parse_error = "invalid_utf8"
    line_ending = "\r\n" if "\r\n" in text else "\n"
    normalized = text.replace("\r\n", "\n")
    lines = normalized.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    doc = DocumentRecord(
        rel_path=rel_path,
        kind=kind,
        title=base_title,
        file_title=file_title,
        journal_date=journal_date,
        aliases=(),
        page_properties=(),
        lines=lines,
        line_ending=line_ending,
        sha256=sha,
        size=len(data),
        mtime_ns=mtime_ns,
        parse_error=parse_error,
    )
    if parse_error is not None or not normalized.strip():
        return doc

    parsed = parse_page_text_bounded(
        normalized,
        mode="stack",
        page_title=file_title,
        tab_size=detect_tab_size_from_markdown(normalized),
    )
    page = parsed.page
    if not parsed.ok or page is None:
        doc.parse_error = parsed.error or "parse_error"
        return doc

    blocks: list[BlockRecord] = []
    total = len(lines)

    def visit(node: Any, parent: int | None, depth: int) -> int | None:
        start, end = node.line_start, node.line_end
        if not isinstance(start, int) or not isinstance(end, int) or not 1 <= start <= end <= total:
            doc.parse_error = "parser_line_range_out_of_bounds"
            return None
        raw_props = dict(node.properties or {})
        parser_keys = {_norm_key(str(k)) for k in raw_props if k not in _SYNTHETIC_PARSER_KEYS}
        props = _locate_properties(lines, start, end, parser_keys)
        persisted: str | None = None
        for prop in props:
            if prop.key.lower() == "id" and UUID_TEXT.match(prop.value):
                persisted = prop.value.lower()
        index = len(blocks)
        own = "\n".join(lines[start - 1 : end])
        record = BlockRecord(
            rel_path=rel_path,
            index=index,
            parent=parent,
            depth=depth,
            line_start=start,
            line_end=end,
            subtree_end=end,
            bulleted=BULLET_LINE.match(lines[start - 1]) is not None,
            is_pre_block=False,
            properties=props,
            persisted_id=persisted,
            refs=extract_references(own, props),
        )
        blocks.append(record)
        for child in node.children or []:
            child_index = visit(child, index, depth + 1)
            if child_index is not None:
                record.children.append(child_index)
        return index

    roots: list[int] = []
    for root_node in page.root_nodes or []:
        root_index = visit(root_node, None, 0)
        if root_index is not None:
            roots.append(root_index)
    if doc.parse_error is not None:
        return doc

    # Subtree extent: up to the line before the next block that is not a descendant.
    for position, block in enumerate(blocks):
        follower = position + 1
        while follower < len(blocks) and blocks[follower].depth > block.depth:
            follower += 1
        end = blocks[follower].line_start - 1 if follower < len(blocks) else total
        while end > block.line_end and not lines[end - 1].strip():
            end -= 1
        block.subtree_end = max(end, block.line_end)

    first_block_line = blocks[0].line_start if blocks else total + 1
    page_keys = {_norm_key(str(k)) for k in (page.properties or {})}
    page_props = _locate_properties(lines, 1, first_block_line - 1, page_keys)
    if blocks and not blocks[0].bulleted:
        leading = lines[: blocks[0].line_start - 1]
        if all(not ln.strip() or PROPERTY_LINE.match(ln) or ln.strip() == "---" for ln in leading):
            blocks[0].is_pre_block = True

    # Logseq treats the first block's properties as page properties.
    effective = list(page_props)
    if blocks and blocks[0].is_pre_block:
        effective += [p for p in blocks[0].properties if p.key.lower() != "id"]
    aliases: list[str] = []
    for prop in effective:
        if prop.key.lower() in {"alias", "aliases"}:
            aliases += split_reference_list(prop.value)
        elif prop.key.lower() == "title" and prop.value.strip() and journal_date is None:
            doc.title = prop.value.strip()
    doc.page_properties = tuple(effective)
    doc.page_refs = extract_references("\n".join(lines[: first_block_line - 1]), page_props)
    doc.aliases = tuple(dict.fromkeys(aliases))
    doc.blocks = blocks
    doc.roots = roots
    return doc


@dataclass(frozen=True)
class BlockHandle:
    """A block together with the document that owns it."""

    doc: DocumentRecord
    block: BlockRecord


@dataclass
class RefreshStats:
    scanned: int = 0
    parsed: int = 0
    removed: int = 0
    skipped_symlinks: int = 0
    skipped_other: int = 0


@dataclass(frozen=True)
class Resolution:
    """Outcome of resolving a page reference: one document, several, or none."""

    doc: DocumentRecord | None
    candidates: tuple[DocumentRecord, ...]
    tier: str | None

    @property
    def ambiguous(self) -> bool:
        return len(self.candidates) > 1


class GraphIndex:
    """Fresh-on-access view of every page and journal in one graph."""

    def __init__(self, graph_root: str | Path) -> None:
        self._refreshed_once = False
        self._exact_titles: dict[str, list[str]] = {}
        self._casefold_titles: dict[str, list[str]] = {}
        self._alias_names: dict[str, list[str]] = {}
        self.root = resolved_graph_root(graph_root)
        self._lock = threading.RLock()
        self.layout = GraphLayout.discover(self.root)
        self._config_fp: tuple[int, int] | None = None
        self._docs: dict[str, DocumentRecord] = {}
        self._fingerprints: dict[str, tuple[int, int]] = {}
        self._generation = 0
        self.last_stats = RefreshStats()
        self._names: dict[str, list[str]] = {}
        self._journals: dict[date, str] = {}
        self._ids: dict[str, list[tuple[str, int]]] = {}
        self._page_links: dict[str, list[tuple[str, int]]] = {}
        self._unresolved_links: dict[str, list[tuple[str, int]]] = {}
        self._block_links: dict[str, list[tuple[str, int]]] = {}
        self._attachments: dict[str, list[tuple[str, int]]] = {}
        self._doc_links: dict[str, list[str]] = {}
        self._doc_attachments: dict[str, list[str]] = {}

    # -- discovery and refresh -------------------------------------------------

    def _config_fingerprint(self) -> tuple[int, int] | None:
        try:
            st = os.stat(self.root / "logseq" / "config.edn")
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _discover(self, stats: RefreshStats) -> dict[str, tuple[PageKind, Path, os.stat_result]]:
        found: dict[str, tuple[PageKind, Path, os.stat_result]] = {}
        for kind, directory in self.layout.source_dirs():
            base = self.root / directory
            try:
                base_stat = os.lstat(base)
            except OSError:
                continue
            if stat_module.S_ISLNK(base_stat.st_mode) or not stat_module.S_ISDIR(base_stat.st_mode):
                stats.skipped_other += 1
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                for name in sorted(filenames):
                    if not name.endswith(".md") or name.startswith("."):
                        continue
                    path = Path(dirpath) / name
                    try:
                        st = os.lstat(path)
                    except OSError:
                        continue
                    if stat_module.S_ISLNK(st.st_mode):
                        stats.skipped_symlinks += 1
                        continue
                    if not stat_module.S_ISREG(st.st_mode) or st.st_size > MAX_DOCUMENT_BYTES:
                        stats.skipped_other += 1
                        continue
                    rel = path.relative_to(self.root).as_posix()
                    found[rel] = (kind, path, st)
        return found

    def refresh(self) -> RefreshStats:
        """Reconcile the index with the files on disk. Cheap when nothing changed."""
        with self._lock:
            stats = RefreshStats()
            config_fp = self._config_fingerprint()
            # A configuration change invalidates everything derived from the old layout,
            # including the lookup tables, even when the new directories are empty.
            changed = not self._refreshed_once
            self._refreshed_once = True
            if config_fp != self._config_fp:
                self.layout = GraphLayout.discover(self.root)
                self._config_fp = config_fp
                self._docs.clear()
                self._fingerprints.clear()
                changed = True
            found = self._discover(stats)
            stats.scanned = len(found)
            for rel in [r for r in self._docs if r not in found]:
                del self._docs[rel]
                del self._fingerprints[rel]
                stats.removed += 1
                changed = True
            for rel, (kind, path, st) in found.items():
                fingerprint = (st.st_mtime_ns, st.st_size)
                if self._fingerprints.get(rel) == fingerprint:
                    continue
                try:
                    safe = assert_path_within_graph(path, self.root)
                    data = safe.read_bytes()
                except (OSError, PathTraversalSecurityError):
                    stats.skipped_other += 1
                    continue
                self._docs[rel] = build_document(self.layout, rel, kind, data, st.st_mtime_ns)
                self._fingerprints[rel] = fingerprint
                stats.parsed += 1
                changed = True
            if changed:
                self._generation += 1
                self._rebuild_lookups()
            self.last_stats = stats
            return stats

    @contextmanager
    def exclusive(self) -> Iterator[GraphIndex]:
        """Refresh, then hold the index for one whole request.

        Tool calls run on worker threads against one shared index. Without this, a
        refresh in one request could swap the lookup tables while another request is
        still walking the previous generation.
        """
        with self._lock:
            self.refresh()
            yield self

    # -- lookups ---------------------------------------------------------------

    def _rebuild_lookups(self) -> None:
        names: dict[str, list[str]] = {}
        exact: dict[str, list[str]] = {}
        casefolded: dict[str, list[str]] = {}
        aliases: dict[str, list[str]] = {}
        journals: dict[date, str] = {}
        ids: dict[str, list[tuple[str, int]]] = {}

        def add(table: dict[str, list[str]], key: str, rel: str) -> None:
            if key and rel not in table.setdefault(key, []):
                table[key].append(rel)

        for rel in sorted(self._docs):
            doc = self._docs[rel]
            titles = {doc.title, doc.file_title}
            if doc.journal_date is not None:
                journals.setdefault(doc.journal_date, rel)
                titles.add(doc.journal_date.isoformat())
            for title in titles:
                add(exact, " ".join(title.split()), rel)
                add(casefolded, " ".join(title.split()).casefold(), rel)
                add(names, fold_key(title), rel)
            for alias in doc.aliases:
                add(aliases, " ".join(alias.split()).casefold(), rel)
                add(names, fold_key(alias), rel)
            for block in doc.blocks:
                if block.persisted_id:
                    ids.setdefault(block.persisted_id, []).append((rel, block.index))
        self._names, self._journals, self._ids = names, journals, ids
        self._exact_titles, self._casefold_titles, self._alias_names = exact, casefolded, aliases

        page_links: dict[str, list[tuple[str, int]]] = {}
        unresolved: dict[str, list[tuple[str, int]]] = {}
        block_links: dict[str, list[tuple[str, int]]] = {}
        attachments: dict[str, list[tuple[str, int]]] = {}
        doc_links: dict[str, list[str]] = {}
        doc_attachments: dict[str, list[str]] = {}
        for rel in sorted(self._docs):
            doc = self._docs[rel]
            for target in doc.page_refs.page_refs:
                linked = self.resolve_document(target)
                if linked is not None and rel not in doc_links.setdefault(linked.rel_path, []):
                    doc_links[linked.rel_path].append(rel)
            for asset in doc.page_refs.attachments:
                if rel not in doc_attachments.setdefault(asset, []):
                    doc_attachments[asset].append(rel)
            for block in doc.blocks:
                here = (rel, block.index)
                for target in block.refs.page_refs:
                    resolved = self.resolve_document(target)
                    if resolved is not None:
                        bucket = page_links.setdefault(resolved.rel_path, [])
                    else:
                        bucket = unresolved.setdefault(fold_key(target), [])
                    if here not in bucket:
                        bucket.append(here)
                for uuid in block.refs.block_refs:
                    block_links.setdefault(uuid, []).append(here)
                for asset in block.refs.attachments:
                    attachments.setdefault(asset, []).append(here)
        self._page_links, self._unresolved_links = page_links, unresolved
        self._block_links, self._attachments = block_links, attachments
        self._doc_links, self._doc_attachments = doc_links, doc_attachments

    def page_level_backlinks(self, rel_path: str) -> list[DocumentRecord]:
        """Documents whose page-level properties link to ``rel_path``."""
        return [self._docs[rel] for rel in self._doc_links.get(rel_path, [])]

    def page_level_attachments(self) -> dict[str, list[DocumentRecord]]:
        """Asset path → documents that name it in page-level properties."""
        return {
            asset: [self._docs[rel] for rel in rels]
            for asset, rels in sorted(self._doc_attachments.items())
        }

    @property
    def generation(self) -> int:
        return self._generation

    def documents(self) -> list[DocumentRecord]:
        return [self._docs[rel] for rel in sorted(self._docs)]

    def document(self, rel_path: str) -> DocumentRecord | None:
        return self._docs.get(rel_path)

    def journal(self, day: date) -> DocumentRecord | None:
        rel = self._journals.get(day)
        return self._docs.get(rel) if rel else None

    def journal_dates(self) -> list[date]:
        return sorted(self._journals)

    def documents_named(self, name: str) -> list[DocumentRecord]:
        return [self._docs[rel] for rel in self._names.get(fold_key(name), [])]

    def resolve(self, reference: str) -> Resolution:
        """Identify the document a reference names, strictest interpretation first.

        Tiers: exact path, exact title, case-insensitive title, alias, then
        accent-insensitive title or alias, then a journal date in any accepted form.
        The first tier with any match decides. If that tier matches several
        documents the result is ambiguous and no document is chosen; identity is
        never settled by picking the first of several.
        """
        text = reference.strip()
        if text.startswith("[[") and text.endswith("]]"):
            text = text[2:-2].strip()
        if not text:
            return Resolution(None, (), None)
        if text.endswith(".md") and text in self._docs:
            return Resolution(self._docs[text], (self._docs[text],), "path")
        spaced = " ".join(text.split())
        tiers = (
            ("title", self._exact_titles.get(spaced)),
            ("title_casefold", self._casefold_titles.get(spaced.casefold())),
            ("alias", self._alias_names.get(spaced.casefold())),
            ("normalized", self._names.get(fold_key(text))),
        )
        for tier, rels in tiers:
            if rels:
                docs = tuple(self._docs[rel] for rel in rels)
                return Resolution(docs[0] if len(docs) == 1 else None, docs, tier)
        day = self.layout.parse_date_reference(text)
        journal = self.journal(day) if day is not None else None
        if journal is not None:
            return Resolution(journal, (journal,), "journal_date")
        return Resolution(None, (), None)

    def resolve_document(self, reference: str) -> DocumentRecord | None:
        """Return the one document ``reference`` names, or ``None`` if none or several."""
        return self.resolve(reference).doc

    def blocks_with_id(self, uuid: str) -> list[BlockHandle]:
        out: list[BlockHandle] = []
        for rel, idx in self._ids.get(uuid.strip().lower(), []):
            doc = self._docs[rel]
            out.append(BlockHandle(doc, doc.blocks[idx]))
        return out

    def duplicate_ids(self) -> dict[str, list[str]]:
        return {
            uuid: [f"{rel}#L{self._docs[rel].blocks[idx].line_start}" for rel, idx in places]
            for uuid, places in self._ids.items()
            if len(places) > 1
        }

    def resolve_block(self, reference: str) -> tuple[BlockHandle | None, str | None]:
        """Resolve a persisted UUID or a ``path#Lline`` locator.

        Returns ``(handle, None)`` or ``(None, error_code)``.
        """
        text = reference.strip()
        if text.startswith("((") and text.endswith("))"):
            text = text[2:-2].strip()
        if UUID_TEXT.match(text):
            hits = self.blocks_with_id(text)
            if not hits:
                return None, "block_not_found"
            if len(hits) > 1:
                return None, "block_id_ambiguous"
            return hits[0], None
        match = LOCATOR.match(text)
        if match is None:
            return None, "invalid_block_reference"
        doc = self._docs.get(match.group("path"))
        if doc is None:
            return None, "document_not_found"
        line = int(match.group("line"))
        for block in doc.blocks:
            if block.line_start == line:
                return BlockHandle(doc, block), None
        return None, "block_not_found"

    def _handles(self, places: list[tuple[str, int]]) -> list[BlockHandle]:
        return [BlockHandle(self._docs[rel], self._docs[rel].blocks[idx]) for rel, idx in places]

    def page_backlinks(self, rel_path: str) -> list[BlockHandle]:
        return self._handles(self._page_links.get(rel_path, []))

    def unresolved_backlinks(self, name: str) -> list[BlockHandle]:
        return self._handles(self._unresolved_links.get(fold_key(name), []))

    def block_backlinks(self, uuid: str) -> list[BlockHandle]:
        return self._handles(self._block_links.get(uuid.strip().lower(), []))

    def attachment_references(self) -> dict[str, list[BlockHandle]]:
        return {asset: self._handles(places) for asset, places in sorted(self._attachments.items())}

    def unresolved_block_refs(self) -> dict[str, list[BlockHandle]]:
        return {
            uuid: self._handles(places)
            for uuid, places in sorted(self._block_links.items())
            if uuid not in self._ids
        }


_INDEXES: dict[str, GraphIndex] = {}
_INDEXES_LOCK = threading.Lock()


def get_graph_index(graph_root: str | Path, *, refresh: bool = True) -> GraphIndex:
    """Return the process-wide index for ``graph_root``.

    With ``refresh`` (the default) it is reconciled with disk first. Concurrent
    callers should pass ``refresh=False`` and work inside ``index.exclusive()``.
    """
    key = str(resolved_graph_root(graph_root))
    with _INDEXES_LOCK:
        index = _INDEXES.get(key)
        if index is None:
            index = GraphIndex(key)
            _INDEXES[key] = index
    if refresh:
        index.refresh()
    return index


def reset_graph_indexes_for_tests() -> None:
    with _INDEXES_LOCK:
        _INDEXES.clear()


__all__ = [
    "BlockHandle",
    "GraphIndex",
    "Resolution",
    "RefreshStats",
    "build_document",
    "get_graph_index",
    "reset_graph_indexes_for_tests",
]
