"""Graph configuration discovery: directories, journal date formats and titles.

Everything a caller needs to map between a journal date, its file, and the way
Logseq titles and links it (``[[2026/12/04]]``) lives here, read from
``logseq/config.edn`` rather than assumed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from ..logseq_config import read_logseq_config_map
from ..page_path import filename_to_page_title, page_title_to_filename
from ..path_sandbox import resolved_graph_root

PageKind = Literal["page", "journal"]

DEFAULT_PAGES_DIR = "pages"
DEFAULT_JOURNALS_DIR = "journals"
DEFAULT_JOURNAL_TITLE_FORMAT = "MMM do, yyyy"
DEFAULT_JOURNAL_FILE_FORMAT = "yyyy_MM_dd"

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_SAFE_DIR = re.compile(r"^[^/\\.][^/\\]*$")


def _ordinal(day: int) -> str:
    if 11 <= day % 100 <= 13:
        return f"{day}th"
    return f"{day}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th') }"


def _tokenize(pattern: str) -> list[tuple[str, str]]:
    """Split a Logseq/Joda date pattern into ``(kind, text)`` tokens."""
    tokens: list[tuple[str, str]] = []
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "'":
            end = pattern.find("'", i + 1)
            end = n if end < 0 else end
            tokens.append(("literal", pattern[i + 1 : end]))
            i = end + 1
        elif ch in "yMdE":
            j = i
            while j < n and pattern[j] == ch:
                j += 1
            run = pattern[i:j]
            if ch == "d" and run == "d" and j < n and pattern[j] == "o":
                run, j = "do", j + 1
            tokens.append(("field", run))
            i = j
        else:
            tokens.append(("literal", ch))
            i += 1
    return tokens


@dataclass(frozen=True)
class JournalDateFormat:
    """A compiled Logseq journal date pattern (title or file-name format)."""

    pattern: str
    tokens: tuple[tuple[str, str], ...]
    regex: re.Pattern[str]

    @classmethod
    def compile(cls, pattern: str) -> JournalDateFormat:
        tokens = tuple(_tokenize(pattern))
        parts: list[str] = []
        seen: set[str] = set()
        for kind, text in tokens:
            if kind == "literal":
                parts.append(re.escape(text))
                continue
            group = text[0] if text != "do" else "d"
            name = {"y": "year", "M": "month", "d": "day"}.get(group)
            if text[0] == "E":
                parts.append(r"[^\W\d_]+\.?")
                continue
            if name is None or name in seen:
                raise ValueError(f"unsupported journal date pattern: {pattern!r}")
            seen.add(name)
            if text == "do":
                parts.append(r"(?P<day>\d{1,2})(?:st|nd|rd|th)")
            elif text[0] == "y":
                parts.append(r"(?P<year>\d{2})" if len(text) == 2 else r"(?P<year>\d{4})")
            elif text[0] == "M" and len(text) >= 3:
                parts.append(r"(?P<month>[^\W\d_]+)\.?")
            else:
                exact = r"\d{2}" if len(text) == 2 else r"\d{1,2}"
                parts.append(f"(?P<{name}>{exact})")
        if seen != {"year", "month", "day"}:
            raise ValueError(f"journal date pattern lacks year, month or day: {pattern!r}")
        return cls(pattern=pattern, tokens=tokens, regex=re.compile("".join(parts), re.IGNORECASE))

    def format(self, value: date) -> str:
        out: list[str] = []
        for kind, text in self.tokens:
            if kind == "literal":
                out.append(text)
            elif text == "do":
                out.append(_ordinal(value.day))
            elif text[0] == "y":
                out.append(f"{value.year % 100:02d}" if len(text) == 2 else f"{value.year:04d}")
            elif text[0] == "M":
                if len(text) >= 4:
                    out.append(_MONTHS[value.month - 1])
                elif len(text) == 3:
                    out.append(_MONTHS[value.month - 1][:3])
                else:
                    out.append(f"{value.month:02d}" if len(text) == 2 else str(value.month))
            elif text[0] == "d":
                out.append(f"{value.day:02d}" if len(text) == 2 else str(value.day))
            else:  # weekday
                name = _WEEKDAYS[value.weekday()]
                out.append(name if len(text) >= 4 else name[:3])
        return "".join(out)

    def parse(self, text: str) -> date | None:
        match = self.regex.fullmatch(text.strip())
        if match is None:
            return None
        year = int(match.group("year"))
        if year < 100:
            year += 2000
        raw_month = match.group("month")
        if raw_month.isdigit():
            month = int(raw_month)
        else:
            lowered = raw_month.lower()
            candidates = [i for i, m in enumerate(_MONTHS, 1) if m.lower().startswith(lowered[:3])]
            if len(candidates) != 1:
                return None
            month = candidates[0]
        try:
            return date(year, month, int(match.group("day")))
        except ValueError:
            return None


def _config_text(config: dict[str, Any] | None, key: str) -> str | None:
    if not config:
        return None
    value = config.get(key)
    if value is None:
        return None
    text = str(value).strip().lstrip(":")
    return text or None


@dataclass(frozen=True)
class GraphLayout:
    """Resolved on-disk layout and naming rules of one Markdown graph."""

    root: Path
    pages_dir: str
    journals_dir: str
    journal_title_format: JournalDateFormat
    journal_file_format: JournalDateFormat
    file_name_format: str | None
    config_found: bool
    warnings: tuple[str, ...] = ()

    @classmethod
    def discover(cls, graph_root: str | Path) -> GraphLayout:
        root = resolved_graph_root(graph_root)
        raw = read_logseq_config_map(root)
        config = dict(raw) if raw is not None else None
        warnings: list[str] = []
        if config is None:
            warnings.append("logseq/config.edn missing or unreadable; using Logseq defaults")

        def directory(key: str, default: str) -> str:
            value = _config_text(config, key)
            if value is None:
                return default
            if not _SAFE_DIR.match(value):
                warnings.append(f"ignoring unsafe :{key} {value!r}; using {default!r}")
                return default
            return value

        def date_format(key: str, default: str) -> JournalDateFormat:
            value = _config_text(config, key) or default
            try:
                return JournalDateFormat.compile(value)
            except ValueError:
                warnings.append(f"unsupported :{key} {value!r}; using {default!r}")
                return JournalDateFormat.compile(default)

        return cls(
            root=root,
            pages_dir=directory("pages-directory", DEFAULT_PAGES_DIR),
            journals_dir=directory("journals-directory", DEFAULT_JOURNALS_DIR),
            journal_title_format=date_format(
                "journal/page-title-format", DEFAULT_JOURNAL_TITLE_FORMAT
            ),
            journal_file_format=date_format(
                "journal/file-name-format", DEFAULT_JOURNAL_FILE_FORMAT
            ),
            file_name_format=_config_text(config, "file/name-format"),
            config_found=config is not None,
            warnings=tuple(warnings),
        )

    # -- classification -------------------------------------------------------

    def kind_for_relpath(self, relpath: str) -> PageKind | None:
        parts = PurePosixPath(relpath).parts
        if len(parts) < 2:
            return None
        if parts[0] == self.journals_dir:
            return "journal"
        if parts[0] == self.pages_dir:
            return "page"
        return None

    def source_dirs(self) -> tuple[tuple[PageKind, str], ...]:
        return (("page", self.pages_dir), ("journal", self.journals_dir))

    # -- journals -------------------------------------------------------------

    def journal_date_for_relpath(self, relpath: str) -> date | None:
        """Date encoded in a journal file name, or ``None`` when it is not a date."""
        if self.kind_for_relpath(relpath) != "journal":
            return None
        stem = PurePosixPath(relpath).name.removesuffix(".md")
        return self.journal_file_format.parse(stem) or self.parse_date_reference(stem)

    def journal_relpath(self, value: date) -> str:
        return f"{self.journals_dir}/{self.journal_file_format.format(value)}.md"

    def journal_title(self, value: date) -> str:
        return self.journal_title_format.format(value)

    def parse_date_reference(self, text: str) -> date | None:
        """Parse an ISO date, a journal title, or a journal file stem.

        Accepts the forms a caller or a wikilink may use for one day:
        ``2026-12-04``, the configured title format (``2026/12/04``), and the
        configured file-name format (``2026_12_04``). Surrounding ``[[ ]]`` and
        whitespace are ignored.
        """
        cleaned = text.strip()
        if cleaned.startswith("[[") and cleaned.endswith("]]"):
            cleaned = cleaned[2:-2].strip()
        if not cleaned:
            return None
        iso = _ISO_DATE.match(cleaned)
        if iso:
            try:
                return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            except ValueError:
                return None
        return self.journal_title_format.parse(cleaned) or self.journal_file_format.parse(cleaned)

    # -- pages ----------------------------------------------------------------

    def page_title_for_relpath(self, relpath: str) -> str:
        """Logseq title for a file under the pages (or journals) directory."""
        parts = PurePosixPath(relpath).parts
        inner = parts[1:] if len(parts) > 1 else parts
        decoded = [filename_to_page_title(segment) for segment in inner]
        return "/".join(decoded)

    def page_relpath_for_title(self, title: str) -> str:
        return f"{self.pages_dir}/{page_title_to_filename(title)}"

    def describe(self) -> dict[str, Any]:
        return {
            "pages_directory": self.pages_dir,
            "journals_directory": self.journals_dir,
            "journal_title_format": self.journal_title_format.pattern,
            "journal_file_name_format": self.journal_file_format.pattern,
            "file_name_format": self.file_name_format,
            "config_found": self.config_found,
            "warnings": list(self.warnings),
        }


__all__ = ["GraphLayout", "JournalDateFormat", "PageKind"]
