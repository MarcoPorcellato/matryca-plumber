"""Content-free records for Markdown pages excluded from a graph view (not valid UTF-8).

A page whose bytes are not valid UTF-8 cannot be read under the strict contract
(``utf-8`` / ``utf-8-sig``, ``errors="strict"``). In-memory graph views (AST cache,
alias index) leave it out and record *that* it was left out. Records carry only the
graph-relative path, the codec name, the decoder's fixed reason text and the byte
offset. They never carry page bytes or page text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_DETAIL_RE = re.compile(r"^(?P<codec>[^:]+): (?P<reason>.+) at byte (?P<offset>\d+)$")


def format_decode_detail(exc: UnicodeDecodeError) -> str:
    """Codec, fixed reason text and byte offset of ``exc`` (never the bytes themselves)."""
    return f"{exc.encoding}: {exc.reason} at byte {exc.start}"


@dataclass(frozen=True, slots=True)
class DecodeExclusion:
    """One page excluded because it is not valid UTF-8."""

    path: str
    codec: str
    reason: str
    offset: int

    @property
    def detail(self) -> str:
        return f"{self.codec}: {self.reason} at byte {self.offset}"

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "codec": self.codec,
            "reason": self.reason,
            "offset": self.offset,
        }


def decode_exclusion_from_error(rel_path: str, exc: UnicodeDecodeError) -> DecodeExclusion:
    """Build the record from a decoder error."""
    return DecodeExclusion(
        path=rel_path, codec=str(exc.encoding), reason=str(exc.reason), offset=int(exc.start)
    )


def decode_exclusion_from_detail(rel_path: str, detail: str) -> DecodeExclusion:
    """Build the record from ``BoundedGraphParseFailure.detail`` (same format as above)."""
    match = _DETAIL_RE.match(detail)
    if match is None:
        return DecodeExclusion(path=rel_path, codec="utf-8", reason="not valid UTF-8", offset=-1)
    return DecodeExclusion(
        path=rel_path,
        codec=match.group("codec"),
        reason=match.group("reason"),
        offset=int(match.group("offset")),
    )


class NonUtf8PageError(ValueError):
    """A Markdown page is not valid UTF-8, so Plumber refuses to read-for-rewrite or replace it.

    Raised by strict write-path reads and by the central atomic write guard. The message and
    :attr:`exclusion` are content-free (path, codec, fixed reason text, byte offset). Plumber
    never converts such a page: the operator re-saves it as UTF-8.
    """

    def __init__(self, path: str | Path, exclusion: DecodeExclusion) -> None:
        self.path = str(path)
        self.exclusion = exclusion
        super().__init__(
            f"Refusing to modify {self.path}: the page is not valid UTF-8 ({exclusion.detail}). "
            "Re-save it as UTF-8; Plumber does not convert or rewrite it."
        )


def non_utf8_page_error(path: str | Path, exc: UnicodeDecodeError) -> NonUtf8PageError:
    """Typed refusal built from a strict-decode failure (never carries page bytes)."""
    return NonUtf8PageError(path, decode_exclusion_from_error(str(path), exc))


def non_utf8_refusal_result(rel: str, exc: NonUtf8PageError, *, dry_run: bool) -> dict[str, object]:
    """Clear, content-free MCP result for a mutation refused because a page is not valid UTF-8.

    A late refusal can follow a successful backup or an earlier write to another file.
    """
    return {
        "ok": False,
        "code": "non_utf8_page",
        "hint": (
            f"Page write refused: `{rel}` is not valid UTF-8 ({exc.exclusion.detail}). "
            "Check the page and any existing backup before saving as UTF-8 and retrying."
        ),
        "dry_run": dry_run,
        "relative_path": rel,
    }


def format_partial_coverage_note(exclusions: Iterable[DecodeExclusion], *, subject: str) -> str:
    """One-line, content-free warning that ``subject`` was computed without some pages."""
    paths = sorted(item.path for item in exclusions)
    if not paths:
        return ""
    shown = ", ".join(paths[:5])
    more = f" (+{len(paths) - 5} more)" if len(paths) > 5 else ""
    return (
        f"PARTIAL COVERAGE: {len(paths)} page(s) not valid UTF-8 are excluded from {subject}: "
        f"{shown}{more}. Re-save them as UTF-8 to include them."
    )


__all__ = [
    "DecodeExclusion",
    "NonUtf8PageError",
    "decode_exclusion_from_detail",
    "decode_exclusion_from_error",
    "format_decode_detail",
    "format_partial_coverage_note",
    "non_utf8_page_error",
    "non_utf8_refusal_result",
]
