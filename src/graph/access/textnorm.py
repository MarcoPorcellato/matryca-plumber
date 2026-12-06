"""Unicode folding for deterministic, language-neutral text matching.

``fold`` removes combining marks (so Greek ``ή`` and ``η`` compare equal),
applies full case folding, and maps the Greek final sigma to the medial form.
It is deliberately not a stemmer: inflected forms stay distinct.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

MatchMode = Literal["normalized", "casefold", "exact", "regex"]
MATCH_MODES: tuple[str, ...] = ("normalized", "casefold", "exact", "regex")

_WHITESPACE = re.compile(r"\s+")
MAX_REGEX_PATTERN_CHARS = 500


def fold(text: str) -> str:
    """Return ``text`` without diacritics, case-folded, with ``ς`` → ``σ``."""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return unicodedata.normalize("NFC", stripped.casefold().replace("ς", "σ"))


def fold_key(text: str) -> str:
    """Fold and collapse whitespace; used for titles, aliases and property values."""
    return _WHITESPACE.sub(" ", fold(text)).strip()


class TextMatcher:
    """Compiled matcher for one needle under one :data:`MatchMode`."""

    def __init__(self, value: str, mode: str = "normalized") -> None:
        if mode not in MATCH_MODES:
            raise ValueError(f"unknown match mode {mode!r}; expected one of {MATCH_MODES}")
        if not value:
            raise ValueError("text value must be a non-empty string")
        self.mode = mode
        self.value = value
        self._regex: re.Pattern[str] | None = None
        if mode == "regex":
            if len(value) > MAX_REGEX_PATTERN_CHARS:
                raise ValueError(f"regex longer than {MAX_REGEX_PATTERN_CHARS} characters")
            try:
                self._regex = re.compile(value, re.IGNORECASE | re.MULTILINE)
            except re.error as exc:
                raise ValueError(f"invalid regex: {exc}") from exc
            self._needle = value
        elif mode == "normalized":
            self._needle = fold(value)
        elif mode == "casefold":
            self._needle = value.casefold()
        else:
            self._needle = value

    def search(self, haystack: str) -> bool:
        """Return whether the needle occurs in ``haystack``."""
        if self._regex is not None:
            return self._regex.search(haystack) is not None
        if self.mode == "normalized":
            return self._needle in fold(haystack)
        if self.mode == "casefold":
            return self._needle in haystack.casefold()
        return self._needle in haystack

    def equals(self, candidate: str) -> bool:
        """Return whether ``candidate`` equals the needle as a whole value."""
        if self._regex is not None:
            return self._regex.fullmatch(candidate.strip()) is not None
        if self.mode == "normalized":
            return fold_key(candidate) == fold_key(self.value)
        if self.mode == "casefold":
            return candidate.strip().casefold() == self.value.strip().casefold()
        return candidate.strip() == self.value.strip()


__all__ = ["MATCH_MODES", "MatchMode", "TextMatcher", "fold", "fold_key"]
