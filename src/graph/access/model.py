"""Document and block records with exact source provenance.

Structure (tree, own-line ranges, which lines are properties) comes from
Matryca's bounded parser. Text is never reconstructed: every excerpt handed to
a caller is sliced from the file's own lines, so it is verbatim.

Identity is explicit. ``persisted_id`` is an ``id::`` value found on disk.
Blocks without one are addressed by a *locator* (``path#Lline``), which is
synthetic: it changes when lines above the block are edited and is never
written to the graph by a read.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import unquote

from .layout import PageKind

BULLET_LINE = re.compile(r"^([ \t]*)[-*+](?:[ \t]+|$)")
PROPERTY_LINE = re.compile(r"^[ \t]*([\w.\-]+)::[ \t]?(.*)$")
UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_PAGE_REF = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
_BLOCK_REF = re.compile(r"\(\(([0-9a-fA-F]{8}-[0-9a-fA-F\-]{27})\)\)")
_HASH_TAG = re.compile(r"(?:^|(?<=[\s(\[,]))#([^\s#,.;:!?\]\[()+][^\s#,;!?\]\[()]*)")
_ASSET = re.compile(r"(?:\.\./|\./)?(assets/[^\s)\]\"'>]+)")
_ALIAS_LINE = re.compile(r"^[ \t]*alias(?:es)?::.*$", re.MULTILINE | re.IGNORECASE)
LOCATOR = re.compile(r"^(?P<path>.+\.md)#L(?P<line>\d+)$")

# Properties whose comma-separated values are page references even without
# ``[[ ]]`` (Logseq semantics for tags and aliases).
REFERENCE_LIST_PROPERTIES = frozenset({"tags", "alias", "aliases", "page-tags"})


def property_key(name: str) -> str:
    """Canonical form of a property name, used wherever two names are compared.

    Logseq treats ``Record_Date``, ``record_date`` and ``record-date`` as one property.
    Indexing, queries, validation and mutations all compare names through this function;
    the spelling written on disk is never changed by it.
    """
    return name.strip().lower().replace("_", "-")


def split_reference_list(value: str) -> list[str]:
    """Split a ``tags::``-style value into page names (``[[A B]], c`` → A B, c)."""
    out: list[str] = []
    for part in re.split(r",\s*(?![^\[]*\]\])", value):
        item = part.strip()
        if item.startswith("#"):
            item = item[1:]
        if item.startswith("[[") and item.endswith("]]"):
            item = item[2:-2]
        item = item.strip()
        if item:
            out.append(item)
    return out


def _unique(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


@dataclass(frozen=True)
class PropertyEntry:
    """One ``key:: value`` line as written on disk."""

    key: str
    value: str
    line: int

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "value": self.value, "line": self.line}


@dataclass(frozen=True)
class References:
    """Outgoing references found in a span of verbatim text."""

    page_refs: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    block_refs: tuple[str, ...] = ()
    attachments: tuple[str, ...] = ()


def extract_references(text: str, properties: tuple[PropertyEntry, ...] = ()) -> References:
    """Find page links, tags, block references and asset paths in ``text``."""
    masked = _INLINE_CODE.sub(lambda m: " " * len(m.group(0)), text)
    # An alias names the page itself; it is not an outgoing link.
    masked = _ALIAS_LINE.sub("", masked)
    page_refs = [m.group(1).strip() for m in _PAGE_REF.finditer(masked)]
    tags = [m.group(1).rstrip(".,:") for m in _HASH_TAG.finditer(_PAGE_REF.sub(" ", masked))]
    tags += [m.group(1).strip() for m in re.finditer(r"#\[\[([^\[\]\n]+?)\]\]", masked)]
    for prop in properties:
        key = property_key(prop.key)
        if key in REFERENCE_LIST_PROPERTIES and key not in ("alias", "aliases"):
            items = split_reference_list(prop.value)
            page_refs += items
            tags += items
    block_refs = [m.group(1).lower() for m in _BLOCK_REF.finditer(masked)]
    attachments = [unquote(m.group(1)) for m in _ASSET.finditer(text)]
    return References(
        page_refs=_unique([r for r in page_refs if r]),
        tags=_unique([t for t in tags if t]),
        block_refs=_unique(block_refs),
        attachments=_unique(attachments),
    )


@dataclass
class BlockRecord:
    """One outliner block. Line numbers are 1-based and inclusive."""

    rel_path: str
    index: int
    parent: int | None
    depth: int
    line_start: int
    line_end: int
    subtree_end: int
    bulleted: bool
    is_pre_block: bool
    properties: tuple[PropertyEntry, ...]
    persisted_id: str | None
    refs: References
    children: list[int] = field(default_factory=list)

    @property
    def locator(self) -> str:
        return f"{self.rel_path}#L{self.line_start}"

    def property_value(self, key: str) -> str | None:
        wanted = property_key(key)
        for prop in self.properties:
            if property_key(prop.key) == wanted:
                return prop.value
        return None


@dataclass
class DocumentRecord:
    """One Markdown file of the graph: an ordinary page or a journal."""

    rel_path: str
    kind: PageKind
    title: str
    file_title: str
    journal_date: date | None
    aliases: tuple[str, ...]
    page_properties: tuple[PropertyEntry, ...]
    lines: list[str]
    line_ending: str
    sha256: str
    size: int
    mtime_ns: int
    blocks: list[BlockRecord] = field(default_factory=list)
    roots: list[int] = field(default_factory=list)
    page_refs: References = field(default_factory=References)
    parse_error: str | None = None

    def own_text(self, block: BlockRecord) -> str:
        return "\n".join(self.lines[block.line_start - 1 : block.line_end])

    def subtree_text(self, block: BlockRecord) -> str:
        return "\n".join(self.lines[block.line_start - 1 : block.subtree_end])

    def first_line(self, block: BlockRecord) -> str:
        raw = self.lines[block.line_start - 1] if block.line_start <= len(self.lines) else ""
        match = BULLET_LINE.match(raw)
        return raw[match.end() :].strip() if match else raw.strip()

    def content_text(self, block: BlockRecord) -> str:
        """Own text without the bullet marker and without property lines."""
        prop_lines = {p.line for p in block.properties}
        out: list[str] = []
        for number in range(block.line_start, block.line_end + 1):
            if number in prop_lines:
                continue
            out.append(
                self.first_line(block)
                if number == block.line_start
                else self.lines[number - 1].strip()
            )
        return "\n".join(out)

    def block_sha256(self, block: BlockRecord) -> str:
        return hashlib.sha256(self.own_text(block).encode("utf-8")).hexdigest()

    def ancestors(self, block: BlockRecord) -> list[BlockRecord]:
        """Ancestors from the root down to the direct parent."""
        chain: list[BlockRecord] = []
        current = block.parent
        while current is not None:
            chain.append(self.blocks[current])
            current = self.blocks[current].parent
        chain.reverse()
        return chain

    def descendants(self, block: BlockRecord) -> list[BlockRecord]:
        out: list[BlockRecord] = []
        stack = list(reversed(block.children))
        while stack:
            child = self.blocks[stack.pop()]
            out.append(child)
            stack.extend(reversed(child.children))
        return out

    def page_property_value(self, key: str) -> str | None:
        wanted = property_key(key)
        for prop in self.page_properties:
            if property_key(prop.key) == wanted:
                return prop.value
        return None


def parse_block_ref(reference: str) -> tuple[str, str]:
    """Canonical form of a block reference, shared by resolution and validation.

    Returns ``("uuid", id)``, ``("locator", "path#Lline")`` or ``("invalid", text)``.
    Surrounding whitespace and one pair of ``(( ))`` are removed first, so every caller
    sees the same kind for the same reference however it was written.
    """
    text = reference.strip()
    if text.startswith("((") and text.endswith("))"):
        text = text[2:-2].strip()
    if UUID_TEXT.match(text):
        return "uuid", text.lower()
    if LOCATOR.match(text):
        return "locator", text
    return "invalid", text


__all__ = [
    "BULLET_LINE",
    "LOCATOR",
    "PROPERTY_LINE",
    "REFERENCE_LIST_PROPERTIES",
    "UUID_TEXT",
    "BlockRecord",
    "DocumentRecord",
    "PropertyEntry",
    "References",
    "extract_references",
    "parse_block_ref",
    "property_key",
    "split_reference_list",
]
