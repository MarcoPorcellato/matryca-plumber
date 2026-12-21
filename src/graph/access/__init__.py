"""Unified, read-fresh access layer over ordinary pages and journals.

This package treats ``pages/`` and ``journals/`` (or their configured
equivalents) as one graph. It reuses Matryca's bounded parser, path sandbox,
read-only policy and atomic writes, and adds what the page-only read plane
lacks: journal enumeration, structured block queries, cross-graph references
and line-precise mutations.

Layering (each module depends only on the ones above it):

``textnorm``  Unicode folding for accent- and case-insensitive matching.
``layout``    Graph configuration: directories, journal date formats, titles.
``model``     Immutable document and block records with source provenance.
``index``     Discovery, parsing and a stat-validated in-process cache.
``query``     Filter expressions (AND/OR/NOT) and date semantics.
``service``   Read operations returning structured results.
``mutations`` Guarded, localized writes with dry-run previews.

Nothing here knows about any particular graph's conventions.
"""

from __future__ import annotations

CONTRACT_VERSION = "matryca.graph.access/v1"

__all__ = ["CONTRACT_VERSION"]
