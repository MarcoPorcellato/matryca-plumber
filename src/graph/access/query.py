"""Structured block filters with explicit AND/OR/NOT and date semantics.

A filter is a JSON object with exactly one key. Combinators:

``{"all": [f, ...]}``   every sub-filter matches (AND)
``{"any": [f, ...]}``   at least one sub-filter matches (OR)
``{"not": f}``          the sub-filter does not match
``{"ancestor": f}``     some ancestor block matches ``f``
``{"descendant": f}``   some descendant block matches ``f``

Leaves test one block (and the document that owns it). Property filters read
parsed ``key:: value`` entries; they never scan raw Markdown for substrings.

Three kinds of date are kept apart:

``journal_date``    the day encoded in the journal file name
``block_date``      a date written in the block's *own* property (default ``date``)
``effective_date``  the block's own property date, else the nearest ancestor's,
                    else a page-level property date, else the journal date.
                    Results name which of these supplied the value.

File timestamps are never used as dates.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from .index import BlockHandle, GraphIndex
from .model import (
    UUID_TEXT,
    BlockRecord,
    DocumentRecord,
    PropertyEntry,
    property_key,
    split_reference_list,
)
from .textnorm import MATCH_MODES, TextMatcher, fold_key

Predicate = Callable[[BlockHandle], bool]

PROPERTY_OPS = ("exists", "equals", "contains", "references", "matches")
_ISO_IN_TEXT = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_REF_IN_TEXT = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
MAX_FILTER_DEPTH = 8
MAX_FILTER_NODES = 64


class QueryError(ValueError):
    """A filter or parameter the caller can correct."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class DateRange:
    """Inclusive calendar range; either bound may be open."""

    start: date | None
    end: date | None

    def contains(self, value: date) -> bool:
        if self.start is not None and value < self.start:
            return False
        return not (self.end is not None and value > self.end)


@dataclass(frozen=True)
class EffectiveDate:
    value: date
    source: str  # block_property | ancestor_property | page_property | journal
    origin: str | None  # locator of the block that carries the property, if any


def _require_mapping(spec: Any, where: str) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise QueryError("invalid_filter", f"{where} must be an object")
    return spec


def _only_keys(spec: dict[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(spec) - allowed)
    if extra:
        raise QueryError(
            "invalid_filter", f"{where}: unknown key(s) {extra}; allowed: {sorted(allowed)}"
        )


def parse_iso_date(text: Any, where: str) -> date:
    if not isinstance(text, str):
        raise QueryError("invalid_date", f"{where} must be an ISO date string (YYYY-MM-DD)")
    try:
        return date.fromisoformat(text.strip())
    except ValueError as exc:
        raise QueryError("invalid_date", f"{where}: {text!r} is not YYYY-MM-DD") from exc


def parse_date_range(spec: Any, where: str, extra_keys: frozenset[str] = frozenset()) -> DateRange:
    """Parse ``{"from": d, "to": d}`` or ``{"on": d}`` (bounds inclusive)."""
    mapping = _require_mapping(spec, where)
    _only_keys(mapping, {"from", "to", "on"} | set(extra_keys), where)
    if "on" in mapping:
        if "from" in mapping or "to" in mapping:
            raise QueryError("invalid_filter", f"{where}: use either 'on' or 'from'/'to'")
        day = parse_iso_date(mapping["on"], f"{where}.on")
        return DateRange(day, day)
    start = parse_iso_date(mapping["from"], f"{where}.from") if "from" in mapping else None
    end = parse_iso_date(mapping["to"], f"{where}.to") if "to" in mapping else None
    if start is None and end is None:
        raise QueryError("invalid_filter", f"{where}: give 'on', 'from' or 'to'")
    if start is not None and end is not None and start > end:
        raise QueryError("invalid_date", f"{where}: 'from' is after 'to'")
    return DateRange(start, end)


class QueryCompiler:
    """Compile filter objects against one :class:`GraphIndex` generation."""

    def __init__(self, index: GraphIndex) -> None:
        self.index = index
        self._nodes = 0

    # -- dates -----------------------------------------------------------------

    def dates_in_value(self, value: str) -> list[date]:
        """All dates named in a property value (journal links, titles, ISO dates)."""
        found: list[date] = []
        for match in _REF_IN_TEXT.finditer(value):
            day = self.index.layout.parse_date_reference(match.group(1))
            if day is not None:
                found.append(day)
        remainder = _REF_IN_TEXT.sub(" ", value)
        for match in _ISO_IN_TEXT.finditer(remainder):
            try:
                found.append(date(int(match.group(1)), int(match.group(2)), int(match.group(3))))
            except ValueError:
                continue
        if not found:
            whole = self.index.layout.parse_date_reference(value)
            if whole is not None:
                found.append(whole)
        return list(dict.fromkeys(found))

    def block_dates(self, block: BlockRecord, prop: str = "date") -> list[date]:
        value = block.property_value(prop)
        return self.dates_in_value(value) if value else []

    def effective_date(self, handle: BlockHandle, prop: str = "date") -> EffectiveDate | None:
        own = self.block_dates(handle.block, prop)
        if own:
            return EffectiveDate(own[0], "block_property", handle.block.locator)
        for ancestor in reversed(handle.doc.ancestors(handle.block)):
            inherited = self.block_dates(ancestor, prop)
            if inherited:
                return EffectiveDate(inherited[0], "ancestor_property", ancestor.locator)
        page_value = handle.doc.page_property_value(prop)
        if page_value:
            page_dates = self.dates_in_value(page_value)
            if page_dates:
                return EffectiveDate(page_dates[0], "page_property", None)
        if handle.doc.journal_date is not None:
            return EffectiveDate(handle.doc.journal_date, "journal", None)
        return None

    # -- compilation -----------------------------------------------------------

    def compile(self, spec: Any, depth: int = 0) -> Predicate:
        if depth > MAX_FILTER_DEPTH:
            raise QueryError(
                "filter_too_deep", f"filters may nest at most {MAX_FILTER_DEPTH} levels"
            )
        self._nodes += 1
        if self._nodes > MAX_FILTER_NODES:
            raise QueryError(
                "filter_too_large", f"filters may hold at most {MAX_FILTER_NODES} nodes"
            )
        mapping = _require_mapping(spec, "filter")
        if len(mapping) != 1:
            raise QueryError(
                "invalid_filter",
                "each filter object needs exactly one key; combine filters with 'all' or 'any'",
            )
        key, value = next(iter(mapping.items()))
        builder = getattr(self, f"_f_{key}", None)
        if builder is None:
            raise QueryError("unknown_filter", f"unknown filter {key!r}; see supported_filters")
        predicate: Predicate = builder(value, depth)
        return predicate

    def _sub(self, value: Any, depth: int, where: str) -> list[Predicate]:
        if not isinstance(value, list) or not value:
            raise QueryError("invalid_filter", f"'{where}' needs a non-empty list of filters")
        return [self.compile(item, depth + 1) for item in value]

    def _f_all(self, value: Any, depth: int) -> Predicate:
        parts = self._sub(value, depth, "all")
        return lambda h: all(p(h) for p in parts)

    def _f_any(self, value: Any, depth: int) -> Predicate:
        parts = self._sub(value, depth, "any")
        return lambda h: any(p(h) for p in parts)

    def _f_not(self, value: Any, depth: int) -> Predicate:
        inner = self.compile(value, depth + 1)
        return lambda h: not inner(h)

    def _f_ancestor(self, value: Any, depth: int) -> Predicate:
        inner = self.compile(value, depth + 1)
        return lambda h: any(inner(BlockHandle(h.doc, a)) for a in h.doc.ancestors(h.block))

    def _f_descendant(self, value: Any, depth: int) -> Predicate:
        inner = self.compile(value, depth + 1)
        return lambda h: any(inner(BlockHandle(h.doc, d)) for d in h.doc.descendants(h.block))

    # -- text ------------------------------------------------------------------

    def _f_text(self, value: Any, _depth: int) -> Predicate:
        if isinstance(value, str):
            value = {"value": value}
        spec = _require_mapping(value, "text")
        _only_keys(spec, {"value", "match", "in"}, "text")
        scope = spec.get("in", "any")
        if scope not in ("content", "properties", "any"):
            raise QueryError("invalid_filter", "text.in must be content, properties or any")
        matcher = self._matcher(spec.get("value"), spec.get("match", "normalized"), "text")

        def predicate(h: BlockHandle) -> bool:
            if scope == "any":
                return matcher.search(h.doc.own_text(h.block))
            if scope == "content":
                return matcher.search(h.doc.content_text(h.block))
            return any(matcher.search(f"{p.key}:: {p.value}") for p in h.block.properties)

        return predicate

    def _matcher(self, value: Any, mode: Any, where: str) -> TextMatcher:
        if not isinstance(value, str) or not value:
            raise QueryError("invalid_filter", f"{where}.value must be a non-empty string")
        if mode not in MATCH_MODES:
            raise QueryError("invalid_filter", f"{where}.match must be one of {list(MATCH_MODES)}")
        try:
            return TextMatcher(value, mode)
        except ValueError as exc:
            raise QueryError("invalid_filter", f"{where}: {exc}") from exc

    # -- properties ------------------------------------------------------------

    def _property_test(self, value: Any, where: str) -> Callable[[tuple[PropertyEntry, ...]], bool]:
        spec = _require_mapping(value, where)
        _only_keys(spec, {"name", "op", "value", "match"}, where)
        name = spec.get("name")
        if not isinstance(name, str) or not name.strip():
            raise QueryError("invalid_filter", f"{where}.name must be a property name")
        op = spec.get("op", "exists" if "value" not in spec else "equals")
        if op not in PROPERTY_OPS:
            raise QueryError("invalid_filter", f"{where}.op must be one of {list(PROPERTY_OPS)}")
        wanted = property_key(name)

        def entries(props: tuple[PropertyEntry, ...]) -> list[PropertyEntry]:
            return [p for p in props if property_key(p.key) == wanted]

        if op == "exists":
            if "value" in spec:
                raise QueryError("invalid_filter", f"{where}: op 'exists' takes no value")
            return lambda props: bool(entries(props))
        raw = spec.get("value")
        if op == "references":
            if not isinstance(raw, str) or not raw.strip():
                raise QueryError("invalid_filter", f"{where}.value must name a page")
            same = self._same_target(raw)
            return lambda props: any(
                same(item) for p in entries(props) for item in self._value_references(p)
            )
        mode = "regex" if op == "matches" else spec.get("match", "normalized")
        matcher = self._matcher(raw, mode, where)
        if op == "equals":
            return lambda props: any(
                matcher.equals(candidate)
                for p in entries(props)
                for candidate in self._equality_candidates(p)
            )
        return lambda props: any(matcher.search(p.value) for p in entries(props))

    @staticmethod
    def _value_references(prop: PropertyEntry) -> list[str]:
        refs = [m.group(1).strip() for m in _REF_IN_TEXT.finditer(prop.value)]
        refs += [item for item in split_reference_list(prop.value) if item not in refs]
        return refs

    @staticmethod
    def _equality_candidates(prop: PropertyEntry) -> list[str]:
        value = prop.value.strip()
        candidates = [value]
        single = re.fullmatch(r"#?\[\[([^\[\]\n]+?)\]\]", value)
        if single:
            candidates.append(single.group(1))
        return candidates

    def _same_target(self, name: str) -> Callable[[str], bool]:
        """Compare page names through titles, aliases and journal dates."""
        cleaned = name.strip()
        if cleaned.startswith("[[") and cleaned.endswith("]]"):
            cleaned = cleaned[2:-2].strip()
        if cleaned.startswith("#"):
            cleaned = cleaned[1:]
        key = fold_key(cleaned)
        target = self.index.resolve_document(cleaned)

        def same(candidate: str) -> bool:
            if fold_key(candidate) == key:
                return True
            if target is None:
                return False
            other = self.index.resolve_document(candidate)
            return other is not None and other.rel_path == target.rel_path

        return same

    def _f_property(self, value: Any, _depth: int) -> Predicate:
        test = self._property_test(value, "property")
        return lambda h: test(h.block.properties)

    def _f_page_property(self, value: Any, _depth: int) -> Predicate:
        test = self._property_test(value, "page_property")
        return lambda h: test(h.doc.page_properties)

    # -- references ------------------------------------------------------------

    def _name(self, value: Any, where: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise QueryError("invalid_filter", f"{where} must be a non-empty string")
        return value

    def _f_tag(self, value: Any, _depth: int) -> Predicate:
        same = self._same_target(self._name(value, "tag"))
        return lambda h: any(same(tag) for tag in h.block.refs.tags)

    def _f_links_to(self, value: Any, _depth: int) -> Predicate:
        same = self._same_target(self._name(value, "links_to"))
        return lambda h: any(same(ref) for ref in (*h.block.refs.page_refs, *h.block.refs.tags))

    def _uuid(self, value: Any, where: str) -> str:
        text = self._name(value, where).strip()
        if text.startswith("((") and text.endswith("))"):
            text = text[2:-2].strip()
        if not UUID_TEXT.match(text):
            raise QueryError("invalid_filter", f"{where} must be a block UUID")
        return text.lower()

    def _f_block_ref(self, value: Any, _depth: int) -> Predicate:
        uuid = self._uuid(value, "block_ref")
        return lambda h: uuid in h.block.refs.block_refs

    def _f_id(self, value: Any, _depth: int) -> Predicate:
        uuid = self._uuid(value, "id")
        return lambda h: h.block.persisted_id == uuid

    def _bool(self, value: Any, where: str) -> bool:
        if not isinstance(value, bool):
            raise QueryError("invalid_filter", f"{where} must be true or false")
        return value

    def _f_has_id(self, value: Any, _depth: int) -> Predicate:
        wanted = self._bool(value, "has_id")
        return lambda h: (h.block.persisted_id is not None) is wanted

    def _f_attachment(self, value: Any, _depth: int) -> Predicate:
        if isinstance(value, bool):
            return lambda h: bool(h.block.refs.attachments) is value
        if isinstance(value, str):
            value = {"path": value}
        spec = _require_mapping(value, "attachment")
        _only_keys(spec, {"path", "extension"}, "attachment")
        needle = fold_key(str(spec["path"])) if "path" in spec else None
        extension = str(spec["extension"]).lower().lstrip(".") if "extension" in spec else None
        if needle is None and extension is None:
            raise QueryError("invalid_filter", "attachment needs 'path' and/or 'extension'")

        def predicate(h: BlockHandle) -> bool:
            for asset in h.block.refs.attachments:
                if needle is not None and needle not in fold_key(asset):
                    continue
                if extension is not None and not asset.lower().endswith("." + extension):
                    continue
                return True
            return False

        return predicate

    # -- location --------------------------------------------------------------

    def _f_source(self, value: Any, _depth: int) -> Predicate:
        if value not in ("pages", "journals"):
            raise QueryError("invalid_filter", "source must be 'pages' or 'journals'")
        kind = "page" if value == "pages" else "journal"
        return lambda h: h.doc.kind == kind

    def _f_page(self, value: Any, _depth: int) -> Predicate:
        name = self._name(value, "page")
        resolution = self.index.resolve(name)
        if resolution.ambiguous:
            paths = ", ".join(d.rel_path for d in resolution.candidates)
            raise QueryError("page_ambiguous", f"{name!r} matches several documents: {paths}")
        doc = resolution.doc
        if doc is None:
            raise QueryError("page_not_found", f"no page or journal matches {name!r}")
        rel = doc.rel_path
        return lambda h: h.doc.rel_path == rel

    def _f_journal_date(self, value: Any, _depth: int) -> Predicate:
        window = parse_date_range(value, "journal_date")
        return lambda h: h.doc.journal_date is not None and window.contains(h.doc.journal_date)

    def _date_property(self, value: Any, where: str) -> tuple[DateRange, str]:
        spec = _require_mapping(value, where)
        prop = spec.get("property", "date")
        if not isinstance(prop, str) or not prop.strip():
            raise QueryError("invalid_filter", f"{where}.property must be a property name")
        return parse_date_range(spec, where, frozenset({"property"})), prop.strip()

    def _f_block_date(self, value: Any, _depth: int) -> Predicate:
        window, prop = self._date_property(value, "block_date")
        return lambda h: any(window.contains(d) for d in self.block_dates(h.block, prop))

    def _f_effective_date(self, value: Any, _depth: int) -> Predicate:
        window, prop = self._date_property(value, "effective_date")

        def predicate(h: BlockHandle) -> bool:
            resolved = self.effective_date(h, prop)
            return resolved is not None and window.contains(resolved.value)

        return predicate

    def _f_depth(self, value: Any, _depth: int) -> Predicate:
        spec = _require_mapping(value, "depth")
        _only_keys(spec, {"min", "max"}, "depth")
        low, high = spec.get("min", 0), spec.get("max")
        if not isinstance(low, int) or (high is not None and not isinstance(high, int)):
            raise QueryError("invalid_filter", "depth.min and depth.max must be integers")
        return lambda h: h.block.depth >= low and (high is None or h.block.depth <= high)

    def _f_is_pre_block(self, value: Any, _depth: int) -> Predicate:
        wanted = self._bool(value, "is_pre_block")
        return lambda h: h.block.is_pre_block is wanted

    def _f_has_children(self, value: Any, _depth: int) -> Predicate:
        wanted = self._bool(value, "has_children")
        return lambda h: bool(h.block.children) is wanted


SUPPORTED_FILTERS: dict[str, str] = {
    "all": "list of filters; all must match (AND)",
    "any": "list of filters; at least one must match (OR)",
    "not": "one filter; must not match",
    "ancestor": "one filter; some ancestor block must match",
    "descendant": "one filter; some descendant block must match",
    "text": "string, or {value, match: normalized|casefold|exact|regex, "
    "in: any|content|properties}",
    "property": "{name, op: exists|equals|contains|references|matches, value, match}",
    "page_property": "same shape as property; tests page-level and first-block properties",
    "tag": "page name; matches #tag, #[[tag]] and tags:: entries (alias-aware)",
    "links_to": "page name, alias or journal date; matches [[links]] and tags",
    "block_ref": "UUID; block contains ((uuid))",
    "id": "UUID; block's persisted id:: equals it",
    "has_id": "boolean; block has a persisted id::",
    "attachment": "true|false, path substring, or {path, extension}",
    "source": "'pages' or 'journals'",
    "page": "page title, alias, journal date or graph-relative path",
    "journal_date": "{from, to} or {on}; ISO dates, inclusive; journal file date",
    "block_date": "{property='date', from, to, on}; date in the block's own property",
    "effective_date": "{property='date', from, to, on}; own, ancestor, page, then journal date",
    "depth": "{min, max}; 0 is a top-level block",
    "is_pre_block": "boolean; the unbulleted first block of a file",
    "has_children": "boolean",
}


def describe_document(doc: DocumentRecord) -> dict[str, Any]:
    """Identity of a page or journal plus the revision (file sha256) that was read."""
    return {
        "path": doc.rel_path,
        "kind": doc.kind,
        "title": doc.title,
        "journal_date": doc.journal_date.isoformat() if doc.journal_date else None,
        "sha256": doc.sha256,
    }


__all__ = [
    "PROPERTY_OPS",
    "SUPPORTED_FILTERS",
    "DateRange",
    "EffectiveDate",
    "QueryCompiler",
    "QueryError",
    "describe_document",
    "parse_date_range",
    "parse_iso_date",
]
