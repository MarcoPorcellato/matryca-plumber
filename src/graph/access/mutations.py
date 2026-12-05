"""Guarded, localized writes for pages and journals.

Every mutation follows one path:

1. Read the file's bytes and parse exactly those bytes.
2. Splice lines for the requested change; everything else is left byte-identical
   (no whole-file reserialization, original line endings and BOM kept).
3. Return a unified diff. With ``dry_run`` (the default) nothing else happens.
4. Otherwise check the read-only policy, take Matryca's per-file lock, verify
   the file still has the bytes from step 1, and commit atomically through
   ``atomic_write_bytes`` with an mtime baseline.

A caller may pin the version it reviewed with ``expected_sha256`` (whole file)
or ``expected_block_sha256`` (one block). Any mismatch is reported as a
conflict and nothing is written.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import os
import re
import stat as stat_module
import tempfile
import uuid as uuid_module
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from ..markdown_blocks import OCCConflictError, atomic_write_bytes, read_file_mtime_ns
from ..page_write_lock import page_rmw_lock
from ..path_sandbox import PathTraversalSecurityError, assert_path_within_graph
from ..post_write import emit_page_written
from ..safety.write_policy import GraphReadOnlyError, ensure_graph_write_allowed, is_graph_read_only
from .index import GraphIndex, build_document
from .model import BULLET_LINE, PROPERTY_LINE, UUID_TEXT, BlockRecord, DocumentRecord
from .query import QueryError, parse_iso_date
from .service import error, ok

MAX_OUTLINE_NODES = 200
MAX_OUTLINE_DEPTH = 8
MAX_TEXT_CHARS = 20_000
MAX_DIFF_CHARS = 12_000
_PROPERTY_KEY = re.compile(r"^[A-Za-z0-9Ͱ-Ͽἀ-῿][\w.\-]*$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BOM = b"\xef\xbb\xbf"


class MutationError(Exception):
    """A rejected mutation with a stable error code."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


@dataclass
class LoadedFile:
    """Bytes of one file plus the structure parsed from exactly those bytes."""

    rel_path: str
    path: Path
    data: bytes
    doc: DocumentRecord
    ends_with_newline: bool
    has_bom: bool

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def encode(self, lines: list[str]) -> bytes:
        text = self.doc.line_ending.join(lines)
        if lines and (self.ends_with_newline or not self.data):
            text += self.doc.line_ending
        return (_BOM if self.has_bom else b"") + text.encode("utf-8")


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
        info = os.lstat(path)
    except FileNotFoundError as exc:
        raise MutationError("document_not_found", f"no file at {rel_path}") from exc
    if stat_module.S_ISLNK(info.st_mode) or not stat_module.S_ISREG(info.st_mode):
        raise MutationError(
            "path_forbidden", "symbolic links and non-regular files are not written"
        )
    data = path.read_bytes()
    doc = build_document(index.layout, rel_path, kind, data, info.st_mtime_ns)
    if doc.parse_error:
        raise MutationError(
            "document_unparseable",
            f"{rel_path} could not be parsed ({doc.parse_error}); it is not modified",
        )
    return LoadedFile(
        rel_path=rel_path,
        path=path,
        data=data,
        doc=doc,
        ends_with_newline=data.endswith(b"\n"),
        has_bom=data.startswith(_BOM),
    )


def _find_block(index: GraphIndex, ref: str) -> tuple[LoadedFile, BlockRecord]:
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
    return loaded, loaded.doc.blocks[handle.block.index]


def _check_expected(loaded: LoadedFile, expected_sha256: str | None) -> None:
    if expected_sha256 and expected_sha256.strip().lower() != loaded.sha256:
        raise MutationError(
            "conflict_modified",
            "the file no longer matches expected_sha256; read it again before changing it",
            path=loaded.rel_path,
            expected_sha256=expected_sha256,
            current_sha256=loaded.sha256,
        )


def _diff(rel_path: str, before: bytes, after: bytes) -> tuple[str, bool]:
    old = before.decode("utf-8", errors="replace").splitlines()
    new = after.decode("utf-8", errors="replace").splitlines()
    lines = difflib.unified_diff(old, new, f"a/{rel_path}", f"b/{rel_path}", lineterm="", n=2)
    text = "\n".join(lines)
    if len(text) > MAX_DIFF_CHARS:
        return text[:MAX_DIFF_CHARS], True
    return text, False


def _commit(
    index: GraphIndex,
    operation: str,
    rel_path: str,
    before: bytes | None,
    after: bytes,
    dry_run: bool,
    extra: dict[str, Any],
) -> dict[str, Any]:
    """Preview or atomically apply one file change."""
    diff, diff_truncated = _diff(rel_path, before or b"", after)
    result: dict[str, Any] = {
        "operation": operation,
        "path": rel_path,
        "dry_run": dry_run,
        "applied": False,
        "created_file": before is None,
        "sha256_before": hashlib.sha256(before).hexdigest() if before is not None else None,
        "sha256_after": hashlib.sha256(after).hexdigest(),
        "diff": diff,
        "diff_truncated": diff_truncated,
        "read_only": is_graph_read_only(),
        **extra,
    }
    if before is not None and before == after:
        result["no_change"] = True
        return ok(**result)
    if dry_run:
        result["hint"] = "preview only; repeat with dry_run=false to apply exactly this change"
        return ok(**result)
    try:
        ensure_graph_write_allowed(index.root, operation=operation)
    except GraphReadOnlyError as exc:
        return error("graph_read_only", str(exc), operation=operation, path=rel_path)

    path = _safe_path(index, rel_path)
    try:
        with page_rmw_lock(path):
            if before is None:
                _create_exclusive(index, path, after)
            else:
                try:
                    current = path.read_bytes()
                except FileNotFoundError:
                    return error(
                        "conflict_modified", "the file was removed by another writer", path=rel_path
                    )
                if current != before:
                    return error(
                        "conflict_modified",
                        "the file was changed by another writer; nothing was written",
                        path=rel_path,
                        current_sha256=hashlib.sha256(current).hexdigest(),
                    )
                baseline = read_file_mtime_ns(path)
                if baseline is None:
                    return error(
                        "conflict_modified", "the file vanished before the write", path=rel_path
                    )
                atomic_write_bytes(
                    path,
                    after,
                    graph_root=index.root,
                    validate_block_refs=False,
                    baseline_mtime=baseline,
                )
    except OCCConflictError:
        return error(
            "conflict_modified",
            "the file was changed by another writer during the write; nothing was written",
            path=rel_path,
        )
    except FileExistsError:
        return error("already_exists", f"{rel_path} was created by another writer", path=rel_path)
    except GraphReadOnlyError as exc:
        return error("graph_read_only", str(exc), operation=operation, path=rel_path)
    finally:
        _remove_lock_sidecar(path)
    result["applied"] = True
    index.refresh()
    return ok(**result)


def _remove_lock_sidecar(path: Path) -> None:
    """Best-effort removal of the ``.<name>.matryca.lock`` file the page lock leaves behind.

    The lock file is an implementation detail of ``page_rmw_lock``; leaving it in the
    graph would be an unrelated change next to the user's notes. Lost updates stay
    impossible without it because every commit re-checks the file's bytes and mtime.
    """
    sidecar = path.parent / f".{path.name}.matryca.lock"
    with contextlib.suppress(OSError):
        sidecar.unlink(missing_ok=True)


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


# -- outline serialization -------------------------------------------------------


def _validate_text(text: Any, where: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        raise MutationError("invalid_block", f"{where}: text must be a non-empty string")
    if len(text) > MAX_TEXT_CHARS or _CONTROL.search(text):
        raise MutationError("invalid_block", f"{where}: text is too long or has control characters")
    lines = text.replace("\r\n", "\n").split("\n")
    for extra in lines[1:]:
        if BULLET_LINE.match(extra):
            raise MutationError(
                "invalid_block",
                f"{where}: continuation lines must not start a bullet; use 'children' for nesting",
            )
    if PROPERTY_LINE.match(lines[0]):
        raise MutationError(
            "invalid_block", f"{where}: put properties in 'properties', not in text"
        )
    return lines


def _validate_properties(props: Any, where: str) -> list[tuple[str, str]]:
    if props is None:
        return []
    if not isinstance(props, dict):
        raise MutationError("invalid_block", f"{where}: properties must be an object")
    out: list[tuple[str, str]] = []
    for key, value in props.items():
        if not isinstance(key, str) or not _PROPERTY_KEY.match(key):
            raise MutationError("invalid_property", f"{where}: bad property name {key!r}")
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
class _Counter:
    nodes: int = 0


def _serialize(
    index: GraphIndex,
    nodes: Any,
    indent: str,
    unit: str,
    depth: int,
    counter: _Counter,
    new_ids: list[str],
) -> list[str]:
    if not isinstance(nodes, list) or not nodes:
        raise MutationError("invalid_block", "blocks must be a non-empty list")
    if depth > MAX_OUTLINE_DEPTH:
        raise MutationError("invalid_block", f"blocks nest deeper than {MAX_OUTLINE_DEPTH}")
    lines: list[str] = []
    for position, node in enumerate(nodes):
        where = f"blocks[{position}]" if depth == 0 else f"children[{position}]"
        if not isinstance(node, dict):
            raise MutationError("invalid_block", f"{where} must be an object")
        unknown = sorted(set(node) - {"text", "properties", "children", "persist_id"})
        if unknown:
            raise MutationError("invalid_block", f"{where}: unknown key(s) {unknown}")
        counter.nodes += 1
        if counter.nodes > MAX_OUTLINE_NODES:
            raise MutationError(
                "invalid_block", f"more than {MAX_OUTLINE_NODES} blocks in one call"
            )
        text_lines = _validate_text(node.get("text"), where)
        props = _validate_properties(node.get("properties"), where)
        for key, value in props:
            if key.lower() == "id":
                if not UUID_TEXT.match(value) or index.blocks_with_id(value):
                    raise MutationError(
                        "invalid_property", f"{where}: id must be a new, valid UUID"
                    )
                new_ids.append(value.lower())
        if node.get("persist_id") is True and not any(k.lower() == "id" for k, _ in props):
            generated = str(uuid_module.uuid4())
            props.append(("id", generated))
            new_ids.append(generated)
        lines.append(f"{indent}- {text_lines[0]}")
        lines += [f"{indent}  {key}:: {value}" for key, value in props]
        lines += [f"{indent}  {extra}".rstrip() for extra in text_lines[1:]]
        if node.get("children"):
            lines += _serialize(
                index, node["children"], indent + unit, unit, depth + 1, counter, new_ids
            )
    return lines


def _leading(line: str) -> str:
    return line[: len(line) - len(line.lstrip(" \t"))]


def _indent_unit(doc: DocumentRecord) -> str:
    """Nesting unit used by this file (tab unless the file visibly uses spaces)."""
    for block in doc.blocks:
        if block.parent is None or not block.bulleted:
            continue
        parent = doc.blocks[block.parent]
        own, above = (
            _leading(doc.lines[block.line_start - 1]),
            _leading(doc.lines[parent.line_start - 1]),
        )
        if parent.bulleted and own.startswith(above) and len(own) > len(above):
            return own[len(above) :]
    return "\t"


def _child_indent(doc: DocumentRecord, parent: BlockRecord) -> str:
    if parent.children:
        return _leading(doc.lines[doc.blocks[parent.children[0]].line_start - 1])
    return _leading(doc.lines[parent.line_start - 1]) + _indent_unit(doc)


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
        if journal_date:
            day: date = parse_iso_date(journal_date, "journal_date")
            existing = index.journal(day)
            rel = index.layout.journal_relpath(day)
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
            existing = index.resolve_document(cleaned)
            rel = index.layout.page_relpath_for_title(cleaned)
        if existing is not None:
            raise MutationError(
                "already_exists", "a page or journal with that name exists", path=existing.rel_path
            )
        if _safe_path(index, rel).exists():
            raise MutationError("already_exists", f"a file already exists at {rel}", path=rel)
        new_ids: list[str] = []
        lines = [
            f"{key}:: {value}" for key, value in _validate_properties(properties, "properties")
        ]
        if lines:
            lines.append("")
        if blocks:
            lines += _serialize(index, blocks, "", "\t", 0, _Counter(), new_ids)
        elif not lines:
            lines.append("-")
        data = ("\n".join(lines) + "\n").encode("utf-8")
        return _commit(index, "create_page", rel, None, data, dry_run, {"persisted_ids": new_ids})

    return _run(work)


def append_blocks(
    index: GraphIndex,
    target: str,
    blocks: list[dict[str, Any]],
    create_journal_if_missing: bool = False,
    expected_sha256: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Append blocks under a block (as its last children) or at the end of a page."""

    def work() -> dict[str, Any]:
        if not isinstance(target, str) or not target.strip():
            raise MutationError(
                "invalid_parameter", "target must be a block ref or a page/journal ref"
            )
        new_ids: list[str] = []
        handle, _code = index.resolve_block(target)
        if handle is not None:
            loaded, parent = _find_block(index, target)
            _check_expected(loaded, expected_sha256)
            if not parent.bulleted:
                raise MutationError(
                    "unbulleted_block_has_no_children",
                    "this block has no bullet, so nothing can nest under it; append to its page",
                    path=loaded.rel_path,
                )
            indent = _child_indent(loaded.doc, parent)
            fresh = _serialize(
                index, blocks, indent, _indent_unit(loaded.doc), 0, _Counter(), new_ids
            )
            lines = list(loaded.doc.lines)
            lines[parent.subtree_end : parent.subtree_end] = fresh
            first_line = parent.subtree_end + 1
            extra: dict[str, Any] = {"parent": parent.persisted_id or parent.locator}
        else:
            doc = index.resolve_document(target)
            if doc is None:
                day = index.layout.parse_date_reference(target)
                if day is None:
                    raise MutationError(
                        "target_not_found", f"no block, page or journal matches {target!r}"
                    )
                if not create_journal_if_missing:
                    raise MutationError(
                        "journal_missing",
                        f"no journal for {day.isoformat()}; pass create_journal_if_missing=true",
                        path=index.layout.journal_relpath(day),
                    )
                rel = index.layout.journal_relpath(day)
                fresh = _serialize(index, blocks, "", "\t", 0, _Counter(), new_ids)
                data = ("\n".join(fresh) + "\n").encode("utf-8")
                return _commit(
                    index,
                    "append_blocks",
                    rel,
                    None,
                    data,
                    dry_run,
                    {"persisted_ids": new_ids, "new_block_lines": {"start": 1, "end": len(fresh)}},
                )
            loaded = _load(index, doc.rel_path)
            _check_expected(loaded, expected_sha256)
            fresh = _serialize(index, blocks, "", _indent_unit(loaded.doc), 0, _Counter(), new_ids)
            lines = list(loaded.doc.lines)
            while lines and not lines[-1].strip():
                lines.pop()
            first_line = len(lines) + 1
            lines += fresh
            extra = {"parent": None}
        after = loaded.encode(lines)
        extra.update(
            {
                "persisted_ids": new_ids,
                "new_block_lines": {"start": first_line, "end": first_line + len(fresh) - 1},
            }
        )
        return _commit(index, "append_blocks", loaded.rel_path, loaded.data, after, dry_run, extra)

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
    """Change one block's text and/or properties; its children are untouched."""

    def work() -> dict[str, Any]:
        loaded, block = _find_block(index, ref)
        _check_expected(loaded, expected_sha256)
        doc = loaded.doc
        current_hash = doc.block_sha256(block)
        if expected_block_sha256 and expected_block_sha256.strip().lower() != current_hash:
            raise MutationError(
                "conflict_modified",
                "the block no longer matches expected_block_sha256; read it again",
                current_block_sha256=current_hash,
            )
        if text is None and not set_properties and not remove_properties and not persist_id:
            raise MutationError("invalid_parameter", "nothing to change")
        own = doc.lines[block.line_start - 1 : block.line_end]
        base = _leading(own[0])
        bullet = BULLET_LINE.match(own[0]) if block.bulleted else None
        marker = own[0][len(base) : bullet.end()] if bullet else ""
        continuation = base + ("  " if block.bulleted else "")
        prop_lines = {p.line for p in block.properties}
        body = [
            doc.lines[n - 1]
            for n in range(block.line_start + 1, block.line_end + 1)
            if n not in prop_lines
        ]
        props: list[tuple[str, str, str]] = [  # key, value, verbatim line
            (p.key, p.value, doc.lines[p.line - 1]) for p in block.properties
        ]
        props_first = bool(prop_lines) and (not body or min(prop_lines) == block.line_start + 1)

        first = own[0]
        if text is not None:
            new_text = _validate_text(text, "text")
            first = f"{base}{marker}{new_text[0]}"
            body = [f"{continuation}{extra}".rstrip() for extra in new_text[1:]]

        removed: list[str] = []
        for key in remove_properties or []:
            if not isinstance(key, str):
                raise MutationError("invalid_property", "remove_properties must be a list of names")
            if key.lower() == "id":
                raise MutationError(
                    "invalid_property", "removing id:: would break block references"
                )
            kept = [p for p in props if p[0].lower() != key.lower()]
            if len(kept) != len(props):
                removed.append(key)
            props = kept
        new_id: str | None = None
        for key, value in _validate_properties(set_properties, "set_properties"):
            if key.lower() == "id":
                raise MutationError("invalid_property", "use persist_id to add an id::")
            line = f"{continuation}{key}:: {value}"
            for position, existing in enumerate(props):
                if existing[0].lower() == key.lower():
                    props[position] = (existing[0], value, f"{continuation}{existing[0]}:: {value}")
                    break
            else:
                props.append((key, value, line))
        if persist_id:
            if block.persisted_id:
                new_id = block.persisted_id
            else:
                new_id = str(uuid_module.uuid4())
                props.append(("id", new_id, f"{continuation}id:: {new_id}"))

        rendered = [p[2] for p in props]
        new_own = (
            [first, *rendered, *body] if props_first or not body else [first, *body, *rendered]
        )
        lines = list(doc.lines)
        lines[block.line_start - 1 : block.line_end] = new_own
        return _commit(
            index,
            "update_block",
            loaded.rel_path,
            loaded.data,
            loaded.encode(lines),
            dry_run,
            {
                "block": block.persisted_id or block.locator,
                "persisted_id": new_id,
                "removed_properties": removed,
                "block_sha256_before": current_hash,
            },
        )

    return _run(work)


def move_block(
    index: GraphIndex,
    ref: str,
    new_parent: str | None = None,
    expected_sha256: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Move a block with its subtree within one file.

    ``new_parent`` is a block in the same file (the block becomes its last
    child); omit it to make the block the last top-level block of the file.
    """

    def work() -> dict[str, Any]:
        loaded, block = _find_block(index, ref)
        _check_expected(loaded, expected_sha256)
        doc = loaded.doc
        if not block.bulleted:
            raise MutationError("unsupported_move", "an unbulleted first block cannot be moved")
        subtree = doc.lines[block.line_start - 1 : block.subtree_end]
        old_base = _leading(subtree[0])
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
            members = {block.index, *(d.index for d in doc.descendants(block))}
            if parent.index in members:
                raise MutationError("unsupported_move", "a block cannot move under itself")
            new_base = _child_indent(doc, parent)
            insert_after = parent.subtree_end
        else:
            new_base = ""
            insert_after = len(doc.lines)
        moved = [
            (new_base + line[len(old_base) :]) if line.startswith(old_base) else line
            for line in subtree
        ]
        lines = list(doc.lines)
        if insert_after >= block.subtree_end:
            lines[insert_after:insert_after] = moved
            del lines[block.line_start - 1 : block.subtree_end]
        else:
            del lines[block.line_start - 1 : block.subtree_end]
            lines[insert_after:insert_after] = moved
        return _commit(
            index,
            "move_block",
            loaded.rel_path,
            loaded.data,
            loaded.encode(lines),
            dry_run,
            {"block": block.persisted_id or block.locator, "moved_lines": len(moved)},
        )

    return _run(work)


__all__ = ["MutationError", "append_blocks", "create_page", "move_block", "update_block"]
