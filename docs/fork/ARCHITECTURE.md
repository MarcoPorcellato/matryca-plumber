# Fork architecture: unified page and journal access

Base: upstream `main` at `6ed2965` (the 2.1.0 candidate, five commits after
`v2.1.0-rc.1`). Branch: `fork/unified-graph-access`.

## Why the fork exists

Upstream reads and searches `pages/` only. The page resolver
(`src/rag/matryca_hooks.py`), the block readers (`src/graph/path_sandbox.py`)
and the regex and BM25 scans (`src/agent/graph_tool_helpers.py`,
`src/rag/local_query.py`) all bind to that directory. 2.0.1 added
`journal_day`, which returns one day's raw text when the caller already knows
the date. There is no journal enumeration, no search over journals, no
property query and no backlink tool. Upstream's own parser and its write plane
already handle journal files; only the read plane was missing.

## Shape of the change

One new package, one new tool module, and a three-line hook.

```
src/graph/access/          new; no upstream file edited
  textnorm.py   accent- and case-insensitive folding
  layout.py     directories and journal date formats from logseq/config.edn
  model.py      DocumentRecord, BlockRecord, reference extraction
  index.py      discovery, parsing, stat-validated in-process index
  query.py      filter expressions, date semantics
  service.py    read operations returning structured results
  mutations.py  guarded, localized writes with previews
src/agent/mcp_graph_access.py   new; eleven typed MCP tools
src/main.py                     +3 lines: register the new tools
tests/test_hermes_mcp_handshake.py  +4 lines: the pinned tool list grew
```

Pages and journals are the same kind of object (`DocumentRecord` with
`kind`), found by one discovery pass and served by the same operations. There
is no separate journal subsystem.

## Decisions

**Reuse upstream's parser for structure; take text from disk.** Blocks, their
own-line ranges and their properties come from
`parse_page_text_bounded(mode="stack")`, the same bounded, process-isolated
parse upstream uses. The parser normalises property values and rebuilds
content, so anything returned to a caller is sliced from the file's lines by
line number instead. The bytes that were parsed are the bytes that were
hashed, so provenance cannot drift.

**Own index instead of `GraphAstCache`.** Upstream's cache is built once per
process and updated by the daemon's file watcher, which the stdio server does
not run. An index that never refreshes is wrong for a graph that Logseq and a
sync client also edit. `GraphIndex.refresh` re-stats every file on each tool
call and re-parses only those whose size or nanosecond mtime changed. It also
honours `:pages-directory` and `:journals-directory`, which the parser's own
discovery hard-codes.

Measured on a 174-file, 1,538-block graph: first build 4.9 s, later refresh
0.07 s, a property query 0.02 s. The cache is in memory only.

**Identity is explicit.** Parser UUIDs for blocks without `id::` hash the line
number, so they change when lines move. They are not exposed. A block is
addressed by its persisted `id::` or by a `path#Lline` locator that is labelled
synthetic, together with a content hash for staleness checks.

**The unbulleted first block is modelled, not special-cased.** When a file
starts with text and properties but no bullet, Logseq treats those properties
as page properties and cannot nest blocks under that text. The index marks the
block `is_pre_block`, exposes its properties both on the block and as page
properties, and `following_siblings` returns the page's other top-level
blocks. Where one record ends and the next begins is left to the caller.

**New tools beside the old ones.** The original tools take a `target_type` or
`method` plus a free-form string and return formatted Markdown. Adding
structured queries to them would mean JSON inside strings and results inside
prose. The new tools have typed parameters and return objects. The legacy
tools are untouched, and their schemas are asserted unchanged in
`tests/test_graph_access_mcp.py`.

**Mutations splice line segments.** A file is held as its lines with their own
terminators. A change replaces or inserts segments and leaves the rest
byte-identical, so mixed line endings, a BOM and trailing blank lines survive;
nothing is reserialized. The commit reuses upstream's `page_rmw_lock`,
`atomic_write_bytes` (temp file, fsync, rename, mtime baseline) and read-only
policy, and adds four things: a stat-guarded read whose *pre-read* mtime is
the commit baseline, a byte-for-byte recheck under the lock, caller-supplied
revisions, and a re-parse of the proposed result that must show exactly the
requested structure and identities.

**Locators are bound to a document revision.** A `path#Lline` locator has no
version. Any mutation that uses one must pass the document hash from the read
that produced it, so an edit yields `conflict_modified` instead of retargeting
the call. A block's own hash is only an extra check: blocks with identical
text share it, so it cannot tell two template-made blocks apart after a
reorder. Persisted ids need no revision. References are parsed in one place
(`parse_block_ref`), so `((path#L10))` and `path#L10` are held to the same
rule.

**Results are checked against the tree they should have.** Each operation
computes the block tree its change must produce (depth and own lines of every
block, in order) and the proposed bytes are parsed and compared with it before
any write. Depths in document order fix every parent-child link, so this
proves placement and non-interference rather than only counting blocks.

**New ids are serialised across processes.** A commit that introduces ids
takes one graph-wide lock before the per-file lock and rechecks uniqueness
inside it. The per-file lock alone cannot stop two servers adding the same id
to two different files.

**Identity resolution is strict first.** Page names resolve by exact path,
exact title, case-insensitive title, alias, and only then accent-insensitive
match. A tier with several matches is an error, never "first wins". Folding
accents is right for search and wrong for deciding which page is meant:
`Νόμος` and `Νομός` are different words.

**One request at a time per process.** Tool calls run on worker threads
against one shared index. Each holds the index lock for its whole
refresh-and-operate sequence (`GraphIndex.exclusive`). Immutable snapshots
would allow parallel reads; at this graph size the simpler lock was chosen.

**No new dependencies, services or stores.** No embeddings, database, network
call or background process is involved. Shadow DB and the daemon stay
optional and unused by this code.

## Deviations from upstream

| Change | Reason |
|---|---|
| `src/main.py` registers eleven more tools | The fork's purpose |
| `tests/test_hermes_mcp_handshake.py` filters the new names before comparing | That test pins the exact tool list |
| New-file creation uses an exclusive link rather than `os.replace` | `os.replace` would overwrite a file another writer created in between |
| Conflict detection compares bytes and uses a pre-read mtime baseline | Upstream's check is mtime-only, and an mtime taken after the bytes were verified can belong to someone else's save |

The lock file `.<name>.matryca.lock` that `page_rmw_lock` leaves beside a page
is kept, exactly as upstream does. An earlier revision of this fork removed it
after each write; that was wrong, because a process still holding the old
file open and a newcomer creating a fresh one would lock different inodes.

Registration lives in `src/main.py`, not in `register_mcp_tools`, so
upstream's `test_mcp_registers_five_mega_tools` still passes unmodified.

## Security and integrity findings

Verified by tests in this repository:

- Read-only mode rejects every mutation path, new and legacy, and leaves the
  graph byte-identical (`test_scenario_f_*`).
- Starting the server, reading and shutting down change nothing in the graph
  (`test_stdio_server_exposes_both_tool_sets_and_serves_a_query`).
- An external edit is reported as `conflict_modified`, with the external
  content intact, at each point it can land: between read and write, between
  the byte check and the mtime capture, under the lock, and just before the
  rename (`test_scenario_g_*`, `test_external_save_*`,
  `test_edit_racing_the_commit_*`).
- A stale locator cannot retarget a mutation, in plain or `(( ))` form, and a
  matching block hash does not stand in for the document revision
  (`test_stale_locator_*`, `test_wrapped_or_padded_locators_*`,
  `test_identical_blocks_are_not_told_apart_by_block_hash`).
- Duplicate ids are refused within one call, across two writers in sequence,
  and across two processes racing to commit to different files
  (`test_two_processes_cannot_commit_the_same_new_id_to_different_files`).
- Property lines cannot be injected through multi-line text. A result whose
  block tree differs from the requested change is refused: a move that would
  land beside its target, or an append one level too shallow
  (`test_moved_subtree_really_ends_up_under_the_requested_parent`,
  `test_appended_children_join_the_right_parent_and_leave_the_tree_alone`).
- Property edits happen in place; interleaved properties and text keep their
  order (`test_property_edits_happen_in_place_without_regrouping_lines`).
- Three processes appending to one file all succeed and lose nothing
  (`test_three_processes_appending_to_one_file_lose_nothing`).
- Queries stay consistent while files change underneath
  (`test_queries_stay_consistent_while_files_change_underneath`).
- Mixed line endings, trailing blank lines, a BOM and a missing final newline
  are preserved byte for byte.
- Symlinked files are neither indexed nor written; undecodable files are
  reported and never written.
- Writes leave no temp or backup file behind. The upstream lock file remains.

Not closable from this side: a program that ignores the lock can still replace
a file between the final mtime check and the rename.

Observed in upstream and left as is:

- With read-only on, upstream refuses even the dry-run preview of
  `append_journal`, because it takes the page lock first. The new tools
  preview under read-only.
- Without read-only, every writer (upstream's tools and the new ones) leaves
  `.matryca.lock` files in `pages/` and `journals/` until upstream's start-up
  sweep, and the new tools leave `.matryca-graph-ids.lock` at the graph root
  once a write has introduced an id. A sync client will see them; exclude
  `*.matryca.lock` and `.matryca-graph-ids.lock` there.
- The graph-wide id lock coordinates these tools only. Upstream's own write
  tools generate random ids without it, and Logseq writes ids on its own.
- Upstream's conflict detection is mtime-only. The new tools also compare
  bytes.
- The default log path is inside the installed package directory; set
  `MATRYCA_PLUMBER_LOG_PATH` and `MATRYCA_LOGURU_LOG_PATH` if that is
  read-only.

Known platform limit: cross-process locking relies on `fcntl.flock`. On
native Windows Python, or with `MATRYCA_ALLOW_FLOCK_DEGRADATION` on,
upstream's helper coordinates only within one process. The new tools detect
this, report it in `graph_overview`, and refuse writes that would introduce a
block id (`id_lock_unavailable`). A Windows-native lock (for example
`msvcrt.locking`) belongs in upstream's `platform_lock` and is listed as a
candidate below.

Not verified: behaviour on Windows-native Python beyond that check, on
case-insensitive filesystems, and with graphs far larger than a few hundred
files.

## Candidates for upstream

Each is general and independent of this fork's tools.

1. Journal enumeration and date-range listing as `read_graph_data` targets.
2. A `scope` option (`pages`, `journals`, `all`) for `regex` and `bm25`.
3. Journal title mapping from `:journal/page-title-format`, so `[[2026/12/04]]`
   resolves to its journal in backlinks and lints.
4. Stat-based reconciliation for `GraphAstCache` in the stdio server.
5. Keeping lock files outside the graph (for example in the runtime cache),
   so a sync client never sees them.
6. Honouring `:pages-directory` and `:journals-directory`.
7. Allowing dry-run previews under read-only.
8. A real cross-process lock on native Windows in `platform_lock`, instead of
   the silent in-process fallback.
9. Treating `_` and `-` in property names as the same key in the parser, as
   Logseq does.

## Not implemented

- CLI subcommands for the new operations.
- Journal awareness in the legacy `page`, `block_ast`, `subtree`, `regex` and
  `bm25` paths (left pages-only to keep upstream behaviour exact).
- Cross-file block moves.
- Hiding the legacy write tools from the tool list when read-only is on.
