"""Guarded, localized writes for pages and journals.

Every mutation follows one path:

1. Read the file's bytes (stat before and after, so a write in progress is
   noticed) and parse exactly those bytes.
2. Splice line segments for the requested change. Untouched lines keep their
   bytes and their position; nothing is reserialized or regrouped.
3. Work out the block tree the result *should* have (every block's depth and
   own lines, in order), parse the proposed bytes, and require the two to be
   equal. The result must also hold exactly the old block ids plus the
   declared new ones. Anything else is refused.
4. Return a unified diff. With ``dry_run`` (the default) nothing else happens.
5. Otherwise check the read-only policy, take the locks, read the file again
   the same stat-guarded way, require the bytes from step 1, and commit
   through ``atomic_write_bytes`` with the mtime captured *before* that read
   as its baseline.

Identity rules:

* Block references are parsed once (``parse_block_ref``); validation and
  resolution use the same canonical form.
* A block addressed by a line locator (``path#Lline``) must come with the
  sha256 of the *document* it was read from. A block's own hash is not
  enough: two blocks with the same text hash the same, so after a reorder a
  locator plus a block hash can name the wrong one.
* Explicit ``id`` values must be unique across the graph and within the call.
  Commits that introduce ids are serialised across processes by a graph-wide
  lock, so two servers cannot add the same id to two files at once.
* Generated ids are derived from the file revision and position, so a preview
  and the write that follows it produce the same bytes.

Step 5 cannot make a non-cooperating writer wait: another program can still
replace the file between the final mtime check and the rename. That window is
a few system calls wide and is not closable without that program's cooperation.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import re
import stat as stat_module
import tempfile
import threading
import uuid as uuid_module
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ...utils.platform_lock import (
    cross_process_sidecar_lock,
    flock_available,
    flock_degradation_allowed,
)
from ..markdown_blocks import OCCConflictError, atomic_write_bytes
from ..page_write_lock import page_rmw_lock
from ..path_sandbox import PathTraversalSecurityError, assert_path_within_graph
from ..post_write import emit_page_written
from ..safety.write_policy import GraphReadOnlyError, ensure_graph_write_allowed, is_graph_read_only
from .index import GraphIndex, build_document
from .layout import PageKind
from .model import (
    BULLET_LINE,
    PROPERTY_LINE,
    UUID_TEXT,
    BlockRecord,
    DocumentRecord,
    parse_block_ref,
    property_key,
)
from .query import QueryError, describe_document, parse_iso_date
from .service import error, ok

MAX_OUTLINE_NODES = 200
MAX_OUTLINE_DEPTH = 8
MAX_TEXT_CHARS = 20_000
MAX_DIFF_CHARS = 12_000
GRAPH_ID_LOCK_NAME = ".matryca-graph-ids.lock"
_PROPERTY_KEY = re.compile(r"^[A-Za-z0-9Ͱ-Ͽἀ-῿][\w.\-]*$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_HEADING_LINE = re.compile(r"^[ \t]*#{1,6}[ \t]")
_ID_LINE = re.compile(r"^[ \t]*id::(?:[ \t]|$)", re.IGNORECASE)
_BOM = b"\xef\xbb\xbf"
_CREATING_TIERS = ("path", "title", "title_casefold", "alias", "journal_date")

StatKey = tuple[int, int, int]
# A document's block tree in order: each block's depth and its own lines, stripped.
Shape = list[tuple[int, tuple[str, ...]]]


class MutationError(Exception):
    """A rejected mutation with a stable error code."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


# -- reading ---------------------------------------------------------------------


def _read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _stat_key(info: os.stat_result) -> StatKey:
    return (info.st_mtime_ns, info.st_size, info.st_ino)


def _stable_read(path: Path) -> tuple[bytes, StatKey]:
    """Read ``path`` and prove it did not change while being read.

    The metadata is captured *before* the bytes. A writer that saves between the
    two stats makes them differ, so the bytes returned always belong to the
    returned mtime; the commit then uses that mtime as its baseline.
    """
    before = os.lstat(path)
    if stat_module.S_ISLNK(before.st_mode) or not stat_module.S_ISREG(before.st_mode):
        raise MutationError(
            "path_forbidden", "symbolic links and non-regular files are not written"
        )
    data = _read_bytes(path)
    after = os.lstat(path)
    if _stat_key(before) != _stat_key(after):
        raise MutationError(
            "conflict_modified", "the file changed while it was being read; read it again"
        )
    return data, _stat_key(before)


def _split_segments(data: bytes) -> list[bytes]:
    """Split into lines that keep their own terminators (``\\n`` or ``\\r\\n``)."""
    parts = data.split(b"\n")
    segments = [part + b"\n" for part in parts[:-1]]
    if parts[-1]:
        segments.append(parts[-1])
    return segments


def _terminator(segment: bytes) -> bytes:
    if segment.endswith(b"\r\n"):
        return b"\r\n"
    return b"\n" if segment.endswith(b"\n") else b""


def _strip_lines(lines: list[str]) -> tuple[str, ...]:
    return tuple(line.strip() for line in lines)


def _shape(doc: DocumentRecord) -> Shape:
    return [
        (block.depth, _strip_lines(doc.lines[block.line_start - 1 : block.line_end]))
        for block in doc.blocks
    ]


@dataclass
class LoadedFile:
    """Bytes of one file plus the structure parsed from exactly those bytes."""

    rel_path: str
    kind: PageKind
    path: Path
    data: bytes
    doc: DocumentRecord
    segments: list[bytes]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def default_terminator(self) -> bytes:
        return self.doc.line_ending.encode("ascii")

    def terminator_near(self, position: int) -> bytes:
        """Terminator to give a new line placed at ``position`` (0-based)."""
        for candidate in (position - 1, position):
            if 0 <= candidate < len(self.segments):
                found = _terminator(self.segments[candidate])
                if found:
                    return found
        return self.default_terminator

    def encode(self, text: str, position: int) -> bytes:
        return text.encode("utf-8") + self.terminator_near(position)

    def assemble(self, segments: list[bytes]) -> bytes:
        """Join edited segments, repairing terminators only at the edges that moved."""
        out = list(segments)
        for position in range(len(out) - 1):
            if not _terminator(out[position]):
                out[position] += self.default_terminator
        if out:
            ends_with_newline = self.data.endswith(b"\n") or not self.data
            last = out[-1]
            if ends_with_newline and not _terminator(last):
                out[-1] = last + self.default_terminator
            elif not ends_with_newline and _terminator(last):
                out[-1] = last[: -len(_terminator(last))]
            if self.data.startswith(_BOM) and not out[0].startswith(_BOM):
                out[0] = _BOM + out[0]
        return b"".join(out)


def _safe_path(index: GraphIndex, rel_path: str) -> Path:
    try:
        return assert_path_within_graph(index.root / rel_path, index.root)
    except PathTraversalSecurityError as exc:
        raise MutationError("path_forbidden", "path is outside the graph") from exc


def _load(index: GraphIndex, rel_path: str) -> LoadedFile:
    kind = index.layout.kind_for_relpath(rel_path)
    if kind is None or not rel_path.endswith(".md"):
        raise MutationError(
            "path_forbidden", "only Markdown files in the pages or journals directory"
        )
    path = _safe_path(index, rel_path)
    try:
        data, key = _stable_read(path)
    except FileNotFoundError as exc:
        raise MutationError("document_not_found", f"no file at {rel_path}") from exc
    doc = build_document(index.layout, rel_path, kind, data, key[0])
    segments = _split_segments(data)
    if doc.parse_error or len(segments) != len(doc.lines):
        reason = doc.parse_error or "line mismatch"
        raise MutationError(
            "document_unparseable",
            f"{rel_path} could not be parsed ({reason}); it is not modified",
        )
    return LoadedFile(rel_path, kind, path, data, doc, segments)


def _check_expected(loaded: LoadedFile, expected_sha256: str | None) -> None:
    if expected_sha256 and expected_sha256.strip().lower() != loaded.sha256:
        raise MutationError(
            "conflict_modified",
            "the file no longer matches expected_sha256; read it again before changing it",
            path=loaded.rel_path,
            expected_sha256=expected_sha256,
            current_sha256=loaded.sha256,
        )


def _is_locator(ref: str) -> bool:
    return parse_block_ref(ref)[0] == "locator"


def _require_revision(ref: str, what: str, expected_sha256: str | None) -> None:
    """A line locator is only trustworthy together with the document revision it came from."""
    if _is_locator(ref) and not (expected_sha256 and expected_sha256.strip()):
        raise MutationError(
            "revision_required",
            f"{what} is addressed by a line locator, which points at a different block once "
            "the file is edited. Pass expected_sha256: the document.sha256 from the read that "
            "returned the locator. A block's own sha256 is not accepted in its place, because "
            "blocks with the same text share it. Or address the block by its persisted id.",
        )


def _find_block(
    index: GraphIndex,
    ref: str,
    expected_sha256: str | None,
    expected_block_sha256: str | None = None,
) -> tuple[LoadedFile, BlockRecord]:
    handle, code = index.resolve_block(ref if isinstance(ref, str) else "")
    if handle is None:
        raise MutationError(code or "block_not_found", f"no block matches {ref!r}")
    loaded = _load(index, handle.doc.rel_path)
    if loaded.sha256 != handle.doc.sha256:
        raise MutationError(
            "conflict_modified",
            "the file changed while the block was being resolved; read it again",
            path=handle.doc.rel_path,
        )
    _check_expected(loaded, expected_sha256)
    block = loaded.doc.blocks[handle.block.index]
    current = loaded.doc.block_sha256(block)
    if expected_block_sha256 and expected_block_sha256.strip().lower() != current:
        raise MutationError(
            "conflict_modified",
            "the block no longer matches expected_block_sha256; read it again",
            path=loaded.rel_path,
            current_block_sha256=current,
        )
    return loaded, block


# -- identities --------------------------------------------------------------------


@dataclass
class _Ids:
    """Reserve block ids for one mutation so none is used twice."""

    index: GraphIndex
    seed: str
    new: list[str] = field(default_factory=list)
    _minted: int = 0

    def claim(self, value: str, where: str) -> str:
        candidate = value.strip().lower()
        if not UUID_TEXT.match(candidate):
            raise MutationError("invalid_property", f"{where}: id must be a valid UUID")
        if candidate in self.new or self.index.blocks_with_id(candidate):
            raise MutationError(
                "invalid_property", f"{where}: id {candidate} is already used by another block"
            )
        self.new.append(candidate)
        return candidate

    def mint(self) -> str:
        """Derive a fresh id from the revision and position (same preview, same write)."""
        while True:
            self._minted += 1
            name = f"matryca.graph.access:{self.seed}:{self._minted}"
            candidate = str(uuid_module.uuid5(uuid_module.NAMESPACE_URL, name))
            if candidate not in self.new and not self.index.blocks_with_id(candidate):
                self.new.append(candidate)
                return candidate


_ID_LOCK_MESSAGE = (
    "this platform or configuration has no reliable cross-process file lock (no fcntl.flock, "
    "or MATRYCA_ALLOW_FLOCK_DEGRADATION is on), so two server processes could add the same "
    "block id to different files; writes that introduce ids are refused"
)


def cross_process_locking_reliable() -> bool:
    """Whether a file lock taken here really excludes other processes.

    The upstream lock helper quietly falls back to in-process coordination when
    ``fcntl.flock`` is missing (native Windows) or when degradation is allowed. That is
    not enough to keep new block ids unique across server processes.
    """
    return flock_available() and not flock_degradation_allowed()


_ID_THREAD_LOCKS: dict[str, threading.Lock] = {}
_ID_THREAD_LOCKS_GUARD = threading.Lock()


@contextmanager
def _graph_id_lock(index: GraphIndex) -> Iterator[None]:
    """Serialise, across threads and processes, every commit that introduces block ids.

    The per-file lock cannot do this: two servers writing the same new id into two
    different files hold two different file locks. This lock is one file at the graph
    root, taken before any page lock, so the uniqueness check and the write that
    follows it are atomic with respect to every other id-introducing commit.
    """
    key = str(index.root)
    with _ID_THREAD_LOCKS_GUARD:
        thread_lock = _ID_THREAD_LOCKS.setdefault(key, threading.Lock())
    with (
        thread_lock,
        cross_process_sidecar_lock(
            index.root / GRAPH_ID_LOCK_NAME,
            depth_key=f"graph-ids:{key}",
            unavailable_label="graph id lock",
        ),
    ):
        yield


# -- verification and commit -------------------------------------------------------


def _persisted_ids(doc: DocumentRecord | None) -> list[str]:
    return [b.persisted_id for b in doc.blocks if b.persisted_id] if doc else []


def _verify_result(
    index: GraphIndex,
    rel_path: str,
    kind: PageKind,
    before: DocumentRecord | None,
    after: bytes,
    new_ids: list[str],
    expected_shape: Shape | None,
) -> None:
    """Refuse a result whose block tree or identities differ from what was requested.

    ``expected_shape`` lists every block the result must contain, in order, with its
    depth and own lines. Depths in document order determine every parent-child link,
    and own lines include property lines, so equality proves that new blocks sit under
    the intended parent, that a moved subtree arrived where asked, and that no existing
    block lost, gained or exchanged lines or children.
    """
    result = build_document(index.layout, rel_path, kind, after, 0)
    if result.parse_error:
        raise MutationError(
            "result_validation_failed", f"the result would not parse ({result.parse_error})"
        )
    ids_after = _persisted_ids(result)
    if len(ids_after) != len(set(ids_after)):
        raise MutationError("result_validation_failed", "the result would repeat a block id")
    id_lines = sum(1 for line in result.lines if _ID_LINE.match(line))
    if id_lines != len(ids_after):
        raise MutationError(
            "result_validation_failed",
            "a block would carry more than one id:: line, or an id:: that is not a UUID",
        )
    if sorted(ids_after) != sorted([*_persisted_ids(before), *new_ids]):
        raise MutationError(
            "result_validation_failed",
            "the result would add, drop or change block ids beyond what was requested",
        )
    if expected_shape is None:
        return
    actual = _shape(result)
    if actual != expected_shape:
        position = next(
            (
                i
                for i, pair in enumerate(zip(actual, expected_shape, strict=False))
                if pair[0] != pair[1]
            ),
            min(len(actual), len(expected_shape)),
        )
        raise MutationError(
            "result_validation_failed",
            "the result's block tree would differ from the requested change "
            f"(first difference at block {position + 1}; {len(actual)} blocks where "
            f"{len(expected_shape)} were expected)",
        )


def _diff(rel_path: str, before: bytes, after: bytes) -> tuple[str, bool]:
    old = before.decode("utf-8", errors="replace").splitlines()
    new = after.decode("utf-8", errors="replace").splitlines()
    lines = difflib.unified_diff(old, new, f"a/{rel_path}", f"b/{rel_path}", lineterm="", n=2)
    text = "\n".join(lines)
    if len(text) > MAX_DIFF_CHARS:
        return text[:MAX_DIFF_CHARS], True
    return text, False


def _write_checked(index: GraphIndex, path: Path, data: bytes, baseline_mtime_ns: int) -> None:
    atomic_write_bytes(
        path,
        data,
        graph_root=index.root,
        validate_block_refs=False,
        baseline_mtime=baseline_mtime_ns,
    )


def _create_exclusive(index: GraphIndex, path: Path, data: bytes) -> None:
    """Create ``path`` atomically; fail instead of replacing an existing file."""
    ensure_graph_write_allowed(index.root, operation="create_file")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(tmp, path)  # atomic, and raises FileExistsError rather than overwrite
    finally:
        tmp.unlink(missing_ok=True)
    emit_page_written(graph_root=index.root, path=path, summary=None)


@dataclass
class _Change:
    """One proposed file change, ready to preview or commit."""

    operation: str
    rel_path: str
    kind: PageKind
    loaded: LoadedFile | None
    after: bytes
    extra: dict[str, Any]
    new_ids: list[str]
    expected_shape: Shape | None


def _commit(index: GraphIndex, change: _Change, dry_run: bool) -> dict[str, Any]:
    """Validate, preview, and (when asked) atomically apply one file change."""
    loaded, rel_path, after = change.loaded, change.rel_path, change.after
    before = loaded.data if loaded is not None else None
    unchanged = before is not None and before == after
    if not unchanged:
        _verify_result(
            index,
            rel_path,
            change.kind,
            loaded.doc if loaded else None,
            after,
            change.new_ids,
            change.expected_shape,
        )
    diff, diff_truncated = _diff(rel_path, before or b"", after)
    result: dict[str, Any] = {
        "operation": change.operation,
        "path": rel_path,
        "dry_run": dry_run,
        "applied": False,
        "created_file": before is None,
        "sha256_before": hashlib.sha256(before).hexdigest() if before is not None else None,
        "sha256_after": hashlib.sha256(after).hexdigest(),
        "diff": diff,
        "diff_truncated": diff_truncated,
        "read_only": is_graph_read_only(),
        **change.extra,
    }
    if change.new_ids and not cross_process_locking_reliable():
        result["warning"] = _ID_LOCK_MESSAGE
    if unchanged:
        result["no_change"] = True
        return ok(**result)
    if dry_run:
        result["hint"] = (
            "preview only; repeat with dry_run=false and expected_sha256 set to sha256_before "
            "to apply exactly this change"
        )
        return ok(**result)
    try:
        ensure_graph_write_allowed(index.root, operation=change.operation)
    except GraphReadOnlyError as exc:
        return error("graph_read_only", str(exc), operation=change.operation, path=rel_path)

    path = _safe_path(index, rel_path)
    if change.new_ids and not cross_process_locking_reliable():
        return error(
            "id_lock_unavailable", _ID_LOCK_MESSAGE, operation=change.operation, path=rel_path
        )
    try:
        with ExitStack() as locks:
            # Lock order is fixed (graph id lock, then page lock) so writers cannot deadlock.
            # Neither lock file is removed afterwards: unlinking one would let a waiting
            # process and a newcomer lock different inodes.
            if change.new_ids:
                locks.enter_context(_graph_id_lock(index))
            locks.enter_context(page_rmw_lock(path))
            index.refresh()
            for new_id in change.new_ids:
                if index.blocks_with_id(new_id):
                    return error(
                        "id_conflict", f"id {new_id} now belongs to another block", path=rel_path
                    )
            if loaded is None:
                _create_exclusive(index, path, after)
            else:
                try:
                    current, key = _stable_read(path)
                except FileNotFoundError:
                    return error(
                        "conflict_modified", "the file was removed by another writer", path=rel_path
                    )
                if current != loaded.data:
                    return error(
                        "conflict_modified",
                        "the file was changed by another writer; nothing was written",
                        path=rel_path,
                        current_sha256=hashlib.sha256(current).hexdigest(),
                    )
                _write_checked(index, path, after, key[0])
    except MutationError as exc:
        return error(exc.code, exc.message, **{"path": rel_path, **exc.details})
    except OCCConflictError:
        return error(
            "conflict_modified",
            "the file was changed by another writer during the write; nothing was written",
            path=rel_path,
        )
    except FileExistsError:
        return error("already_exists", f"{rel_path} was created by another writer", path=rel_path)
    except GraphReadOnlyError as exc:
        return error("graph_read_only", str(exc), operation=change.operation, path=rel_path)
    result["applied"] = True
    index.refresh()
    return ok(**result)


# -- outline serialization -------------------------------------------------------


def _validate_text(text: Any, where: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        raise MutationError("invalid_block", f"{where}: text must be a non-empty string")
    if len(text) > MAX_TEXT_CHARS or _CONTROL.search(text):
        raise MutationError("invalid_block", f"{where}: text is too long or has control characters")
    lines = text.replace("\r\n", "\n").split("\n")
    if PROPERTY_LINE.match(lines[0]):
        raise MutationError(
            "invalid_block", f"{where}: put properties in 'properties', not in text"
        )
    for extra in lines[1:]:
        if BULLET_LINE.match(extra) or _HEADING_LINE.match(extra):
            raise MutationError(
                "invalid_block",
                f"{where}: continuation lines must not start a bullet or heading; "
                "use 'children' for nesting",
            )
        if PROPERTY_LINE.match(extra):
            raise MutationError(
                "invalid_block",
                f"{where}: continuation lines must not be 'key:: value' lines; use 'properties'",
            )
    return lines


def _validate_properties(props: Any, where: str) -> list[tuple[str, str]]:
    if props is None:
        return []
    if not isinstance(props, dict):
        raise MutationError("invalid_block", f"{where}: properties must be an object")
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for key, value in props.items():
        if not isinstance(key, str) or not _PROPERTY_KEY.match(key):
            raise MutationError("invalid_property", f"{where}: bad property name {key!r}")
        if property_key(key) in seen:
            raise MutationError("invalid_property", f"{where}: property {key!r} is given twice")
        seen.add(property_key(key))
        if not isinstance(value, str | int | float) or isinstance(value, bool):
            raise MutationError(
                "invalid_property", f"{where}: value of {key!r} must be text or a number"
            )
        text = str(value)
        if "\n" in text or "\r" in text or _CONTROL.search(text):
            raise MutationError("invalid_property", f"{where}: value of {key!r} must be one line")
        out.append((key, text.strip()))
    return out


@dataclass
class _Outline:
    """Serialized blocks: flat lines to write, and each block's relative depth and lines."""

    lines: list[str] = field(default_factory=list)
    blocks: list[tuple[int, list[str]]] = field(default_factory=list)

    def shape(self, base_depth: int) -> Shape:
        return [(base_depth + depth, _strip_lines(lines)) for depth, lines in self.blocks]


def _serialize(
    nodes: Any, indent: str, unit: str, depth: int, ids: _Ids, outline: _Outline
) -> _Outline:
    if not isinstance(nodes, list) or not nodes:
        raise MutationError("invalid_block", "blocks must be a non-empty list")
    if depth > MAX_OUTLINE_DEPTH:
        raise MutationError("invalid_block", f"blocks nest deeper than {MAX_OUTLINE_DEPTH}")
    for position, node in enumerate(nodes):
        where = f"blocks[{position}]" if depth == 0 else f"children[{position}]"
        if not isinstance(node, dict):
            raise MutationError("invalid_block", f"{where} must be an object")
        unknown = sorted(set(node) - {"text", "properties", "children", "persist_id"})
        if unknown:
            raise MutationError("invalid_block", f"{where}: unknown key(s) {unknown}")
        if len(outline.blocks) >= MAX_OUTLINE_NODES:
            raise MutationError(
                "invalid_block", f"more than {MAX_OUTLINE_NODES} blocks in one call"
            )
        text_lines = _validate_text(node.get("text"), where)
        props = _validate_properties(node.get("properties"), where)
        for slot, (key, value) in enumerate(props):
            if property_key(key) == "id":
                props[slot] = (key, ids.claim(value, where))
        if node.get("persist_id") is True and not any(property_key(k) == "id" for k, _ in props):
            props.append(("id", ids.mint()))
        own = [f"{indent}- {text_lines[0]}"]
        own += [f"{indent}  {key}:: {value}" for key, value in props]
        own += [f"{indent}  {extra}".rstrip() for extra in text_lines[1:]]
        outline.lines += own
        outline.blocks.append((depth, own))
        if node.get("children"):
            _serialize(node["children"], indent + unit, unit, depth + 1, ids, outline)
    return outline


def _leading(line: str) -> str:
    return line[: len(line) - len(line.lstrip(" \t"))]


def _indent_unit(doc: DocumentRecord) -> str:
    """Nesting unit used by this file (tab unless the file visibly uses spaces)."""
    for block in doc.blocks:
        if block.parent is None or not block.bulleted:
            continue
        parent = doc.blocks[block.parent]
        own = _leading(doc.lines[block.line_start - 1])
        above = _leading(doc.lines[parent.line_start - 1])
        if parent.bulleted and own.startswith(above) and len(own) > len(above):
            return own[len(above) :]
    return "\t"


def _child_indent(doc: DocumentRecord, parent: BlockRecord) -> str:
    if parent.children:
        return _leading(doc.lines[doc.blocks[parent.children[0]].line_start - 1])
    return _leading(doc.lines[parent.line_start - 1]) + _indent_unit(doc)


def _subtree_end_index(doc: DocumentRecord, block: BlockRecord) -> int:
    """Index (in ``doc.blocks``) just past ``block`` and all its descendants."""
    return block.index + 1 + len(doc.descendants(block))


# -- operations ------------------------------------------------------------------


def _run(fn: Any) -> dict[str, Any]:
    try:
        result: dict[str, Any] = fn()
        return result
    except MutationError as exc:
        return error(exc.code, exc.message, **exc.details)
    except QueryError as exc:
        return error(exc.code, exc.message)


def create_page(
    index: GraphIndex,
    title: str | None = None,
    journal_date: str | None = None,
    blocks: list[dict[str, Any]] | None = None,
    properties: dict[str, Any] | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Create an ordinary page (``title``) or a journal (``journal_date``)."""

    def work() -> dict[str, Any]:
        if bool(title) == bool(journal_date):
            raise MutationError("invalid_parameter", "give exactly one of title or journal_date")
        kind: PageKind
        if journal_date:
            day: date = parse_iso_date(journal_date, "journal_date")
            existing = index.journal(day)
            rel = index.layout.journal_relpath(day)
            kind = "journal"
        else:
            assert title is not None
            cleaned = title.strip()
            if (
                not cleaned
                or cleaned.startswith(".")
                or _CONTROL.search(cleaned)
                or "\n" in cleaned
            ):
                raise MutationError(
                    "invalid_parameter", "title is empty or has forbidden characters"
                )
            if index.layout.parse_date_reference(cleaned) is not None:
                raise MutationError(
                    "invalid_parameter", "that title is a journal date; use journal_date"
                )
            resolution = index.resolve(cleaned)
            taken = resolution.candidates if resolution.tier in _CREATING_TIERS else ()
            existing = taken[0] if taken else None
            rel = index.layout.page_relpath_for_title(cleaned)
            kind = "page"
        if existing is not None:
            raise MutationError(
                "already_exists", "a page or journal with that name exists", path=existing.rel_path
            )
        if _safe_path(index, rel).exists():
            raise MutationError("already_exists", f"a file already exists at {rel}", path=rel)
        page_props = _validate_properties(properties, "properties")
        if any(property_key(key) == "id" for key, _value in page_props):
            raise MutationError("invalid_property", "a page-level id:: is not supported")
        ids = _Ids(index, f"{rel}:new")
        lines = [f"{key}:: {value}" for key, value in page_props]
        if lines:
            lines.append("")
        expected: Shape | None = []
        if blocks:
            outline = _serialize(blocks, "", "\t", 0, ids, _Outline())
            lines += outline.lines
            expected = outline.shape(0)
        elif not lines:
            lines.append("-")
            expected = None
        data = ("\n".join(lines) + "\n").encode("utf-8")
        extra = {"persisted_ids": list(ids.new)}
        change = _Change("create_page", rel, kind, None, data, extra, ids.new, expected)
        return _commit(index, change, dry_run)

    return _run(work)


def append_blocks(
    index: GraphIndex,
    target: str,
    blocks: list[dict[str, Any]],
    create_journal_if_missing: bool = False,
    expected_sha256: str | None = None,
    expected_block_sha256: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Append blocks under a block (as its last children) or at the end of a page."""

    def work() -> dict[str, Any]:
        if not isinstance(target, str) or not target.strip():
            raise MutationError(
                "invalid_parameter", "target must be a block ref or a page/journal ref"
            )
        _require_revision(target, "the target block", expected_sha256)
        handle, _code = index.resolve_block(target)
        if handle is not None:
            loaded, parent = _find_block(index, target, expected_sha256, expected_block_sha256)
            if not parent.bulleted:
                raise MutationError(
                    "unbulleted_block_has_no_children",
                    "this block has no bullet, so nothing can nest under it; append to its page",
                    path=loaded.rel_path,
                )
            position = parent.subtree_end
            block_position = _subtree_end_index(loaded.doc, parent)
            base_depth = parent.depth + 1
            ids = _Ids(index, f"{loaded.rel_path}:{loaded.sha256}:{position}")
            indent, unit = _child_indent(loaded.doc, parent), _indent_unit(loaded.doc)
            outline = _serialize(blocks, indent, unit, 0, ids, _Outline())
            extra: dict[str, Any] = {"parent": parent.persisted_id or parent.locator}
        else:
            resolution = index.resolve(target)
            if resolution.ambiguous:
                raise MutationError(
                    "target_ambiguous",
                    f"{target!r} matches several documents; use an exact title or a path",
                    candidates=[describe_document(d) for d in resolution.candidates],
                )
            doc = resolution.doc
            if doc is None:
                day = index.layout.parse_date_reference(target)
                if day is None or _is_locator(target):
                    raise MutationError(
                        "target_not_found", f"no block, page or journal matches {target!r}"
                    )
                rel = index.layout.journal_relpath(day)
                if not create_journal_if_missing:
                    raise MutationError(
                        "journal_missing",
                        f"no journal for {day.isoformat()}; pass create_journal_if_missing=true",
                        path=rel,
                    )
                ids = _Ids(index, f"{rel}:new")
                outline = _serialize(blocks, "", "\t", 0, ids, _Outline())
                data = ("\n".join(outline.lines) + "\n").encode("utf-8")
                created = {
                    "parent": None,
                    "persisted_ids": list(ids.new),
                    "new_block_lines": {"start": 1, "end": len(outline.lines)},
                }
                new_journal = _Change(
                    "append_blocks", rel, "journal", None, data, created, ids.new, outline.shape(0)
                )
                return _commit(index, new_journal, dry_run)
            loaded = _load(index, doc.rel_path)
            _check_expected(loaded, expected_sha256)
            position = len(loaded.segments)
            block_position = len(loaded.doc.blocks)
            base_depth = 0
            ids = _Ids(index, f"{loaded.rel_path}:{loaded.sha256}:{position}")
            outline = _serialize(blocks, "", _indent_unit(loaded.doc), 0, ids, _Outline())
            extra = {"parent": None}
        fresh = [loaded.encode(line, position) for line in outline.lines]
        after = loaded.assemble([*loaded.segments[:position], *fresh, *loaded.segments[position:]])
        old_shape = _shape(loaded.doc)
        expected = [
            *old_shape[:block_position],
            *outline.shape(base_depth),
            *old_shape[block_position:],
        ]
        extra.update(
            {
                "persisted_ids": list(ids.new),
                "new_block_lines": {"start": position + 1, "end": position + len(fresh)},
            }
        )
        change = _Change(
            "append_blocks", loaded.rel_path, loaded.kind, loaded, after, extra, ids.new, expected
        )
        return _commit(index, change, dry_run)

    return _run(work)


def update_block(
    index: GraphIndex,
    ref: str,
    text: str | None = None,
    set_properties: dict[str, Any] | None = None,
    remove_properties: list[str] | None = None,
    persist_id: bool = False,
    expected_block_sha256: str | None = None,
    expected_sha256: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Change one block's text and/or properties; its children are untouched.

    Lines are edited where they stand. A property is replaced or removed at its own
    position and a new one goes after the last existing property (or after the first
    line), so a block whose properties and text are interleaved keeps that order.
    """

    def work() -> dict[str, Any]:
        _require_revision(ref, "the block", expected_sha256)
        loaded, block = _find_block(index, ref, expected_sha256, expected_block_sha256)
        doc = loaded.doc
        if text is None and not set_properties and not remove_properties and not persist_id:
            raise MutationError("invalid_parameter", "nothing to change")
        start = block.line_start - 1  # 0-based index of the block's first line
        first_line = doc.lines[start]
        base = _leading(first_line)
        bullet = BULLET_LINE.match(first_line) if block.bulleted else None
        marker = first_line[len(base) : bullet.end()] if bullet else ""
        continuation = base + ("  " if block.bulleted else "")
        prop_at = {p.line - 1: p for p in block.properties}

        # The block's own lines in order. Each is (role, content): content is an int (the
        # original line, reused byte for byte) or a str (new text). Roles: "first",
        # "body", or "prop:<lowercased key>".
        items: list[tuple[str, int | str]] = [("first", start)]
        for position in range(start + 1, block.line_end):
            prop = prop_at.get(position)
            items.append((f"prop:{property_key(prop.key)}" if prop else "body", position))

        if text is not None:
            new_text = _validate_text(text, "text")
            first_body = next((i for i, item in enumerate(items) if item[0] == "body"), None)
            items = [item for item in items if item[0] != "body"]
            items[0] = ("first", f"{base}{marker}{new_text[0]}")
            insert_at = first_body if first_body is not None else len(items)
            items[insert_at:insert_at] = [
                ("body", f"{continuation}{extra}".rstrip()) for extra in new_text[1:]
            ]

        def after_last_property() -> int:
            last = max(
                (i for i, item in enumerate(items) if item[0].startswith("prop:")), default=0
            )
            return last + 1

        removed: list[str] = []
        for key in remove_properties or []:
            if not isinstance(key, str):
                raise MutationError("invalid_property", "remove_properties must be a list of names")
            if property_key(key) == "id":
                raise MutationError(
                    "invalid_property", "removing id:: would break block references"
                )
            kept = [item for item in items if item[0] != f"prop:{property_key(key)}"]
            if len(kept) != len(items):
                removed.append(key)
            items = kept
        spelled = {property_key(p.key): p.key for p in block.properties}
        for key, value in _validate_properties(set_properties, "set_properties"):
            if property_key(key) == "id":
                raise MutationError("invalid_property", "use persist_id to add an id::")
            role = f"prop:{property_key(key)}"
            slot = next((i for i, item in enumerate(items) if item[0] == role), None)
            if slot is not None:
                items[slot] = (
                    role,
                    f"{continuation}{spelled.get(property_key(key), key)}:: {value}",
                )
            else:
                items.insert(after_last_property(), (role, f"{continuation}{key}:: {value}"))
        ids = _Ids(index, f"{loaded.rel_path}:{loaded.sha256}:{block.line_start}")
        new_id: str | None = block.persisted_id if persist_id else None
        if persist_id and not block.persisted_id:
            new_id = ids.mint()
            items.insert(after_last_property(), ("prop:id", f"{continuation}id:: {new_id}"))

        replacement = [
            loaded.segments[content] if isinstance(content, int) else loaded.encode(content, start)
            for _role, content in items
        ]
        after = loaded.assemble(
            [*loaded.segments[:start], *replacement, *loaded.segments[block.line_end :]]
        )
        new_own = [doc.lines[c] if isinstance(c, int) else c for _role, c in items]
        expected = _shape(doc)
        expected[block.index] = (block.depth, _strip_lines(new_own))
        extra = {
            "block": block.persisted_id or block.locator,
            "persisted_id": new_id,
            "removed_properties": removed,
            "block_sha256_before": doc.block_sha256(block),
        }
        change = _Change(
            "update_block", loaded.rel_path, loaded.kind, loaded, after, extra, ids.new, expected
        )
        return _commit(index, change, dry_run)

    return _run(work)


def move_block(
    index: GraphIndex,
    ref: str,
    new_parent: str | None = None,
    expected_sha256: str | None = None,
    expected_block_sha256: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Move a block with its subtree within one file.

    ``new_parent`` is a block in the same file (the block becomes its last
    child); omit it to make the block the last top-level block of the file.
    """

    def work() -> dict[str, Any]:
        _require_revision(ref, "the block to move", expected_sha256)
        if new_parent:
            _require_revision(new_parent, "the new parent", expected_sha256)
        loaded, block = _find_block(index, ref, expected_sha256, expected_block_sha256)
        doc = loaded.doc
        if not block.bulleted:
            raise MutationError("unsupported_move", "an unbulleted first block cannot be moved")
        first, last = block.line_start - 1, block.subtree_end  # segment slice [first, last)
        block_first, block_last = block.index, _subtree_end_index(doc, block)
        old_base = _leading(doc.lines[first])
        if new_parent:
            target_handle, code = index.resolve_block(new_parent)
            if target_handle is None:
                raise MutationError(code or "block_not_found", f"no block matches {new_parent!r}")
            if target_handle.doc.rel_path != loaded.rel_path:
                raise MutationError(
                    "cross_document_move_not_supported",
                    "moving between files needs two writes that cannot be made atomic together",
                )
            parent = doc.blocks[target_handle.block.index]
            if not parent.bulleted:
                raise MutationError(
                    "unbulleted_block_has_no_children", "the new parent has no bullet"
                )
            if block_first <= parent.index < block_last:
                raise MutationError("unsupported_move", "a block cannot move under itself")
            new_base = _child_indent(doc, parent)
            new_depth = parent.depth + 1
            insert_at = parent.subtree_end
            block_insert = _subtree_end_index(doc, parent)
        else:
            new_base = ""
            new_depth = 0
            insert_at = len(loaded.segments)
            block_insert = len(doc.blocks)
        moved: list[bytes] = []
        for position in range(first, last):
            line = doc.lines[position]
            shifted = new_base + line[len(old_base) :] if line.startswith(old_base) else line
            moved.append(shifted.encode("utf-8") + _terminator(loaded.segments[position]))
        segments = list(loaded.segments)
        if insert_at >= last:
            segments[insert_at:insert_at] = moved
            del segments[first:last]
        else:
            del segments[first:last]
            segments[insert_at:insert_at] = moved

        # The same move, expressed on the block tree, is what the result must parse to.
        old_shape = _shape(doc)
        travelling = [
            (new_depth + depth - block.depth, lines)
            for depth, lines in old_shape[block_first:block_last]
        ]
        remaining = old_shape[:block_first] + old_shape[block_last:]
        landing = (
            block_insert - (block_last - block_first)
            if block_first < block_insert
            else block_insert
        )
        expected = [*remaining[:landing], *travelling, *remaining[landing:]]
        extra = {"block": block.persisted_id or block.locator, "moved_lines": len(moved)}
        change = _Change(
            "move_block",
            loaded.rel_path,
            loaded.kind,
            loaded,
            loaded.assemble(segments),
            extra,
            [],
            expected,
        )
        return _commit(index, change, dry_run)

    return _run(work)


__all__ = [
    "GRAPH_ID_LOCK_NAME",
    "MutationError",
    "cross_process_locking_reliable",
    "append_blocks",
    "create_page",
    "move_block",
    "update_block",
]
