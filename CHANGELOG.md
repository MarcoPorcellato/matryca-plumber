## [Unreleased]

## [2.1.0-rc.3] - 2026-12-21

This third release candidate targets the ordinary Linux x86_64 and macOS
arm64 profiles. It addresses a false stale status after page creation or
deletion. An index that was already out of sync can still require a rebuild.

Windows installation and the experimental OG gateway remain outside this
qualification scope. RC2 results apply only to RC2.

### Fixed

- **Shadow page counts** — [incremental updates](https://github.com/MarcoPorcellato/matryca-plumber/issues/705)
  now reconcile page and quarantine counts in the same transaction. Delayed
  deletions check the resolved path against the scan rules before reading.
  A conflicting live title or an ambiguous link target keeps the previous
  rows intact and routes reads to Markdown.

## [2.1.0-rc.2] - 2026-12-13

Second release candidate for the ordinary Linux x86_64 and macOS arm64
qualification lane. It carries the changes below, recorded against RC1, and
records no publication or stable compatibility claim. RC1 evidence does not
apply to these bytes.

Target scope: ordinary Logseq OG/Markdown CLI, MCP and Shadow operation on
Linux x86_64 and macOS arm64. Windows installed-package qualification and the
experimental OG gateway remain separate. No general Parser-version range or
Trama support is implied.

### Added

- **Canonical journal reads** — use the bounded `journal_day` read target
  with an ISO date to retrieve one canonical Markdown journal and its source
  digest, without querying Shadow or mutating the graph.

### Changed

- **Startup logs** — application and operations logs now default to `~/.matryca/logs/`.
  The activity views no longer show earlier history from the installation directory by
  default. Set `MATRYCA_PLUMBER_LOG_PATH` to the earlier file to keep reading it.
  Startup reports rejected log overrides and keeps logging to stderr when the
  application log file cannot be opened.

### Security

- **Dependency hardening** — carry forward targeted runtime, build and
  frontend dependency fixes from the 2.1.0 prerelease series. The final
  candidate preserves the RC1 dependency selections.

### Fixed

- **Pages that are not valid UTF-8** — a Markdown file saved in another encoding
  (for example UTF-16 or Latin-1) no longer stops the Shadow read cache from being
  built for the whole graph. That page is left out of the cache; the rest of the graph
  is indexed and the cache stays ready. Reading that page fails with an explicit error
  until it is valid UTF-8; it is not served from the cache or from a lossy decode. The
  log names the file and where decoding failed, never its content. Nothing is converted
  or rewritten: re-save the file as UTF-8 to have it indexed.
- **Pages that are not valid UTF-8 in the in-memory graph and the alias index** — one
  such page (invalid bytes, or UTF-16 with a byte-order mark) no longer stops the AST
  cache from being built, so the daemon and the CLI commands that load the graph at
  startup no longer fail with it, and no longer break alias lookup, entity resolution or
  the catalog alias rebuild (#700, #701). The page is left out, and the rest of the graph
  stays available. If a page that was valid becomes invalid, its previous structure and
  aliases are dropped instead of being kept as current; re-saving the page as UTF-8, or
  deleting it, restores or clears it on the next refresh. The log names the file, the
  codec and the byte offset, never its content, once per distinct finding. The dashboard,
  the block-reference lint and entity resolution state when they were computed without
  such pages (a successful match reports it too), and an existing but unreadable page
  title is never reported as free to create nor redirected to another page that holds it
  as an alias. Link routing follows aliases as before, except an alias that names an
  excluded page, so an unrelated unreadable page does not affect it. Nothing is converted or rewritten, and UTF-8 stays strict. Alias scanning now
  also accepts a leading byte-order mark, as the rest of the graph reader does.
- **Pages that are not valid UTF-8 are never rewritten** (#703) — daemon and mutation
  paths read pages with a lossy decode and wrote the result back, so a Latin-1, invalid
  UTF-8 or UTF-16 page was silently saved with U+FFFD in place of its original bytes, and
  the next run overwrote the `.bak` copy with the damaged text. The default daemon (semantic
  index, structural-lint quarantine, bootstrap harvest, link verification, journey log) was
  exposed without any opt-in. Now the atomic page write refuses to replace an existing
  Markdown file whose current bytes are not valid UTF-8, whatever the caller read and even
  when block-reference validation is off; new files, assets and non-Markdown files are not
  affected. Every path that rewrites a page reads it strictly, and every backup of a page
  goes through one step that checks the bytes on disk as valid UTF-8 first and verifies the
  copy before it replaces the `.bak`, so a refused change touches no byte, no backup, no
  linked page and creates no derived page, even if the page changes encoding between the
  read and the backup. If it changes encoding between the backup and the write, the write
  is refused and the page stays intact, and the `.bak` then holds a valid copy of the page
  as it was just before the change. The daemon records such
  pages as skipped, not processed, and picks them up again once they are saved as UTF-8.
  They are not sent to the LLM or written to the catalog, the Master Index or the backlink
  index, and explicit changes (`append_journal`, `edit_property`, `generate_moc`,
  `split_large`, `reparent`, `generate_flashcards`) return a `non_utf8_page` error that
  names the page and the byte offset, never its content. Nothing is converted. On a successful change to a valid page the existing `.bak`
  is still replaced by the previous valid text, as before.

- **Bounded dashboard reads** — on Linux and macOS, enforce a 1,800-second
  execution limit and a five-second cleanup deadline for dashboard work.
  Cancellation does not return partial counts as complete results or imply
  representative performance.
- **Bootstrap and read-only guidance** — report graph-local catalog progress
  separately from external Shadow readiness without changing the Soft Gate,
  write permissions or the legacy status fields.
- **Public RC1 qualification** — retain bounded, sanitized acquisition diagnostics
  in failed S3 receipts so maintainers can identify the failed asset or check.
  Start public artifact acquisition without requiring the test-only pytest dependency.
- **First-stable package qualification** — discard unused dependency export stdout
  and validate the exported file without changing process timeout or cleanup.
  Keep strict shell checks when the optional sdist builder argument is absent
  in wheel jobs.
- **First-stable release gate** — block an ordinary 2.1.0 RC or final release
  unless its signed tag selects the successful 16-row Linux/macOS aggregate
  for the exact commit, tree and package version.
- **Operations journal** — a failing operations journal no longer turns a
  successful LLM operation into an error, loses its result or counts its tokens
  twice, even when stderr is closed or broken. Graph write-policy errors still
  stop the operation, unmasked and without a second model call or token count,
  as do OS errors without an errno raised by the journal.

## [2.1.0-rc.1] - 2026-11-26

Release candidate preparation for the ordinary Linux x86_64 and macOS arm64
qualification lane. Native Windows installed-package qualification and the
experimental gateway remain separate. This section records no publication
or stable compatibility claim.

### Changed

- **First-stable package qualification** — bind four exact CPython archives
  and their reviewed build and notice evidence as inputs to the 16-row
  Linux/macOS wheel and sdist qualification workflow.

### Security

- **Windows package qualification tooling** — require independently authenticated
  installation descriptors and complete launcher-byte proofs, validate qualification
  receipts with strict schema v2, and refuse schema-v1 descriptors before any target
  probe because they do not bind every CPython executable/DLL `._pth` lookup location.
  Native installed-Windows qualification remains pending; no support claim is added.

### Fixed

- **Public qualification shell compatibility** — preserve zero optional arguments
  under nounset and intact recovery paths across legacy and modern Bash, without
  changing published packages, provenance, timeouts or cleanup gates.

## [2.1.0-alpha.4] - 2026-11-14

### Security

- **Frontend lint dependencies** — update `minimatch` to `11.0.1`, its required
  non-recursive `1.1.0` dependency, and `Zod` to `4.6.6` for the merged security
  correction. These security updates leave Vite `8.3.3`, Vitest `5.0.3`,
  Python/runtime dependencies and packaged OG requirements unchanged.

- **Build and test tooling security fixes** — update `setuptools` to `84.1.0`
  and `Vitest` to `5.0.3` for the three scoped alerts; fix rather than dismiss
  them. The Python runtime dependency set, Vite, packaged OG requirements,
  schemas, fixtures and topology golden remain unchanged.

### Fixed

- **Release and agent guidance** — distinguish exact-source pre-tag evidence
  from public-package qualification, document explicit publication inputs and
  route structured CLI examples through the `matryca` console entrypoint.
  Preserve the MCP launcher, historical evidence and separate admission gates.

- **Public-acquisition failure diagnostics** — retain bounded, sanitized error
  categories, status and acquisition identity instead of hiding the failed child
  behind a generic message. Download, provenance, timeout and cleanup gates remain
  unchanged; this does not qualify a failed campaign or add retries.

- **Producer-bound qualification builds** — provision public-artifact sdist build
  environments from the selected producer's locked project, not a separate
  verifier checkout. Preserve exact package checks, original published bytes and
  independent verifier identity; historical builder execution still requires its
  own security decision.

- **Bounded MCP dashboard reads** — run Linux/macOS dashboard and identity work
  in a request-owned process group with a 1800-second execution budget, effective
  cancellation, one five-second cleanup deadline and fail-closed admission after
  uncertain cleanup. Preserve successful counts, Markdown and legacy Windows
  behavior; do not substitute partial statistics or claim deployment performance.

- **Read-only bootstrap guidance** — distinguish graph-local catalog progress from external Shadow readiness in bootstrap status and MCP/CLI agent guidance, without changing catalog truth, write policy or writable-mode behavior.

- **Bootstrap status provenance** — add graph-local scope, checkpoint progress
  source, ordered catalog gate reasons and a policy-only catalog bootstrap action
  to bootstrap status JSON, without changing existing fields, Soft Gate semantics,
  write policy or Shadow status.

### Added

- **Release target binding** — derive hardened publication routing and artifact
  names from validated tags, keep immutable producer identities separate from
  verifier checkouts, and reject incomplete dependency-profile digest chains.
  Preserve original alpha.3 evidence, RC4 defaults and separate publication and
  consumer-admission gates.

- **OG gateway operator reference** — document the exact alpha.3 invocation and
  error/exit mapping with a source drift check, preserving synthetic-only
  consumer admission and separate real-vault, payload and publication gates.

### Fixed

- **Immutable alpha.3 public qualification** — transport the empty metadata digest
  without an empty process argument, and add an explicitly selected recovery route
  that independently authenticates verifier code while preserving the original
  producer, published bytes and attestations. Public-byte qualification and Trama
  admission remain separate gates; no retagging or republication is implied.
  Retain compact signed verifier metadata within the existing capture limit and
  carry canonical Git conversion settings into recovery qualification without
  replacing inherited settings or relaxing tool-byte checks.
  Stage the authenticated checksum manifest separately until the strict
  two-archive inventory check completes, then verify the unchanged three-file
  handoff without weakening either directory boundary.

## [2.1.0-alpha.3] - 2026-10-22

Preparation only: no alpha.3 tag, publication or runtime admission is recorded.
The published alpha.2 tag, assets and failed public-qualification evidence remain
unchanged. Earlier diagnostics do not qualify the new version or its public bytes.

### Changed

- **Exact alpha.3 recovery candidate** — move active publisher, verifier and
  package bindings to `2.1.0a3` / `og-alpha3`, retaining all dependency versions,
  contracts, fixtures, TCK cases and RC4 defaults. Require fresh source and
  actual-public-byte qualification before an independent Trama evaluation.

### Fixed

- **macOS process cleanup** — retain group-signal permission observations without
  treating them as successful cleanup. Require a reaped child, an absent process
  group within the existing deadline, and verified readers and streams; preserve
  unresolved observations and all other failures. Add bounded native overflow
  stress and passive failure diagnostics without admitting consumer compatibility.

## [2.1.0-alpha.2] - 2026-10-19

Preparation only: no alpha.2 tag, publication or runtime admission is recorded.
The unpublished capabilities listed in the unchanged alpha.1 section below are
carried forward by reference, not treated as qualified artifacts. The signed
alpha.1 tag and failed publisher remain immutable history.

### Changed

- **Operational failure diagnostics** — retain fixed, sanitized signal-error
  categories and the original child failure reason in failed installed checks.
  Preserve fail-closed cleanup and successful report shape; this does not establish
  a cleanup repair, runtime qualification or consumer compatibility.

- **Exact alpha.2 recovery candidate** — migrate only active release bindings to
  `2.1.0a2` / `og-alpha2`, preserve the semantic profile and dependencies except
  for the dated HTTP and frontend security corrections,
  and require fresh source qualification followed by separate publication,
  public-byte verification and independent Trama admission.

### Fixed

- **Qualification-tool acquisition** — authenticate fresh pinned archives without
  overriding reserved runner variables, preserve Python/PATH selection, add a
  non-publishing native bootstrap lane with bounded identity diagnostics and truthful
  failure reports, and record the exact naming exception, alpha.1 failure and separate
  fresh-alpha recovery gates without retagging or publishing.

### Security

- **HTTP dependency profile** — update `aiohttp` to `3.14.4` and its required
  `yarl` floor to `1.25.1`, preserving unrelated Python dependency selections. Require
  fresh source qualification and actual-public-byte verification before
  independent consumer admission.

- **Frontend build profile** — pin Vite to `8.3.3`, with its required Rolldown
  `1.2.11` and types/native-binding closure, while preserving unrelated lock
  records. Require fresh source and actual-public-byte qualification; no runtime
  or consumer compatibility is established by the security update.

- **Certificate trust profile** — update the experimental runtime lock and OG
  dependency profile to `certifi 2026.10.19` for
  [GHSA-6q48-6c7w-9gw2](https://github.com/advisories/GHSA-6q48-6c7w-9gw2).
  Refresh the authenticated resource hashes and require fresh source and public-byte
  qualification; unrelated dependencies and producer behavior remain unchanged.

## [2.1.0-alpha.1] - 2026-10-16

This is preparation for an experimental prerelease, not a publication record.
Operational resources and the additive hosted qualification workflow are included
below. Final candidate selection, its separately authorized qualification run and
verification of the exact extracted notes are still required before tag handoff.
It carries forward the unpublished RC4 foundation recorded below. Runtime
qualification, exact public-artifact verification and Trama admission remain
separate gates; stable v2.0.0 remains the default.

### Added

- **Exact-alpha public artifact bridge** — preserve six attested publisher
  assets with independently locked build provenance, stage only the original
  pair for PyPI, and add bounded public-byte admission and eight-row
  verification with distinct publication/qualification run identities,
  pre-admission build validation, exact source-bound workflow selectors and
  checksum-bound tool provisioning. Final source qualification, publication
  and Trama admission remain separate gates.

- **Experimental OG installed qualification** — add eight Linux x64/macOS arm64
  runtime/distribution rows, independent locked CPython 3.12 builds, complete
  installed and operational checks, version-preserving build-tool metadata
  parsing, exact run/artifact bindings and fail-closed aggregation. Preserve RC4
  policy defaults and keep Windows refusal, publication and Trama admission
  separate; no installed or public-artifact result is claimed.

- **OG operational test kit** — package a hash-bound resource/dependency profile,
  synthetic privacy canaries and process-owning TCK controls for identity and
  complete content-free topology. Descriptor and planned runtime rows remain
  unqualified; no installed result, public artifact or Trama admission is claimed.
  Bind the exact alpha dependency closure and reject uninstalled TCK origins
  before environment fingerprinting or process controls; physical namespace-file
  qualification remains deferred.

- **Experimental OG process gateway** — add a content-free, single-capture
  identity/topology boundary with bounded output, strict package ownership and
  tested audit-event rejection. Operational resources and installed runtime
  qualification remain pending; no Trama compatibility or stable support is
  claimed.

- **Bounded Windows x64 launcher qualification lane** — add a separate,
  non-required hosted workflow that verifies an exact pinned template as
  read-only input and executes only the generated candidate; existing required
  gates and platform-support claims remain unchanged.

### Changed

- **Experimental OG release track** — prioritize an offline, content-free OG
  identity/topology producer for Linux x86_64 and macOS arm64 on CPython
  3.12/3.13; preserve the unfinished RC4 Windows, full Stage A and dual-profile
  Gate B obligations on the later full qualification track. No candidate,
  installed runtime or Trama compatibility is qualified by this policy change.

- **RC4 locked-build operator contract** — document a separately locked,
  caller-provisioned CPython 3.12 environment, independent descriptor and
  evidence expectations, matching package manifests, and original-sdist versus
  temporary-wheel boundaries; no qualification or release authority is granted,
  and Windows remains NO-GO.

### Fixed

- **OG qualification portability** — suppress build-output sidecars without
  relaxing wheel validation, resolve only TCK-owned temporary roots, and retain
  bounded sanitized child failures, completed checks and cleanup disposition.
  Producer root rejection and dependency profiles remain unchanged.

- **Internal OG topology capture** — bound discovery and iterative projection,
  use portable logical page identities, require complete captured-page coverage,
  and reject observed source changes; no operational endpoint or Trama
  compatibility claim is added.

- **Release qualification subprocess cleanup** — share owned process-tree and
  reader cleanup across installed-package and source-build checks, preserve
  primary errors alongside cleanup failures, and retain bounded cleanup budgets
  with platform-specific regression controls; Windows installed-package
  qualification remains NO-GO.

### Security

- **Frontend source-map security** — update the transitive development dependency
  to `source-map-js` 1.2.2 for
  [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q),
  preserving every unrelated package record. Installed artifact qualification
  remains separate.

- **MCP dependency security** — require the upstream-declared patched 1.x floor
  of 1.30.0 for [GHSA-84m7-p3x7-pcfv](https://github.com/advisories/GHSA-84m7-p3x7-pcfv)
  and rebind the OG dependency profile; unrelated lock records remain unchanged.
  Installed-runtime qualification remains separate.

- **Runtime dependency security** — remove the vulnerable cache dependency and
  obsolete tooling closure by updating the structured-output and API SDK
  requirements; add synthetic-transport regression coverage for structured
  responses and embeddings. Model behavior and installed release artifacts
  remain separately qualified.

- **Frontend development dependency security** — update the lockfile to a
  compatible patched release.

- **Python dependency advisory remediation** — require upstream-declared patched
  floors for AnyIO 4.14.2, PyJWT 2.15.0, GitPython 3.2.1, urllib3 2.8.0, and development
  httpx2 2.12.0; include its Emscripten-only `httpx2-jsfetch` lock closure.
  Lock transitive multidict to 6.9.1.

## [2.0.1-rc.4] - 2026-09-27

### Added

- **Exact Logseq DB host artifact evidence** — preserve the first bundled-CLI
  qualification attempt as `upstream_blocked`: the official macOS arm64 ZIP
  matched both GitHub and checksum-list SHA-256 evidence, but Apple rejected
  the signed application before execution. No graph or fixture was touched and
  no DB support, fallback transport, runtime adapter, or product change is
  claimed. Refs #491.

- **Bounded internal OG topology slice** — require `logseq-matryca-parser`
  1.9.0 and build one complete, content-free `plumber.graph.topology/v1`
  projection from Plumber-captured Markdown through Parser's public
  `LogseqGraph.from_snapshot_pages()` factory. The slice is session-bound and
  rejects unresolved block references, title collisions, and source, node, or
  edge limit failures; it adds no endpoint, CLI/MCP surface, consumer wiring,
  Logseq DB path, or qualification claim. Refs #490.

### Changed

- **RC4 Stage A operator guidance** — document the conditional exact-commit,
  three-platform package-evidence procedure while the dispatchable workflow is
  withheld pending Windows admission; keep human GO, signed-tag / publication
  authority, and post-publication Gate B distinct.
- **Public tooling-evaluation naming policy** — permit narrowly scoped factual
  references to exact projects only when their version-bound upstream license
  evidence satisfies an explicit non-reciprocal allowlist; authorship,
  endorsement, adoption, and support boundaries remain unchanged.
- **Logseq DB native MCP stdio qualification boundary** — record the native
  stdio transport as `upstream_blocked` before DB-0 admission: public evidence
  does not bind an exact stdio artifact to implementing source and an observer
  read contract. All currently permitted DB-0 transport lanes are terminal;
  reopening requires new upstream evidence. Refs #491.
- **Logseq DB Plugin SDK qualification boundary** — record the reviewed SDK
  transport as `capability_no_go` before DB-0 admission: available read APIs do
  not establish immutable source binding, coherent complete ordered subtrees, or
  an SDK-enforced observer-only boundary. The MCP stdio lane remains separately
  gated. Refs #491.
- **Logseq DB CLI qualification boundary** — record the bundled CLI transport
  as `upstream_blocked` before DB-0 admission: documented worker and lock
  lifecycle behavior cannot satisfy the zero-state-change profile, and no
  upstream immutable signed read-observer/provenance contract is available.
  The next transport remains separately gated. Refs #491.
- **DB observer structural boundary** — add an internal, deterministic parser
  for digest-bound synthetic fixture and observer-envelope structure. It uses
  in-memory bytes only and explicitly grants no authentication, filesystem,
  process, fixture-readiness, or Logseq DB support. Refs #491.
- **Bounded future graph payload contract** — define the additive
  `plumber.graph.payload.read/v1` semantics for exact page titles, complete
  ordered block subtrees, typed public properties, fixed safety limits, and
  profile-bound provenance without changing runtime behavior or claiming
  Logseq DB support. Refs #491.
- **Immutable static consumer packages** — add content-free
  `plumber.consumer.package/v1` profiles for Matryca Trama and Brain. They pin
  static graph-read/topology contract and canonical consumer-profile bytes but
  remain unqualified: no runtime topology, consumer wiring, Parser/DB/Shadow,
  transport, mutation, event, or release capability is introduced. Closes #573.
- **Canonical graph-topology contract artifact** — add the static,
  content-free, complete-only `plumber.graph.topology/v1` schema,
  producer/consumer fixtures, and deterministic fixture-attestation TCK. It is
  bound to `plumber.graph.read/v1` session, graph, and source-revision
  vocabulary; it enables no runtime scan, Parser/DB/Shadow adapter, UI,
  endpoint, CLI/MCP surface, consumer wiring, mutation, or event delivery.
  Closes #571.
- **Internal OG graph identity slice** — add a Plumber-owned, in-process
  identity-only session port and service, composed through one internal
  `logseq-matryca-parser` 1.7.1 adapter. It hashes and parses one identical,
  UTF-8, 1 MiB-bounded descriptor-bound regular-file snapshot; symlink and
  replacement races, session close, and monotonic expiry fail closed. It returns
  opaque graph and source bindings only; it adds no content payload, UI,
  endpoint, CLI/MCP surface, Shadow/DB routing, fallback, mutation, event, or
  consumer-compatibility claim. Closes #566, #568.
- **Canonical graph-read contract artifact** — add the static, content-free
  `plumber.graph.read/v1` schema, producer/consumer fixtures, and deterministic
  fixture-attestation TCK. It enables no runtime adapter, Logseq DB capability,
  MCP/CLI surface, Parser public DTO, or graph mutation. Closes #564.
- **Logseq gateway authority** — establish Plumber as the sole future Logseq
  gateway and public `plumber.*` contract owner; Parser remains OG-internal,
  while Trama and Brain remain contract consumers. This documentation change
  enables no Logseq DB runtime capability. Refs #562.
- **Installed static public contracts** — package the canonical, content-free
  `plumber.consumer.package/v1`, `plumber.graph.read/v1`, and
  `plumber.graph.topology/v1` resources with their deterministic TCK scripts.
  This is artifact availability only: it adds no public Python adapter, transport,
  CLI/MCP endpoint, Logseq DB capability, Trama/Brain import, UI, or LENS surface.
  Refs #579.
- **Frontend dependency group refresh** — update 13 direct frontend dependency
  and development-tool ranges with the matching lockfile, including React
  `^19.3.0`, Vite `^8.3.0`, and Vitest `^5.0.1`. This changes the frontend
  build and test dependency set without adding application code or Logseq DB
  support. Refs #591.

### Fixed

- **Version-bound Gate B qualification** — require each durable soak campaign to
  declare and verify its exact installed candidate version instead of retaining a
  runner-local version from an earlier release candidate.

### Security

- **Frontend dependency audit remediation** — pin transitive `browserslist`
  `4.28.7` and `nanoid` `3.3.18`, their first fixed advisory versions, through
  manifest overrides and the lockfile. That earlier remediation did not change
  direct dependency ranges, application source, or feature behavior. Refs #584.

## [2.0.1-rc.3] - 2026-08-31

`v2.0.1-rc.3` was published as a prerelease after the signed `v2.0.1-rc.2` tag
reached a terminal failed workflow before either GitHub Releases or PyPI was written.
RC3 includes the complete RC2 change set below plus the release-repository-binding
correction. Its publication does not transfer qualification to RC4 or stable `v2.0.1`.
RC2 remains an immutable failed-publication record, not a published package or
transferable qualification result.

### Fixed

- **Release repository binding** — bind GitHub Release creation explicitly to the
  repository so the checkout-free exact-artifact promotion job cannot fail during
  repository discovery after its wheel and sdist have already been verified.

## [2.0.1-rc.2] - 2026-08-31

### Added

- **Deterministic graph-outcome evaluation projection** — add a maintainer-only,
  source-bound, privacy-checked JSON projection of the four synthetic outcome
  scenarios with canonical identities and atomic explicit output; it adds no
  tracking dependency, network activity, real-vault execution, or product path.

### Changed

- **Exact-artifact release promotion** — build each wheel and sdist once, verify and attest their SHA-256-bound bytes, and publish the same downloaded distributions to GitHub Releases and PyPI under fail-closed tag, destination, and retry controls.
- **Hosted qualification authority** — consolidate public pull-request checks on parallel GitHub-hosted Python 3.12, Python 3.13, frontend, dependency-review, and macOS/Windows Shadow lanes behind the stable `Ironclad Gatekeeper` context; retire the redundant local receipt path and pin every active Action dependency to reviewed immutable commits.

- **Risk-based release qualification** — select exact-artifact operational gates from
  the documented change-risk tier instead of requiring a 72-hour soak for every
  release; durable-state, concurrency, recovery, parser/I/O, lifecycle, migration,
  default, and equivalent high-risk changes still require fresh full Gate B evidence.
- **Journal-day documentation boundary** — clarify that the handler reports a source
  digest for stateless pagination and does not call Shadow, while ordinary CLI/MCP
  profile startup may prepare Shadow before dispatch.
- **Parser qualification boundary** — distinguish the v2.0.0 qualification baseline
  (`logseq-matryca-parser` 1.7.1) from the published compatible range
  (`>=1.7.1,<2.0.0`); the historical v2.0.1-rc.1 artifact records parser 1.8.0 from a
  fresh public-wheel installation, while any later source or artifact requires its own
  dependency matrix, risk classification, and stable-release decision.

### Fixed

- **Operator configuration durability** — fsync the parent directory after
  atomically replacing `.env`, preserving existing optimistic-concurrency and
  cleanup behavior.
- **Surgical robot commits** — commit only the requested Markdown paths while
  preserving unrelated user-staged Git changes exactly.

### Security

- **Source security analysis** — add a fast production-source security gate to
  the existing local and hosted aggregate checks, with narrow reviewed
  suppressions and no additional hosted workflow job.

## [2.0.1-rc.1] - 2026-08-23

### Added

- **Exact read-only journal-day MCP/CLI target** — add `read_graph_data(target_type="journal_day")` for one ISO-dated canonical journal with a bounded provenance/trust envelope, strict sandbox and regular-file checks, stateless digest-bound pagination, and no Shadow dependency or graph mutation.

- **Graph-outcome evidence** — Added a provider-free corrupt-derived-state
  no-serve scenario with reset-isolation proof to the synthetic outcome harness.

- **Synthetic graph-outcome harness** — add a provider-free, temporary-root
  evaluation seam that produces closed, content-free episode receipts for
  strict-read-only success, unauthorized-tool refusal, stale-write veto, and
  reset isolation, including a veto-to-Strict-Read-Only transition. It does not execute a real agent, vault, Shadow database,
  benchmark, or concurrent-writer workflow.
- **Synthetic graph-outcome report runner** — emit a deterministic,
  source-revision-bound, content-free self-check for the provider-free episode
  suite and reset-isolation proofs. It refuses output overwrites and does not
  qualify an agent, real vault, Shadow database, provider, external system, or
  release.
- **Interoperability TCK admission runner** — validate the closed, content-free
  fixture catalogue, reject duplicate entry identifiers, and emit bounded
  deterministic fixture attestations. The v2 manifest independently checks declared
  Shadow-profile schema, symbolic graph binding, readiness, compatibility, and state
  capability outcomes without opening a graph or cache; it makes no external-provider
  or concurrent-writer qualification claim.

### Changed

- **Human-governed adaptive retrieval programme** — replace the historical global
  node-weight/RLHF proposal with a cross-repository, evidence-gated plan and separate
  execution ledger for direct-human revision-bound declarations, durable segmented
  interaction storage, logical Shadow replay, acquisition/holdout-separated bounded
  reranking, conditional stop outcomes, a default-off experimental preview gate,
  parallel Matryca Knowledge federation, and staged correction of the public Gist; no
  adaptive runtime behavior is enabled by this documentation change.

## [2.0.0] - 2026-08-18

**v2.0.0** — stable Shadow read path with a default-on external derived cache,
Strict Read Only graph protection, Markdown authority, and fail-closed
Markdown/BM25 fallback. Biological memory, Logseq DB Safe-Sync writes, and
proactive adaptive runtime remain outside this release's enabled behavior.

### Added

- **Resource-safe semantic code intelligence guide** — document admission gating,
  single-language workspace selection, cache quarantine, bounded query discipline,
  process cleanup, and evidence-calibrated memory measurement for maintainer tooling.

- **Frozen Shadow read-profile fixtures** — publish a content-free v1 admission
  corpus with healthy, malformed, future-version, unhealthy, and foreign-binding
  packets for deterministic compatibility checks; no cache operation or new read
  capability is introduced.

- **Content-free Shadow status read target** — add `read_graph_data(target_type="shadow_status")` as a versioned, query-only status surface with no cache initialization, schema migration, mutation, or content read.

- **Versioned Shadow read profile** — expose an additive, content-free `shadow_db.read_profile` with a closed profile version, installed producer version, hashed graph binding, committed generation, readiness, schema compatibility, and bounded capabilities so external read-side consumers can fail closed without filesystem or metadata-table access.

- **Provider-free graph-outcome contracts (#483)** — add frozen, closed, byte-stable task, environment, episode, event, rubric, veto, report, and content-free receipt schemas for resettable Logseq outcome evaluation; malformed provenance, duplicate identifiers, impossible event chains, unbounded budgets, incompatible write policies, and incomplete evidence fail closed without filesystem, vault, Shadow, model, provider, or network side effects.
- **Local BEAM input provenance adapter (#448)** — normalize caller-supplied BEAM chat and probing-question JSON into immutable, digest-bound input evidence with an exact public dataset pin; no downloads, inference, vault access, scoring, or result writes.
- **Public-suite local-input provenance (#448)** — require LoCoMo and LongMemEval callers to bind exact repository/revision/license metadata and a raw-input SHA-256 before parsing; persist that digest in immutable datasets and comparative manifests so mismatched public inputs fail closed without downloading data or executing systems.
- **Retained synthetic retrieval scorecard evidence (#448)** — commit the first manifest-bound, retrieval-only Italian hard-negative result with its deterministic fingerprint, bootstrap intervals, signal ablation, source revision, and a regression check that separates reproducible retrieval evidence from host-dependent latency and RSS diagnostics.
- **Governed comparative cohort receipts (#448)** — assemble deterministic, privacy-safe evidence receipts only when an exact public corpus and every required opaque result artifact have matching retained attestations across the required Matryca and open-system controls; no benchmark execution, provider call, vault access, raw-content retention, or result write.
- **Local LongMemEval-V2 input provenance adapter (#448)** — validate caller-supplied question, trajectory, and mapping JSONL with explicit license/revision provenance and immutable input-only digests; no downloads, inference, vault access, scoring, or result writes.

- **Local LoCoMo retrieval adapter (#448)** — normalize an already acquired public LoCoMo dataset into deterministic session-turn and QA-evidence cases without downloads, image fetching, model calls, vault access, or result persistence.
- **Local LongMemEval retrieval adapter (#448)** — normalize acquired cleaned/oracle JSON into digest-pinned, order-preserving in-memory cases with separate session and answer-marked-turn evidence, without downloads, model calls, vault access, or result persistence.
- **Cross-system benchmark contracts (#448)** — add closed, content-free manifests and retained-artifact reports that pin public-suite revisions, models, budgets, runtime context, and comparable Matryca/external controls without collecting prompts, answers, vault content, or running remote services.
- **Semantic clustering scorecard completeness (#448)** — extend the deterministic five-seed benchmark with mathematically correct ARI, predicted/expected cluster counts, explicit collapse detection and largest-cluster fraction, plus reproducible bootstrap intervals for aggregate metrics.
- **Versioned clustering scorecard artifacts (#448)** — add deterministic collapse-rate diagnostics and source-commit/fixture metadata to retained `--output` artifacts while preserving compact historical stdout and refusing overwrite or dirty-tree artifacts.
- **Local retrieval execution bridge (#448)** — replay caller-supplied or synthetic input evidence through an explicitly configured provider-neutral seam, rejecting malformed result sequences before artifact creation and retaining deterministic item, exclusion, failure, and digest-bound artifacts without downloads, inference, vault access, or network calls.
- **Evidence archive foundation** — add an immutable, privacy-safe, externally stored and idempotent P0 evidence-event archive for future governed memory candidates.
- **Governed P0 evidence packet (#447)** — add a byte-stable, retrieval-only coordination contract that binds exact source revision, canonical recall, benchmark scorecard, and append-only archive references without storage, model, remote, or canonical-write side effects.

### Changed

- **Evidence-first agentic-memory programme** — sequence v2.1+ delivery through governed evidence, deterministic canonical recall, reproducible benchmarks, human-governed curation, and derived-only Shadow state before typed decay, procedural memory, or opt-in proactivity.
- **BM25 scorecard benchmark schema** — evolve the manifest-driven synthetic Italian hard-negative scorecard mode (`--manifest-path`) to schema v3 with explicit update/superseded labels, update-only accuracy, abstention precision/recall/confusion, deterministic ordered evidence fingerprints, and manifest digest/environment signatures; no runtime behavior changes.

### Added

- **Gated canonical recall (#186)** — add the provider-free, graph-immutable `search_graph(method="recall")` P0 envelope with generation-bound UUID/hash references, deterministic reusable fingerprints, bounded per-turn retrieval, and explicit disabled/unavailable states; it uses only a fresh query-only Shadow FTS cache and never falls back, rebuilds, writes, or calls a model.

### Fixed

- **Read-only alias concurrency** — serialize concurrent external X-Ray alias-state writes until the in-process lock is available, preserving bounded lock failure for all other page writes.
- **Gate B RC2 artifact binding** — bind fresh dual-profile qualification to the exact installed `2.0.0rc2` public wheel instead of rejecting it through the historical RC1 package identity.

## [2.0.0-rc.2] - 2026-08-09

### Added

- **Deterministic documentation validation (#402)** — report OKF v0.2 format compatibility separately from the stricter Matryca quality profile, preserve unknown concept types and extension fields, keep both layers under one blocking gate, and expose schema-versioned JSON findings with policy-bound fingerprints, bounded messages, and normalized Git provenance.
- **Typed Shadow operational snapshot (#391)** — expose content-free generation, validated last-incremental-sync time, quarantine retry/reason pressure, maximum attempts, and oldest age from an existing SQLite connection without changing schema, synchronization, locks, routing, or fallback.
- **Typed watcher operational snapshot (#391)** — expose path-free pending depth, coalescing, dispatch/failure counters, oldest-event age, and last/maximum convergence latency under the existing debounce lock without changing scheduling, callback routing, or backlog policy.
- **Checkpoint recovery diagnostics (#391)** — expose a bounded recovery-source vocabulary and explicit reset event in the bootstrap status projection, distinguishing missing, primary, backup, and unreadable checkpoint states without changing recovery, Soft Gate, or read-only behavior.
- **Typed BM25 operational snapshot (#391)** — expose a versioned, content-free per-corpus snapshot of document/token cardinality, query-cache capacity and row pressure, hit/miss/invalidation/eviction counters, aggregate uncached-scoring timing, and a deterministic retained-payload estimate for machine-readable diagnostics without changing scoring or cache behavior.
- **Reproducible BM25 capacity evidence** — add deterministic capacity, distribution, tail-latency, RSS, row-pressure, invalidation, rebuild, concurrent-corpus, and correctness-parity benchmarks; retain the 8,192-entry and 65,536-row production defaults under an explicit synthetic-evidence boundary.
- **OKF v0.2 documentation governance** — align the maintained knowledge bundle with the pinned portable format, separate Matryca classification from official lifecycle status, add provenance, freshness, canonical-role, link, anchor, and chronology gates, migrate the full documentation inventory to schema v2, make documentation integrity mandatory in `make check` and `make ci`, and document the repository-to-projection operating model.
- **Gate B public-RC soak qualification** — add separate resumable `default-on` and `read-only-external` profiles bound to the installed `2.0.0rc1` wheel, explicit opt-out controls, full graph-manifest integrity, external-cache isolation, and a terminal-aware supervisor for restart-safe multi-day evidence collection.

### Changed

- **Parser runtime 1.7.1** — require `logseq-matryca-parser>=1.7.1,<2.0.0` to adopt arbitrary-depth immutable refresh fixes, deterministic title-collision diagnostics, typed public APIs, and vault-bound writer safeguards.

### Fixed

- **Gate B fixture cleanup after bounded parse failures** — delete both the original and renamed synthetic default-on fixture paths after every probe attempt, clearing any pre-rename quarantine row so a single bounded parser timeout cannot poison resumable qualification with an endless `probe_flag_on_failed` loop.
- **Query-only Shadow read connections (#413)** — separate health, state, FTS, and subtree queries from the schema-capable writer opener by requiring an existing SQLite database in `mode=ro` with `PRAGMA query_only=ON`; missing or unreadable caches continue through established stale/error and Markdown/BM25 fallback paths without creating cache directories, databases, or schema.
- **Serialized dotenv updates with OCC (#387)** — serialize cooperating UI configuration writers across the complete read/merge/atomic-replace transaction; bind each source snapshot to device, inode, nanosecond mtime, size, and SHA-256; and return the typed `dotenv_conflict` HTTP 409 response when an external edit intervenes, while preserving comments, unknown keys, ordering, and failed-replace cleanup.
- **Fail-closed Shadow sync failures (#386)** — invalidate cached reads after every generic incremental, delete, callback, or watchdog failure; persist the content-free `incremental_sync_failed` reason in both Shadow metadata and a private external-cache marker when available, retain an in-process latch when storage is unavailable, and clear all invalidation only after a successful full reconciliation.
- **Explicit Shadow read freshness (#389)** — validate requested subtree pages and every returned FTS page against the authoritative Markdown path, nanosecond mtime, and size before serving cached rows; route changed, missing, untracked, and unproven-empty reads to Markdown/generational BM25 with a bounded content-free reason, without a per-read graph scan.
- **Read-only X-Ray aliases (#393)** — keep `xray_page` a graph-immutable read by routing its atomically replaced, process-locked alias map to the private per-graph external runtime cache under Strict Read Only while preserving graph-root state and UUID semantics in normal mode.
- **Read-only startup log isolation (#388)** — redirect graph-local ops and Loguru paths to the validated external per-graph runtime cache before directory creation, preserve explicitly external paths, and bind Loguru to its configured sink rather than the ops JSONL path.
- **Gate B RC artifact and timing binding** — verify the public wheel SHA-256 and installed RECORD against `2.0.0rc1`, and include measured probe time so valid profile probes advance the resumable soak instead of retrying as `probe_invalid`, while preserving the historical beta collector's default contract.

### Security

- **Cross-version cache-path loop rejection** — detect `ELOOP` before permissive canonicalization so self-referential cache symlinks fail closed consistently on supported Python runtimes instead of bypassing `cache_path_unresolvable` validation.
- **Frontend build dependency advisory remediation** — lock transitive PostCSS `8.5.23`, Nano ID `3.3.17`, and brace-expansion `5.0.9` at their first fixed releases without changing frontend manifest ranges or application source.
- **Runtime dependency advisory remediation** — require `GitPython>=3.1.57` and lock GitPython `3.1.58`, aiohttp `3.14.3`, and cryptography `50.0.0` to incorporate current upstream security fixes without changing application source or transport policy.
- **Write-only UI API keys (#390)** — stop returning configured LLM credentials from `/api/config` or retaining legacy readback in React state; expose only configured status while preserving omitted keys and supporting write-only replacement or explicit clearing.
- **First-run UI token policy (#395)** — materialize and reload the safe `.env.example` defaults before evaluating UI host and explicit-token policy, so a clean installation refuses insecure startup before browser scheduling or Uvicorn bind just like an existing `.env` installation.

## [2.0.0-rc.1] - 2026-08-03

### Fixed

- **RC qualification timeout and provenance** — give the multi-rebuild candidate probe an independent bounded deadline while keeping install commands at 600 seconds, and run installed-package probes from the virtual environment so checkout-local `src` cannot satisfy wheel provenance.
- **Prerelease publication metadata** — release tags containing a SemVer prerelease suffix now create GitHub prereleases instead of stable releases while preserving the curated changelog notes and PyPI trusted-publishing flow.
- **Read-only graph persistence safety** — `MATRYCA_READ_ONLY=true` now prevents graph-local cache, index, registry, clustering, daemon recovery/PID/lock, catalog backup/quarantine, vector sidecar, and Shadow DB mutations, while read paths avoid creating `.flock` files and fall back to Markdown when Shadow cannot be opened without writes.

### Changed

- **LLM-free cluster-recognition baseline** — document how deterministic BM25, Logseq tags/properties, wikilinks, graph generations, and content-free fingerprints can extend current TF-IDF/Louvain neighborhoods without making model inference a prerequisite; add a five-seed synthetic quality benchmark covering combined, summary-only, tag-only, and no-feature regimes.
- **LLM-free BM25 query-result cache** — resident in-process BM25 now keeps up to 8,192 immutable query results keyed by tokenized request, limit, and scoring parameters, with a second 65,536-result-row LRU budget for broad requests; per-corpus synchronization serializes scoring with batch graph changes before invalidation, and content-free capacity/hit/miss/invalidation counters support synthetic cold/warm measurement without adding a service or inference dependency.
- **v2.0 release scope and promotion gates** — define fail-closed `v2.0.0-rc.1` and stable readiness matrices for the Shadow read path, require an external Shadow cache compatible with graph Read Only plus exact public-beta re-qualification before default-on, and defer biological memory, Logseq DB Safe-Sync writes, Tana merge, and independent DX work to `v2.1.0` or later.
- **External Shadow cache under Read Only (`Slices 2–4`)** — route `shadow.sqlite`, WAL/SHM sidecars, and `shadow.writer.flock` through `resolve_shadow_cache_location` for per-graph external caches; permit startup bootstrap and watcher reconciliation to update only that external cache under `MATRYCA_READ_ONLY=true`; make unset `MATRYCA_SHADOW_DB_ENABLED` default-on while preserving explicit false as a zero-Shadow Markdown/BM25 opt-out; expose independent Strict Read Only and Shadow controls, graph-mutation lockout, persistent protection status, and bounded `cache_unavailable` fallback in the Sovereign UI; and isolate wheel/soak subprocesses on a disposable external cache root for default-on qualification.
- **Side-effect-free Read Only daemon profile** — `MATRYCA_READ_ONLY=true` can run a foreground Shadow observer that performs only external-cache bootstrap and watcher reconciliation; LLM bootstrap, semantic/journey/hygiene/generated writes, hooks, Git, graph-local state, PID, and locks stay disabled, while detached startup fails closed with an explicit status.

## [2.0.0-beta.1] - 2026-07-30

**v2.0.0-beta.1** — first public beta of the opt-in Shadow DB read path. `MATRYCA_SHADOW_DB_ENABLED` remains default-off, Logseq Markdown remains the system of record, and Markdown/BM25 fallback remains mandatory. Operators who do not set the flag get exactly the established behaviour.

**Evidence boundary — read this before relying on the beta.** The installed-wheel recovery gate and the 24-hour sanitized real-vault soak both recorded `PASS`, but they exercised a wheel built from an *earlier* state of this branch. The source released here additionally carries per-page quarantine, the orphaned-parse-worker fix, and the config-page permission fix. Those gates therefore evidence the design and the read path, **not** the exact bytes of the published artifact. This deviation was accepted deliberately rather than left implicit: the feature is opt-in and default-off, its failure mode is safe (Markdown stays authoritative, the daemon still starts, nothing is corrupted), and re-running the full soak would have delayed the beta without changing that risk profile. Re-qualification against the released source is required before Shadow DB is considered for default-on.
The soak ran 24 hours of accumulated exercise across 144 cycles and 288 attempts against the same wheel the installed-wheel gate verified, and its record — including two interruptions and the checks showing they did not affect the result — is [`docs/quality/SHADOW_DB_SOAK_24H_EVIDENCE_2026-07-28.md`](docs/quality/SHADOW_DB_SOAK_24H_EVIDENCE_2026-07-28.md).

### Known limitations

- **Shadow DB: pages over the parse budget are excluded from the read cache.** On a sanitized daily-use vault copy, **3 of 1,014 graph pages (0.30%)** exceed the 15 s default parse budget and are parked. A filesystem sweep of the same vault finds 25 over-budget Markdown files out of 3,378, but 22 of those live in Logseq's own `version-files/` and `bak/` directories, which the cache never reads; the cache indexes `pages/` and `journals/` only. Parse cost is bimodal and uncorrelated with page size — the largest page, 650,106 B, parses in 0.54 s, while a 336,260 B page does not. Over-budget timings scale with machine load and have no bound this corpus can establish: one page did not finish within 115 s under ordinary interactive load. Those pages are quarantined rather than aborting the rebuild — see the per-page quarantine entry under Added — so the rest of the graph is cached and reads for parked pages use Markdown, which stays authoritative. The residual limitation is that a quarantined page gets no FTS or subtree acceleration until it parses within budget. Measurement and TRIZ analysis: [`docs/quality/SHADOW_DB_PARSE_BUDGET_TRIZ_2026-07-27.md`](docs/quality/SHADOW_DB_PARSE_BUDGET_TRIZ_2026-07-27.md); population reconciliation: [`docs/quality/SHADOW_DB_SOAK_24H_EVIDENCE_2026-07-28.md`](docs/quality/SHADOW_DB_SOAK_24H_EVIDENCE_2026-07-28.md).

### Security

- **GitPython dependency hardening** — require `GitPython>=3.1.52` and lock `3.1.54` to include the current dependency security fixes.
- **Strict read-only graph-write contract** — add `MATRYCA_READ_ONLY=false` and optional `MATRYCA_CACHE_PATH`, plus `RuntimeWritePolicy` / `GraphReadOnlyError(code=graph_read_only)`, to define fail-closed canonical graph containment ahead of caller enforcement at the CLI and MCP mutation entry points; extend the same policy to shared atomic/page-lock primitives and graph-local daemon-state, master-catalog, and block-vector persistence before mkdir, temp creation, lock acquisition, rename, backup, unlink, cache invalidation, or post-write hook dispatch, while preserving explicitly external cache writes.

### Added

- **RC upgrade/rollback qualification collector** — `scripts/qualify_rc_upgrade_rollback.py` verifies each declared published baseline in a fresh virtual environment, upgrades it to an explicit local RC wheel, checks default-on Shadow, explicit opt-out, Read Only external-cache isolation, schema-mismatch and failed-rebuild fallback/recovery, and Markdown/graph-file integrity, then reinstalls the baseline. Its result is path- and content-free, fail-closed, and bound to the supplied wheel digest.
- **Per-page Shadow DB parse quarantine** — a page whose bounded parse cannot complete within `MATRYCA_PAGE_PARSE_TIMEOUT_S` is now parked in a new `quarantined_pages` table instead of aborting the whole rebuild. The page is absent from `pages`, so every existing query, FTS trigger, and subtree CTE keeps its exact prior meaning and reads for it route to Markdown; the rest of the graph is cached and health stays `READY` under the widened invariant `indexed + quarantined == source == actual`. A page is released automatically as soon as it parses again. `GET /api/state` reports `shadow_db.quarantined_page_count`, which the Sovereign UI renders, and those pages are excluded from `lag_pages` because they are a settled decision rather than pending work. Quarantine rows are content-free — only the graph-relative file path already held in `pages.file_path`, plus size and timing counters. The schema addition is `CREATE TABLE IF NOT EXISTS`, so existing databases migrate on open. Set `MATRYCA_SHADOW_QUARANTINE_ENABLED=false` to restore the previous strict behaviour where any over-budget page fails the rebuild.
- **Shadow DB not-ready reason in `GET /api/state`** — `shadow_db.not_ready_reason` reports why the read cache is not accelerating reads, using a closed vocabulary of content-free codes (`not_bootstrapped`, `bootstrap_in_progress`, `database_unreadable`, `schema_version_mismatch`, `sync_error`, `full_sync_incomplete`, `page_count_mismatch`) and `null` when the state is `ready` or `disabled`. The Sovereign UI Shadow DB row renders it as a plain-language sentence. A bootstrap aborted by the per-page parse budget surfaces as `full_sync_incomplete`, so the known limitation above is now visible in the UI instead of only in daemon logs. Codes never carry page titles, vault paths, or block identifiers; unknown codes are ignored by the client.
- **Explicit beta-evidence parse deadline** — `wheel` and `soak` require a sanitized, bounded 2–120 second child-only page-parse deadline, record it in resumable evidence, and reject a resume when it changes; this harness setting does not alter the product default of 15 seconds.
- **Final beta code audit gate** — add a fail-closed code audit evidence command that records only sanitized candidate diff, build, CI, scope, and finding summaries after matching the verified candidate wheel.
- **Beta-readiness evidence harness** — add a resumable, privacy-bounded maintainer CLI that validates beta/package versions, evaluates sanitized P0–P2 disposition input, and emits schema-versioned JSON/checkpoints plus a path-free Markdown verdict. The `wheel` collector fail-closes against a one-line daily-vault realpath fingerprint, probes a disposable copy through PyPI `2.0.0a5` → explicit `2.0.0b1` wheel upgrade/recovery scenarios, and records only sanitized evidence; uncollected soak and final code audit gates remain `NOT READY`.
- **Sanitized beta soak collector** — add the bounded `soak` collector for an explicit, fingerprint-matched source vault and separate durable copy. It verifies source stability only across the one-time copy, then records resumable heartbeats, strict working-copy integrity, flag-off/on/restart/FTS/subtree/watcher CRUD/recovery probes, and sanitized count/RSS/timing trends without persisting vault content, identifiers, paths, secrets, or subprocess diagnostics.
- **Bounded AST and Shadow parsing (PR2B/PR2C, #297)** — `src/graph/bounded_page_parse.py` runs Logos/StackMachine parse in a terminable `spawn` worker with `MATRYCA_PAGE_PARSE_TIMEOUT_S` (clamped 2–120s). `GraphAstCache` atomically publishes complete bounded generations and preserves its last good graph on failure; Shadow rebuilds roll back, incremental sync keeps the prior page, persists hash-only diagnostics, and routes reads to Markdown/BM25 until a successful recovery rebuild. Overhead script requires `--graph PATH` (optional `--output`).

### Fixed

- **Deterministic Shadow FTS ties** — `search_graph(bm25)` now orders equal BM25 ranks by block UUID, so repeated retrieval produces a stable result order suitable for reusable inference prefixes.
- **Bounded page-parse receive deadline (#164)** — `BoundedPageParseWorker.parse_text` no longer trusts `Queue.get(timeout=...)` to bound the full worker response; that call only bounds wait-for-readiness, and receipt of a large/partial response could still block past the configured deadline (diagnosed in beta soak attempt r7: `166.923s` against a `120s` deadline). The receive now runs on a daemon thread with the deadline enforced end-to-end by the caller; deadline overrun still kills the worker and returns content-free `timed_out=True` metadata exactly as before.
- **Beta candidate provenance stability** — canonicalize installed wheel `RECORD` evidence and exclude installer-generated entries, so equivalent candidate installs retain the same soak binding while malformed payload evidence fails closed.
- **Beta soak flag-off probe import and failure hygiene** — resolve the Shadow DB path from its connection module so both embedded probes run; persist only stable phase categories without subprocess diagnostics; and resume recoverable ON/OFF probe failures from integrity-checked, corruption-detecting sanitized state without treating a partial pair as a completed trend.
- **Beta soak candidate interpreter provenance** — preserve the requested virtual-environment Python invocation path when it symlinks to a managed interpreter, so soak verification retains the venv's installed site-packages while rejecting non-executable candidates.
- **Beta wheel provenance with symlinked interpreters** — validate installed-module provenance against the active virtual-environment prefix instead of the resolved interpreter target, preventing false evidence failures when the venv executable links to a managed Python installation.
- **Distribution archive hygiene** — release builds stage a clean committed-source snapshot, rebuild the frontend there, build an sdist, and derive the wheel from that sdist; compiled caches and stale ignored assets cannot reach published distributions, and CI rejects any that remain.
- **Catalog merge-save corruption guard (#198)** — `MasterCatalog.save(replace=False)` now aborts after quarantining unreadable or non-object `master_catalog.json` state instead of merging a stale in-memory snapshot with an empty fallback and overwriting unseen catalog rows; explicit `replace=True` remains available for deliberate rebuilds.
- **Dependency security advisories (Dependabot #28–#31)** — require MCP Python SDK `>=1.28.1` to include task/session isolation and WebSocket transport fixes, and refresh the frontend lock to patched `brace-expansion>=5.0.7`. Matryca's MCP entrypoint remains stdio-only; no HTTP, WebSocket, or experimental task transport is enabled.
- **CLI `search bm25` no longer eager-bootstraps AST (#297 / A-CLI-01)** — `matryca search bm25` prepares runtime with `eager_graph=False`, so LogosParser cold load cannot hang BM25 (raw Markdown / Shadow FTS). Other CLI commands keep eager AST warm-up.

### Changed

- **A-CLI-01 audit reproducer** — deterministic generator + `@pytest.mark.slow` parser-only probes for LogosParser pathological latency ([#297](https://github.com/MarcoPorcellato/matryca-plumber/issues/297)); bounded AST/Shadow containment now covers bootstrap and incremental paths.

## [2.0.0-alpha.5] - 2026-07-19

**v2.0.0-alpha.5** — closes the v2-alpha Shadow DB hardening campaign ([#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261)) after **v2.0.0-alpha.4**. Ships CTE depth-truncation status fix ([#289](https://github.com/MarcoPorcellato/matryca-plumber/issues/289) / [#291](https://github.com/MarcoPorcellato/matryca-plumber/pull/291)), state API absolute-path redaction ([#293](https://github.com/MarcoPorcellato/matryca-plumber/issues/293) / [#294](https://github.com/MarcoPorcellato/matryca-plumber/pull/294)), and Axes 5–7 audit probes. Hardening gates Axis 1–7 green with **no open P0/P1**. **Not an RC** — Epic [#20](https://github.com/MarcoPorcellato/matryca-plumber/issues/20) continues toward beta/RC after post-publish soak. Supersedes **`v2.0.0-alpha.4`** / PyPI **`2.0.0a4`** for new installs; prior alphas remain on PyPI (not yanked).

### Fixed

- **Graph Insights silent LLM fallback ([#114](https://github.com/MarcoPorcellato/matryca-plumber/issues/114))** — `run_graph_insights_engine` now emits `logger.exception(...)` before falling back to `_fallback_insights(metrics)` when `llm.generate_graph_insights` raises; `llm_used=False` semantics unchanged. Operators can distinguish LLM-enriched vs deterministic insights in logs.
- **Shadow CTE subtree depth truncation status (#289 / #291)** — `max_depth` clamped to `1` (including `0` and negative inputs) now returns `SubtreeStatus.TRUNCATED` when descendants exist but are excluded; anchor-only excerpt unchanged.
- **Shadow state API `last_sync_error` path redaction (#293 / #294)** — absolute filesystem paths in `META_LAST_SYNC_ERROR` (and SQLite error strings) are replaced with a bounded generic message before the Sovereign UI `/api/state` envelope; graph-relative diagnostics such as `pages/Alpha.md` remain unchanged.

### Tests / Quality

- **Axis 5 CTE audit** — `tests/test_shadow_hardening_axis5_cte.py`: **43 pass, 0 xfail** (post-#289).
- **Axis 6 security audit** — `tests/test_shadow_hardening_axis6_security.py`: **24 pass, 0 xfail** (post-#293).
- **Axis 7 performance audit** — `tests/test_shadow_hardening_axis7_performance.py`: **7 pass** in default CI; slow 10k/50k rebuild probes verified locally (soft ceilings).
- **Campaign [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261)** — Axes 1–7 complete; no residual P0/P1 findings.

### Documentation

- **Maintainer surfaces** synced to **v2.0.0-alpha.5** (README, `ROADMAP.md`, `llms.txt`, `docs/ARCHITECTURE.md`, tracker [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261), `docs/releases/v2.0.0-alpha.5-GITHUB.md`, `SYSTEM_PROMPT.md` via `make build-system-prompt`).

## [2.0.0-alpha.4] - 2026-07-19

**v2.0.0-alpha.4** — Shadow FTS query length bound ([#279](https://github.com/MarcoPorcellato/matryca-plumber/issues/279) / [#286](https://github.com/MarcoPorcellato/matryca-plumber/pull/286)) after **v2.0.0-alpha.3**. Axis 4 FTS5 gate **fully green** — **52 pass, 0 xfail** ([#278](https://github.com/MarcoPorcellato/matryca-plumber/issues/278) audit probe corrected in [#287](https://github.com/MarcoPorcellato/matryca-plumber/pull/287)). **Not an RC** — Axes 5–7 remain open on [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261). Supersedes **`v2.0.0-alpha.3`** / PyPI **`2.0.0a3`** for new installs; prior alphas remain on PyPI (not yanked).

### Fixed

- **Shadow FTS query length bound (#279 / #286)** — user keywords over **512 Unicode characters** (post-`strip`) are rejected with a bounded validation error before FTS preparation or SQLite `MATCH`; no generational BM25 fallback while shadow is `ready`. Shared validation lives in acyclic leaf module `src/shadow/fts_validation.py`.

### Tests / Quality

- **Axis 4 FTS5 audit** — `tests/test_shadow_hardening_axis4_fts5.py`: **52 pass, 0 xfail**; A4-QUERY-07 diacritic contract corrected (#278 / #287 — invalid `cafe`→`caffè` expectation removed).

### Documentation

- **Maintainer surfaces** synced to **v2.0.0-alpha.4** (README, `ROADMAP.md`, `llms.txt`, `docs/ARCHITECTURE.md`, tracker [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261), `docs/releases/v2.0.0-alpha.4-GITHUB.md`, `SYSTEM_PROMPT.md` via `make build-system-prompt`).
- **Operational smoke** — `scripts/smoke_release_alpha4_fts279_bound.py` (public `handle_search_bm25` overlong bound) and `scripts/smoke_release_alpha4_upgrade.py` (PyPI `2.0.0a3` → local `2.0.0a4` wheel).

## [2.0.0-alpha.3] - 2026-07-19

**v2.0.0-alpha.3** — Shadow FTS hyphenated query fix ([#277](https://github.com/MarcoPorcellato/matryca-plumber/issues/277) / [#282](https://github.com/MarcoPorcellato/matryca-plumber/pull/282)) after **v2.0.0-alpha.2**. Axis 4 FTS5 audit ([#280](https://github.com/MarcoPorcellato/matryca-plumber/pull/280)): initial snapshot **27 pass + 3 xfail**; after #277 fix in this release, gate is **28 pass + 2 xfail** ([#278](https://github.com/MarcoPorcellato/matryca-plumber/issues/278) diacritic fold and [#279](https://github.com/MarcoPorcellato/matryca-plumber/issues/279) query length bound remain open). **Not an RC** — Axes 5–7 remain open on [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261). Supersedes **`v2.0.0-alpha.2`** / PyPI **`2.0.0a2`** for new installs; prior alphas remain on PyPI (not yanked).

### Fixed

- **Shadow FTS hyphenated keywords (#277 / #282)** — natural compound tokens such as `state-of-the-art` are quoted before FTS5 `MATCH`, so shadow search no longer mis-parses interior hyphens as boolean `NOT` or falls back to generational BM25 while health is `ready`.

### Tests / Quality

- **Axis 4 FTS5 audit** — `tests/test_shadow_hardening_axis4_fts5.py`: 30 probes; audit #280 initial **27 pass + 3 xfail**; alpha.3 gate after #282 **28 pass + 2 xfail** (#278 and #279 open).

### Documentation

- **Maintainer surfaces** synced to **v2.0.0-alpha.3** (README, `ROADMAP.md`, `llms.txt`, `docs/ARCHITECTURE.md`, tracker [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261), `docs/releases/v2.0.0-alpha.3-GITHUB.md`, `SYSTEM_PROMPT.md` via `make build-system-prompt`).
- **Operational smoke** — `scripts/smoke_release_alpha3_fts277_bm25.py` (public `handle_search_bm25` path) and `scripts/smoke_release_alpha3_upgrade.py` (PyPI `2.0.0a2` → local `2.0.0a3` wheel).

## [2.0.0-alpha.2] - 2026-07-18

**v2.0.0-alpha.2** — Shadow DB hardening after **v2.0.0-alpha.1** ([#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261)): ships the **P1 rename stale-owner fix** ([#272](https://github.com/MarcoPorcellato/matryca-plumber/issues/272) / [#274](https://github.com/MarcoPorcellato/matryca-plumber/pull/274)) missing from PyPI **`2.0.0a1`**, plus Axis 2 parity and Axis 3 routing audit probes. **Not an RC** — Axes 4–7 remain open on [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261). Supersedes **`v2.0.0-alpha.1`** / PyPI **`2.0.0a1`** for new installs; **`2.0.0a0`–`2.0.0a1` remain on PyPI** (not yanked).

### Fixed

- **Shadow incremental rename stale page owner (#272 / #274)** — when a `block_uuid` is owned by another `file_path` whose Markdown file no longer exists (external rename), `sync_page_into_connection` deletes the stale shadow page in the same transaction before upserting blocks; true cross-page duplicates (both files on disk) still raise `ShadowSyncError`.
- **Shadow cross-process writer coordination (#262)** — advisory `shadow.writer.flock` per graph root (shipped **v2.0.0-alpha.1**; included here for operators upgrading from PyPI **`2.0.0a0`** only).
- **Shadow health meta/pages consistency (#264)** — `resolve_shadow_health` and `/api/state` no longer report `ready` when `shadow_meta` page counts diverge from the `pages` table (shipped **v2.0.0-alpha.1**).

### Tests / Quality

- **Axis 2 parity audit** — `tests/test_shadow_hardening_axis2_parity.py`: full rebuild ≡ incremental/watcher paths; **A2-WATCH-02** rename probe green after #274.
- **Axis 3 routing & fallback audit** — `tests/test_shadow_hardening_axis3_routing.py`: **19 probes**, zero confirmed findings; flag/health gating, FTS/subtree fallback contracts, MCP/CLI surface parity.

### Documentation

- **OKF-inspired knowledge bundle (experimental)** — `docs/knowledge/` pilot bundle ([#268](https://github.com/MarcoPorcellato/matryca-plumber/pull/268)) and architecture Phase 2 pilots ([#270](https://github.com/MarcoPorcellato/matryca-plumber/pull/270)); `make docs-check` / `make docs-audit` gates; **`docs/ARCHITECTURE.md` remains SSOT** during observation ([#271](https://github.com/MarcoPorcellato/matryca-plumber/issues/271)).
- **Maintainer surfaces** synced to **v2.0.0-alpha.2** (README, `ROADMAP.md`, `llms.txt`, `docs/ARCHITECTURE.md`, tracker [#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261), `docs/releases/v2.0.0-alpha.2-GITHUB.md`, `SYSTEM_PROMPT.md` via `make build-system-prompt`).

## [2.0.0-alpha.1] - 2026-07-18

**v2.0.0-alpha.1** — Axis 1 hardening on the experimental Shadow DB read cache ([#261](https://github.com/MarcoPorcellato/matryca-plumber/issues/261)). Supersedes **`v2.0.0-alpha`** / PyPI **`2.0.0a0`** for new installs; **`2.0.0a0` remains on PyPI** (not yanked).

### Fixed

- **Shadow cross-process writer coordination (#262)** — advisory `shadow.writer.flock` per graph root serializes rebuild, incremental sync, and delete writers; split flock timeouts (`MATRYCA_SHADOW_WRITER_LOCK_TIMEOUT_S` default 10s for post-write/watchdog, `MATRYCA_SHADOW_REBUILD_LOCK_TIMEOUT_S` default 120s for full rebuild) and `PRAGMA busy_timeout` via `MATRYCA_SHADOW_DB_BUSY_TIMEOUT_MS` (clamped) prevent infinite SQLite waits without masking corruption errors.
- **Shadow health meta/pages consistency (#264)** — `resolve_shadow_health` and `/api/state` no longer report `ready` when `shadow_meta` page counts diverge from the `pages` table.
- **UI server test isolation** — `test_get_state_returns_daemon_checkpoint` clears `MATRYCA_SHADOW_DB_ENABLED` so local env cannot flip `shadow_db` expectations.

### Changed

- **Documentation** — maintainer surfaces synced to **v2.0.0-alpha.1** (README, `ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/CLEAN_CODE_ARCHITECTURE.md`, `docs/PROJECT_DIARY.md`, v2 roadmaps, `v2_preparation_blueprints.md`, `docs/openspec/biological-memory.md`, `docs/releases/v2.0.0-alpha.1-GITHUB.md`, `SYSTEM_PROMPT.md` via `make build-system-prompt`).

## [2.0.0-alpha] - 2026-07-18

**v2.0.0-alpha** — experimental Shadow DB read cache behind `MATRYCA_SHADOW_DB_ENABLED` (default off). Logseq Markdown on disk remains the system of record; generational BM25 and parser subtree reads are unchanged when the flag is unset or shadow health is not `ready`.

### Added

- **Shadow DB connection helper (#181)** — `open_shadow_db` / `shadow_db_path` open sandboxed `shadow.sqlite` under `.matryca_semantic_cache/` and apply schema DDL (Phase 2 infra; sync not wired yet).
- **Shadow incremental sync (#182)** — `post_write` bridge upserts `pages`/`blocks` into `shadow.sqlite` after Markdown commits (read-only on vault files).
- **Shadow FTS5 query (#183)** — `search_blocks_fts` returns BM25-ranked `BlockHit` rows (not yet wired to MCP dispatch; Phase 3).
- **`MATRYCA_SHADOW_DB_ENABLED` (#184)** — `shadow_db_enabled()` opt-in flag in `src/shadow/config.py` and `.env.example` (parse only; runtime wiring in PR-0).
- **Shadow bootstrap & runtime activation (#248)** — `rebuild_shadow_from_graph`, `shadow_meta` health keys, startup bootstrap via `prepare_matryca_runtime`, watchdog reconciliation by `file_path`, and sync bridge gated on `MATRYCA_SHADOW_DB_ENABLED` (Phase 2 operational completion; no FTS routing).
- **Shadow FTS routing for `search_graph(bm25)` (#250)** — when `MATRYCA_SHADOW_DB_ENABLED=true` and shadow health is `ready`, `handle_search_bm25` queries FTS5 with BM25-markdown envelope parity; invalid FTS syntax returns validation errors; backend failures fall back to generational BM25.
- **Shadow recursive CTE subtree helper (#253)** — `query_subtree_by_block_uuid` in `src/shadow/subtree.py` reads block subtrees from `shadow.sqlite` with depth-first ordering, visited-rowid cycle guards, SQL-enforced depth/node limits, UTF-8-safe byte truncation, and parity tests against `MarkdownGraphRepository` (no dispatch wiring).
- **Shadow read-port selector for `read_graph_data(subtree)` (#255)** — `ShadowGraphRepository` routes subtree reads through the CTE helper when `MATRYCA_SHADOW_DB_ENABLED=true` and shadow health is `ready`; `get_graph_read_port` falls back to `MarkdownGraphRepository` when flag is off, health is not `ready`, SQLite fails, or health changes between port selection and query.
- **Shadow DB health on Sovereign UI `/api/state` (#185)** — backward-compatible `shadow_db` row with persisted-meta fields (`state`, `last_full_sync_at`, `source_page_count`, `indexed_page_count`, `lag_pages`, `last_sync_error`), bounded sanitized errors, and a minimal read-only telemetry row in the control room.
- **Phase 3 alpha operator docs** — `llms.txt` §2.6 documents `MATRYCA_SHADOW_DB_ENABLED`; v2 roadmaps updated for shipped read routing ([#177](https://github.com/MarcoPorcellato/matryca-plumber/issues/177)).

### Fixed

- **Shadow duplicate block UUID diagnostics (#251)** — pre-insert guard during bootstrap/incremental sync raises bounded `ShadowSyncError` with sanitized UUID and `file_path` values (no auto-dedup); bootstrap persists the message in `last_sync_error` and reports `error` health while read paths keep Markdown/BM25 fallback.

### Changed

- **`env_str` migration for `MATRYCA_BM25_MODE` ([#169](https://github.com/MarcoPorcellato/matryca-plumber/issues/169) / [#194](https://github.com/MarcoPorcellato/matryca-plumber/pull/194))** — `_bm25_mode()` in `generational_cache.py` now reads `MATRYCA_BM25_MODE` via `env_str()` (strips + lowercases; empty → default) instead of a raw `os.environ.get`; `env_str` added to `src/utils/env_parse.py` and exported in `__all__`; `env_str` import hoisted to module level in `generational_cache.py`; loguru warning on unknown mode value. Tests added for unset/empty → default and value → stripped+lowercased. Thanks to @Maqbool61.

## [1.14.0] - 2026-07-16

**Catalog write-safety, leaf-module dependency direction, and Clean Code Tier F closures**

Reliability and architecture hardening after the [2026-07-16 deep code audit](docs/AUDIT_REPORT_2026-07-16.md). Builds on **v1.13.1** (parser 1.6.0 alignment). No intentional MCP/CLI surface break for vault operators.

### Fixed

- **`MasterCatalog` write-safety ([#210](https://github.com/MarcoPorcellato/matryca-plumber/issues/210) / [#211](https://github.com/MarcoPorcellato/matryca-plumber/pull/211))** — `remove()` followed by `upsert()` of the same title no longer loses the entry on `save()` (`upsert` clears a pending removal); corrupt / non-dict catalog JSON is logged and quarantined during merge-save instead of silently treated as empty; `prune_missing_pages()` records its removals so a plain save cannot undo a prune; `get_case_insensitive` uses a cached casefold index (invalidated on write) instead of a full linear scan under the lock.
- **File watcher ([#211](https://github.com/MarcoPorcellato/matryca-plumber/pull/211))** — handles `on_moved` events (rename routed as delete+create); replaced per-file `threading.Timer` fan-out with a single-thread debounce scheduler.
- **Leaf-module import cycles ([#215](https://github.com/MarcoPorcellato/matryca-plumber/issues/215) / [#216](https://github.com/MarcoPorcellato/matryca-plumber/pull/216))** — 4 of 5 deferred-import cycles resolved by relocating symbols to their true lowest-layer home: `DaemonState` / phase-2 progress metrics from `daemon_state.py` / `daemon_page_queue.py` (not via `maintenance_daemon` re-exports); lint handlers use `daemon.ast_cache` directly; shared `canonicalize_llm_base_url()` in `llm_url_policy.py`; `resolve_existing_page_title` moved to `alias_index.py`. One Tana cycle left intentional (test monkeypatch constraint).

### Added

- **Graph → rag boundary guard ([#171](https://github.com/MarcoPorcellato/matryca-plumber/issues/171) / [#192](https://github.com/MarcoPorcellato/matryca-plumber/pull/192))** — `tests/test_graph_layer_boundary.py` forbids `src/graph/` → `src/rag/` imports in CI; allowlists `generational_cache.py` (lazy `tokenize` import) for a follow-up extraction. Thanks to @Maqbool61.
- **Env clamp-contract tests ([#173](https://github.com/MarcoPorcellato/matryca-plumber/issues/173) / [#187](https://github.com/MarcoPorcellato/matryca-plumber/pull/187))** — parametrized contracts for `MATRYCA_LINK_VERIFY_STRIKES` / `BATCH` / `TIMEOUT` and `MATRYCA_GENERATIONAL_CACHE_MAX_GRAPHS` (bounds, invalid strings, empty → defaults). Thanks to @Maqbool61.
- **Deep code audit report** — [`docs/AUDIT_REPORT_2026-07-16.md`](docs/AUDIT_REPORT_2026-07-16.md) with F1–F11 findings, remediation status, and Mermaid architecture / sequence diagrams; CONTRIBUTING and good-first guides gain matching lifecycle diagrams.

### Changed

- **Shared `env_parse` adoption (Tier F)** — `concurrency_probe` uses `env_bool("MATRYCA_ALLOW_FLOCK_DEGRADATION")` instead of a private helper ([#172](https://github.com/MarcoPorcellato/matryca-plumber/issues/172) / [#188](https://github.com/MarcoPorcellato/matryca-plumber/pull/188)); `plumber_config` drops the `_env_int` shim so agent modules call `utils.env_parse.env_int` directly ([#170](https://github.com/MarcoPorcellato/matryca-plumber/issues/170) / [#191](https://github.com/MarcoPorcellato/matryca-plumber/pull/191)). Thanks to @Maqbool61.
- **Dependencies** — Sovereign UI frontend npm group bumps ([#190](https://github.com/MarcoPorcellato/matryca-plumber/pull/190), [#218](https://github.com/MarcoPorcellato/matryca-plumber/pull/218)); `astral-sh/setup-uv` in the github-actions Dependabot group ([#189](https://github.com/MarcoPorcellato/matryca-plumber/pull/189), [#195](https://github.com/MarcoPorcellato/matryca-plumber/pull/195)).
- **Documentation** — README star-history section and duplicate header fix; docs aligned to post-audit code state; `PROJECT_DIARY` records F1–F11 remediation.

## [1.13.1] - 2026-07-02

**Logseq Matryca Parser 1.6.0 alignment**

### Changed

- **`logseq-matryca-parser`** — minimum dependency raised to **1.6.0** (from `>=1.4.0`); inherits **1.4.2** agent-write newline splice safety, resilient X-Ray state reload, SYNAPSE cyclic-embed truncation, plus **1.6.0** Clean Architecture graph APIs (`iter_attached_nodes`, `is_tracked_markdown_path`).
- **`_headless_append_child`** — normalizes source files missing a trailing newline before line splice (parity with parser **1.4.2**); uses per-node `tab_size_for_node` for indentation.
- **`load_alias_registry`** — maps parser `SessionAliasRegistryError` (1.4.2+) to the existing corrupt-state `ValueError` contract.

## [1.13.0] - 2026-07-02

**Clean Code refactor — daemon & dispatch modularization (v2 Phase 0–1)**

### Added

- **v2 Phase 1 — `GraphReadPort`** — `src/graph/ports/read.py` defines a boundary-safe read protocol; `MarkdownGraphRepository` in `src/agent/markdown_graph_repository.py` delegates to existing `graph_tool_helpers` and `matryca_hooks`. Parity tests in `tests/test_graph_repository.py`.
- **Community onboarding** — README **Community** section (Discussions, good-first issues, sponsor link); Discussions and Sponsors badges; [`docs/FIRST_CONTRIBUTION.md`](docs/FIRST_CONTRIBUTION.md); [`.editorconfig`](.editorconfig).

### Changed

- **GitHub issue triage (2026-07-01)** — pass 1: 33 shipped audit issues closed; pass 2: #42, #91, #92 closed; pass 3: #38, #113 closed; pass 4: #97 closed (OCC filesystem docs), ROADMAP/CONTRIBUTING good-first sync; performance backlog #46–#50, #54–#55 annotated; good-first refresh on Tier D/F and #43/#52/#114; Epic [#20](https://github.com/MarcoPorcellato/matryca-plumber/issues/20) pinned; log [`docs/quality/ISSUE_TRIAGE_2026-07-01.md`](docs/quality/ISSUE_TRIAGE_2026-07-01.md).
- **`docs/ARCHITECTURE.md`** — OCC filesystem resolution constraints; graph dispatch module map ([#59](https://github.com/MarcoPorcellato/matryca-plumber/issues/59)).
- **`maintenance_daemon` SRP ([#58](https://github.com/MarcoPorcellato/matryca-plumber/issues/58))** — split the ~3,300-line god module into six focused `daemon_*` slices plus a ~1,280-line orchestrator. New modules: `daemon_state`, `daemon_process_lock`, `daemon_semantic_write`, `daemon_page_queue`, `daemon_llm_cycle`, `daemon_llm_client`. `maintenance_daemon.py` keeps bootstrap, `run_cycle`, cluster grouping, telemetry, and **backward-compatible re-exports**. Documented in [`docs/CLEAN_CODE_ARCHITECTURE.md`](docs/CLEAN_CODE_ARCHITECTURE.md#maintenance-daemon-module-map-issue-58).
- **`graph_dispatch` handler registry ([#59](https://github.com/MarcoPorcellato/matryca-plumber/issues/59), v2 Phase 0–1)** — extracted five `dispatch_*_handlers.py` modules (read, search, mutate, refactor, lint); `graph_dispatch.py` (~565 lines) retains headless write runtime (`_headless_append_child`, outline writes, target resolution) and thin `dispatch_*` delegates. Subtree reads route through `GraphReadPort` / `MarkdownGraphRepository`. Tests: `tests/test_graph_dispatch_*.py`, `tests/test_graph_repository.py`. Documented in [`docs/CLEAN_CODE_ARCHITECTURE.md`](docs/CLEAN_CODE_ARCHITECTURE.md#graph-dispatch-module-map-issue-59) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#graph-dispatch-slices-issue-59--shipped).
- **`docs/quality/ISSUE_TRIAGE_2026-07-01.md`** — #58/#59 closed; updated line counts for `graph_dispatch` + handler modules.
- **`CODE_OF_CONDUCT.md`** — enforcement contact **marco@matryca.ai** (replaces placeholder).
- **`SECURITY.md`** — **Supported versions** table (1.13.x active; private report email).

## [1.12.1] - 2026-06-29

**Contributor hygiene & v2.0 preparation index (documentation-only patch)**

### Added

- **Clean Code & Clean Architecture SSOT** — [`docs/CLEAN_CODE_ARCHITECTURE.md`](docs/CLEAN_CODE_ARCHITECTURE.md) maps Uncle Bob's dependency rule, SOLID, and Clean Code practices to `src/graph/`, use cases, and adapters; cross-links [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Cursor rule `12-clean-code-architecture`** — on-request repo-wide boundaries, `env_parse` DI, graph layer tests; indexed in [`AGENTS.md`](AGENTS.md) and [`.cursorrules`](.cursorrules).
- **Tier F good-first backlog** — six Clean Code slices ([#168](https://github.com/MarcoPorcellato/matryca-plumber/issues/168)–[#173](https://github.com/MarcoPorcellato/matryca-plumber/issues/173)); `scripts/populate_gfi_tier_f.sh`; label `clean-code`; blueprints in [`good_first_issues_blueprints.md`](good_first_issues_blueprints.md).
- **v2.0 preparation index** — [`docs/roadmaps/ROADMAP_V2_PREPARATION.md`](docs/roadmaps/ROADMAP_V2_PREPARATION.md) (five phases, Safe-Sync, semver rollout); phase issues [#174](https://github.com/MarcoPorcellato/matryca-plumber/issues/174)–[#178](https://github.com/MarcoPorcellato/matryca-plumber/issues/178); slices [#179](https://github.com/MarcoPorcellato/matryca-plumber/issues/179)–[#186](https://github.com/MarcoPorcellato/matryca-plumber/issues/186); [`v2_preparation_blueprints.md`](v2_preparation_blueprints.md); [`docs/openspec/biological-memory.md`](docs/openspec/biological-memory.md); `scripts/populate_v2_preparation.sh`; Epic [#20](https://github.com/MarcoPorcellato/matryca-plumber/issues/20) bodies refreshed.

## [1.12.0] - 2026-06-24

**Prompt Clean Architecture (plan v3) — Tier-1 DI, L0 write safety, SYSTEM_PROMPT fragment assembly**

### Added

- **L0 write safety** — `src/graph/safety/validators.py` (`reject_id_line_deletion`, `reject_protected_zones_modification`) invoked before semantic index commits; `tests/test_safety_validators.py`.
- **Agent instruction router** — root [`AGENTS.md`](AGENTS.md) maps Cursor vs runtime vault audiences; `make agents-check` / `scripts/check_agents_coherence.py` guard path drift, `llms.txt` byte-identity, and `SYSTEM_PROMPT.md` citation.
- **Tier-1 prompt architecture** — `src/agent/prompts/core.py` (`SystemPromptBuilder`, Tier-1A/B templates); domain builders under `semantic_lint/`, `bootstrap/`, `compression/`, `plumber_modules/marpa/`, `plumber_modules/llm_prompts/`, `graph/insights/`; constructor injection on `InstructorLLMClient`.
- **Paradigm SSOT** — [`docs/openspec/logseq-paradigm.md`](docs/openspec/logseq-paradigm.md) → [`docs/openspec/agent/paradigm.md`](docs/openspec/agent/paradigm.md).
- **`SYSTEM_PROMPT.md` assembly** — [`docs/openspec/agent/`](docs/openspec/agent/) fragments, `make build-system-prompt`, `make check-system-prompt` (fragment `build-hash` in generated banner); Soft Gate decision tree in `soft-gate.md`.
- **Prompt hash snapshots** — `tests/prompt_hash_snapshots.json` + `pytest tests/test_daemon_prompts.py --update-prompt-hashes`; `tests/test_llm_client_prompt_injection.py` verifies DI on `InstructorLLMClient`.
- **Assembly guard** — `build_system_prompt.py` fails when `docs/openspec/agent/*.md` exists but is missing from `_assembly_order.txt`.
- **Cursor rule `11-prompt-maintainer`** — on-request trigger→action checklist for prompt fragments, Tier-1 builders, and MCP docstrings; indexed in [`.cursorrules`](.cursorrules) and [`AGENTS.md`](AGENTS.md).

### Changed

- **Semantic lint prompt** — rule (6) dead-zone invariant; harvest/insights prompts aligned to cross-lingual output (no English-only hardcoding).

### Documentation

- **[`docs/PROMPT_ARCHITECTURE.md`](docs/PROMPT_ARCHITECTURE.md)** — Clean Architecture / Clean Code map for Tier-1, L0, Tier-2 assembly; mermaid + ASCII data-flow diagrams.
- **`docs/ARCHITECTURE.md`**, **`README.md`**, **`ROADMAP.md`**, **`PROJECT_DIARY.md`** — harmonized for plan v3 and v1.12.0.

### Changed
- **Tech Debt (#62):** `flock_available()` in `platform_lock.py`; unified `_format_node_markdown` in `matryca_hooks.py`; `BootstrapHarvestStatus` imported from `bootstrap_harvest.py`.
- **Tech Debt (#64):** Added `SessionAliasRegistry.register_alias()` and `alias_items()` public methods in `alias_state.py` subclass; updated `graph_tool_helpers.py` and `tests/test_alias_state.py` to use the subclass — all `# noqa: SLF001` suppressions removed.

## [1.11.2] - 2026-06-24

**Graph layer boundary refactor, bounded RAM caches, and OCC nanosecond parity**

### Added

- **Graph layer ports** — `src/graph/post_write.py` (`PageWrittenEvent` pub/sub), `src/graph/ast_cache.py` (canonical AST RAM cache + auto-registered post-write delta handler), `src/graph/daemon_checkpoint.py` (read-only `.matryca_daemon_state.json` bootstrap gate without importing `maintenance_daemon`), `src/graph/cognitive_llm.py`, `src/graph/cooperative_yield.py`, `src/graph/harvest_runtime.py`, `src/graph/page_namespace.py`, `src/graph/prompt_constraints.py`, `src/graph/prompt_layout.py`; agent/daemon modules re-export for backward compatibility. Enforced by `tests/test_graph_layer_boundary.py`.
- **Shared env parsing** — `src/utils/env_parse.py` (`env_bool`, `env_int`, `env_float` with invalid-value warnings); adopted across graph, semantic, and agent config paths ([#62](https://github.com/MarcoPorcellato/matryca-plumber/issues/62) partial).
- **Generational cache LRU** — `MATRYCA_GENERATIONAL_CACHE_MAX_GRAPHS` (default 4, clamp 1–32) caps concurrent vault alias/BM25 caches ([#136](https://github.com/MarcoPorcellato/matryca-plumber/issues/136)).
- **Dual-embedding memory modes** — `MATRYCA_BLOCK_VECTOR_STORE_MODE=ondemand|resident` (default **ondemand**); `MATRYCA_BLOCK_VECTOR_STORE_MAX_GRAPHS` LRU cap; page-scoped streaming merge via `apply_page_block_vector_updates()` ([#51](https://github.com/MarcoPorcellato/matryca-plumber/issues/51) partial).
- **Phase 2 progress baseline** — `DaemonState.phase2_vault_baseline_total` stabilizes Sovereign UI vault denominator when live totals shrink ([#137](https://github.com/MarcoPorcellato/matryca-plumber/issues/137)).
- **`SemanticRuntimeConfig`** — injectable embedding/hybrid settings for the semantic indexer path.

### Changed
- **Graph → daemon dependency inversion ([#134](https://github.com/MarcoPorcellato/matryca-plumber/issues/134))** — `markdown_blocks.atomic_write_bytes` emits `graph.post_write.emit_page_written`; daemon `post_write_hooks` is a thin adapter; AST refresh registers as a graph-local handler.
- **Agent → graph moves** — cooperative yield, prompt layout/constraints, cognitive LLM protocols, harvest runtime, and page namespace detection canonical in `src/graph/`; agent modules re-export.
- **OCC mtime nanoseconds ([#153](https://github.com/MarcoPorcellato/matryca-plumber/issues/153) partial)** — `occ_snapshot` / `read_file_mtime_ns` / exact `st_mtime_ns` drift checks on page writes (legacy second-resolution snapshots preserved).
- **`graph_dispatch` write_outline TOCTOU ([#133](https://github.com/MarcoPorcellato/matryca-plumber/issues/133))** — resolve + write run in one `asyncio.to_thread` sync function.
- **`bootstrap_status.collect_bootstrap_status`** — reads checkpoint via `graph.daemon_checkpoint`, not full daemon state load.
- **Generational alias build retry** — up to 3 attempts when `sig_before != sig_after` during concurrent writes ([#155](https://github.com/MarcoPorcellato/matryca-plumber/issues/155) mitigation).
- **Journal detection in graph layer ([#71](https://github.com/MarcoPorcellato/matryca-plumber/issues/71) partial)** — `is_journal_page_title_in_index()` in `alias_index`; cached wrapper in `generational_cache`; injectable `alias_index` on `should_skip_entity_overlap_pair`.
- **Observability** — daemon state/checkpoint `.bak` restore/copy failures, link-registry merges, journey-log upsert, and watcher deletes now log exceptions instead of silent `suppress(OSError)`.
- **Documentation** — README, `llms.txt`, ROADMAP, ARCHITECTURE, PROJECT_DIARY harmonized for **v1.11.2** with layer-boundary Mermaid diagrams and memory-budget flow.
- **Quality triage — Claude Architectural Audit 2026-06-24** — [`docs/quality/CLAUDE_ARCH_AUDIT_TRIAGE_2026-06-24.md`](docs/quality/CLAUDE_ARCH_AUDIT_TRIAGE_2026-06-24.md); GitHub [#155](https://github.com/MarcoPorcellato/matryca-plumber/issues/155)–[#157](https://github.com/MarcoPorcellato/matryca-plumber/issues/157).
- **Quality triage — Clean Architecture Audit 2026-06** — [`docs/quality/CLEAN_ARCH_AUDIT_TRIAGE_2026-06.md`](docs/quality/CLEAN_ARCH_AUDIT_TRIAGE_2026-06.md); [#153](https://github.com/MarcoPorcellato/matryca-plumber/issues/153), [#154](https://github.com/MarcoPorcellato/matryca-plumber/issues/154).
- **Contributor onboarding** — Good-first [#118](https://github.com/MarcoPorcellato/matryca-plumber/issues/118) shipped via @blackwolf225 ([#122](https://github.com/MarcoPorcellato/matryca-plumber/pull/122)); **Tier E** backlog [#143](https://github.com/MarcoPorcellato/matryca-plumber/issues/143)–[#152](https://github.com/MarcoPorcellato/matryca-plumber/issues/152) — see [`good_first_issues_blueprints.md`](good_first_issues_blueprints.md).
- **Repomix pack** — `repomix.config.json` `include` allowlist aligned with code-graph clusters; `.repomixignore` deduplicated.
- **Repository hygiene (TRIZ separation-in-space)** — vendor graph indexer tooling under gitignored `.local/`; public wrappers `scripts/provision-local-workspace.sh` and `scripts/reindex-code-graph.sh`.

### Fixed

- **Lock backoff downgrade ([#132](https://github.com/MarcoPorcellato/matryca-plumber/issues/132))** — skip re-backoff when file was already `processed`.
- **TUI daemon state load ([#130](https://github.com/MarcoPorcellato/matryca-plumber/issues/130))** — narrow exception catch + breadcrumb log.
- **Journal link registry ([#131](https://github.com/MarcoPorcellato/matryca-plumber/issues/131))** — log merge failures during structural settle.
- **Journal settle (#128)** — link registry merge failures during journal structural settle log exception details while preserving non-blocking settle flow.
- **CI / deps ([#118](https://github.com/MarcoPorcellato/matryca-plumber/issues/118))** — `httpx2>=2.4.0` in `[project.optional-dependencies] dev` silences `StarletteDeprecationWarning` from `fastapi/testclient` during tests (thanks to @blackwolf225 in #122).

## [1.11.1] - 2026-06-23

**Logseq Matryca Parser 1.4.0 alignment**

### Changed

- **`logseq-matryca-parser`** — minimum dependency raised to **1.4.0** (from `>=1.3.1`); inherits parser **1.3.x** public API and graph parity, plus **1.4.0** robustness: 31 bug-hunt fixes, canonical page iteration, case-insensitive tag/search, live watcher delete/move handling, SYNAPSE embed safety.
- **Ruff format** — `tags.py`, `write.py`, `test_tana_convert.py`, `test_tana_tags.py` aligned with `make ci` format-check.

## [1.11.0] - 2026-06-23

**Tana → Logseq OG migration**

### Added

- **Tana workspace JSON import** — Full pipeline: [`src/agent/importers/tana/`](src/agent/importers/tana/) (`ijson` streaming, `logseq/config.edn` journal routing, hybrid placement, depth-split, catalog + in-flight wikilink resolution, `tana-id` idempotent OCC writes, `Tana/Import Log` ledger); orchestrator [`src/agent/tana_import.py`](src/agent/tana_import.py); CLI **`matryca import tana --file … [--apply]`** (dry-run default, JSON stdout); MCP **`import_tana`** (`dry_run=True` default). OpenSpec: [`docs/openspec/tana-import.md`](docs/openspec/tana-import.md). Tests: `tests/test_tana_*.py`, `tests/test_tana_e2e.py`.
- **v2.0 roadmaps** — Maintainer checklists for Shadow DB ([#24](https://github.com/MarcoPorcellato/matryca-plumber/issues/24)) and Nacre-inspired biological memory layer: [`docs/roadmaps/ROADMAP_V2_SHADOW_DB.md`](docs/roadmaps/ROADMAP_V2_SHADOW_DB.md), [`docs/roadmaps/ROADMAP_V2_BIOLOGICAL_MEMORY.md`](docs/roadmaps/ROADMAP_V2_BIOLOGICAL_MEMORY.md); cross-links in [`ROADMAP.md`](ROADMAP.md) and [`docs/openspec/README.md`](docs/openspec/README.md).
- **v2.0 shadow schema** — [`src/shadow/schema.py`](src/shadow/schema.py) DDL for Logseq read cache (`pages`, `blocks`, `block_refs`, `blocks_fts`) plus biological memory tables (`memory_nodes` through `memory_snapshots`); `apply_shadow_schema()` helper and [`tests/test_shadow_schema.py`](tests/test_shadow_schema.py).
- **v2.0 biological memory decay (Epic #99, Phase A)** — [`src/memory/decay.py`](src/memory/decay.py) Ebbinghaus pure math (`calculate_decayed_weight`, `calculate_stability`, `MemoryEdgeState`) ported from Nacre with numerical parity tests in [`tests/test_decay.py`](tests/test_decay.py).

### Fixed

- **Import cycle (P2)** — Broke `alias_index` ↔ `generational_cache` runtime cycle: pure `is_journal_page_title_in_index(AliasIndex, …)` in domain layer; cached `is_journal_page_title(graph_root, …)` lives in `generational_cache`; `should_skip_entity_overlap_pair` accepts injected `alias_index`.
- **Flaky CI test** — 3000-page semantic clustering scale test moved to `tests/slow/` (`@pytest.mark.slow`, 15s ceiling) after intermittent failures under full-suite load (~9s vs 8s threshold); structural assertions unchanged.
- **Core:** `link_verification` now correctly uses `file_mtime_drifted()` with exact nanosecond precision for OCC checks (thanks to @gaoflow in #88).
- **Daemon shutdown (#44):** Final catalog and daemon state save failures now log exception details instead of being silently suppressed during graceful shutdown (thanks to @gaoflow in #100).
- **Daemon shutdown (#101):** SIGTERM/SIGINT token-log shutdown breadcrumb failures now emit exception details instead of being silently suppressed.
- **TUI dashboard (#102):** Token activity tail and daemon state refresh I/O failures now log exception details while preserving the existing fallback UI.
- **TUI dashboard (#127):** Daemon state load failures now catch only expected state I/O/JSON/value errors and log a breadcrumb before falling back to the cached or empty state.
- **Catalog sync (#103):** Phase-2 post-write catalog updates now persist page mtimes with nanosecond precision.
- **Semantic clusters (#104):** Cluster cache loads now read `semantic_clusters.json` under the shared JSON flock.

### Changed

- **Documentation** — README, `llms.txt`, ROADMAP, ARCHITECTURE, PROJECT_DIARY, OpenSpec index harmonized for **v1.11.0** with Tana import as headline feature; eight-tool MCP surface across `SYSTEM_PROMPT.md`, `agent-dx.md`, `llm-os-instructions.md`, `hermes-agent.md`, `ingest.md` cross-link.
- **Contributor onboarding:** Five good-first issues ([#101](https://github.com/MarcoPorcellato/matryca-plumber/issues/101)–[#105](https://github.com/MarcoPorcellato/matryca-plumber/issues/105)) shipped via @gaoflow; Tier D backlog ([#125](https://github.com/MarcoPorcellato/matryca-plumber/issues/125)–[#129](https://github.com/MarcoPorcellato/matryca-plumber/issues/129)) — see [`good_first_issues_blueprints.md`](good_first_issues_blueprints.md).
- **Test coverage (#105):** Graceful shutdown tests now assert cleanup still runs after final catalog/state save failures.

## [1.10.6] - 2026-06-19

**Concurrency integrity — unified flock + hub page OCC**

### Fixed

- **JSON sidecar flock parity (#40)** — `cross_process_json_flock` shares `src/utils/platform_lock.py` with page RMW locks: non-blocking acquire with exponential backoff, blocking fallback after NB exhaustion, `MATRYCA_ALLOW_FLOCK_DEGRADATION`, and thread-local reentrancy depth tracking (fixes nested catalog/registry deadlocks and reduces pytest-xdist lock thrashing).
- **Hub page OCC (#34)** — `write_generated_hub_page` in `src/graph/generated_hub_write.py` wraps Master Index and Graph Insights compiles: pre-compile `occ_snapshot`, `page_rmw_lock`, and `atomic_write_bytes_if_unchanged`; concurrent human edits during compile log a graceful skip (derived pages regenerate on the next daemon cycle).

### Changed

- **Documentation** — README, `llms.txt`, ROADMAP, ARCHITECTURE, PROJECT_DIARY harmonized for v1.10.6; new Mermaid diagrams for unified `platform_lock` and hub-page compile writes ([#34](https://github.com/MarcoPorcellato/matryca-plumber/issues/34), [#40](https://github.com/MarcoPorcellato/matryca-plumber/issues/40)).
- **GitHub backlog hygiene** — Closed shipped audit issues #35, #36, #37, #41, #67, #68, #70; tagged six good-first issues (#45, #53, #56, #69, #71, #85) with `good first issue` + `help wanted` and welcome comments; opened [#85](https://github.com/MarcoPorcellato/matryca-plumber/issues/85) for `BootstrapHarvestStatus` Literal dedup (slice of #62). Docs: [`good_first_issues_blueprints.md`](good_first_issues_blueprints.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), [`ROADMAP.md`](ROADMAP.md).
- **`llms.txt` contributor discovery** — Good-first issue filter and scoped task table for agents asking how to contribute to the codebase (`llms.txt`, `.well-known/llms.txt`).

## [1.10.5] - 2026-06-19

**Logseq Matryca Parser 1.3.1 alignment**

### Changed

- **`logseq-matryca-parser`** — minimum dependency raised to **1.3.1** (from `>=1.1.1`); inherits graph parity from 1.2.x (YAML frontmatter, case-insensitive page routing, asset extraction, round-trip fixes) and the 1.3.0 public API surface (`LogosParser`, `SessionAliasRegistry`, `discover_graph_files` at package root).
- **Parser import alignment** — `src/rag/matryca_hooks.py`, `src/agent/ingestion.py`, and `tests/conftest.py` use root-level parser exports; `src/daemon/ast_cache.py` counts bootstrap files via `discover_graph_files` (parser path exclusions).

## [1.10.4] - 2026-06-19

**Dependency maintenance & CI toolchain**

### Changed

- **CI / GitHub Actions** — `actions/checkout@v7` (all workflows, including metrics-saver from v4), `dependency-review-action@v5`, `astral-sh/setup-uv@v8.2.0`.
- **Sovereign UI frontend** — npm patch/minor bumps: `react-dom` 19.2.7, Tailwind CSS 4.3.1 stack, `lucide-react` 1.21.0, `eslint-plugin-react-refresh` 0.5.3.
- **Dependabot** — weekly groups for `github-actions` and `frontend-npm` to reduce PR flood (supersedes Dependabot PRs #75–#82).

## [1.10.3] - 2026-06-18

**Infrastructure hardening & Sovereign UI resilience**

### Changed

- **Sovereign UI API** — `POST /api/config` and graph-path saves offload `.env` I/O and `prepare_matryca_runtime()` to a worker thread so telemetry polling stays responsive during configuration writes; LM Studio model discovery uses `httpx` (no redirects) instead of `urllib`; control-room startup calls `configure_loguru()` for rotating file logs.
- **LLM structured output** — Pydantic LLM/outline models use `extra="forbid"`; OpenAI strict JSON schemas are generated recursively via the SDK helper; completion calls emit `max_completion_tokens` for o-series/gpt-5 models and legacy `max_tokens` for local servers.
- **CodeQL** — workflow query suite narrowed from `security-and-quality` to `security-extended` so Code Scanning reports security findings only (drops maintainability noise such as cyclic-import and unused-variable alerts).

### Security

- **Lock sidecar permissions** — cross-process flock files (`json_flock`, page RMW locks, daemon lock) created with `0o600` instead of `0o644` (CodeQL `py/overly-permissive-file`).

## [1.10.2] - 2026-06-18

**Fast test gate & CI fixes**

### Fixed

- **CI mypy** — `test_semantic_cache_router` patches `time.time` via dotted module path so strict mypy passes (`attr-defined` clean).

### Changed

- **`make test-fast`** — skips `@pytest.mark.integration` subprocess/bootstrap tests; removes real sleeps from TTL and I/O-retry unit tests; adds `make test-integration` for the excluded slice (~4–5s local gate on typical hardware).

## [1.10.0] - 2026-06-18

**Catalog Integrity & OSS Maturity**

### Fixed

- **Harvest catalog drift guard (#37)** — `catalog.upsert` runs only when `_append_minimal_semantic_index` confirms the page write (or the header is already present); OCC abort returns `pending_llm` without catalog/page drift.
- **Link registry atomic save (#41)** — `_save_registry_unlocked` uses `atomic_write_bytes`, matching backlink index and daemon state persistence.
- **Master catalog merge-on-save (#36)** — `MasterCatalog.save()` reloads disk state under flock and merges page rows by `last_mtime` (with explicit `replace=True` for prune); pending `remove()` deltas propagate on merge so harvest and daemon writers no longer clobber each other.
- **Master catalog load flock (#35)** — `load_master_catalog` reads `master_catalog.json` (and `.bak` restore) under `cross_process_json_flock`, matching the save path and `backlink_index` load pattern; backup refresh also runs under flock.
- **Frontend ESLint (react-hooks v7)** — Sovereign UI hooks/components refactored to derived state, `useSyncExternalStore` hydration, and deferred mount fetches; config module exempt from fast-refresh export rule.
- **Flaky xdist test** — `test_bootstrap_harvest_uses_stateless_messages_when_compression_enabled` isolates `LOGSEQ_GRAPH_PATH` and identity injection so parallel workers get deterministic `_completion_messages` output.

### Changed

- **Documentation** — README, `llms.txt`, ROADMAP, ARCHITECTURE, PROJECT_DIARY, OpenSpec index, and Ironclad Shield checklist harmonized for v1.10.0 catalog/registry integrity ([#35](https://github.com/MarcoPorcellato/matryca-plumber/issues/35)–[#37](https://github.com/MarcoPorcellato/matryca-plumber/issues/37), [#41](https://github.com/MarcoPorcellato/matryca-plumber/issues/41)).
- **`make test-fast`** — caps pytest-xdist at `NUM_WORKERS` (default `4`) to avoid lock thrashing on file-heavy tests; skips `tests/slow/` and `test_security_remediation.py`; adds `make test-full` alias for the coverage gate (`make test` unchanged for CI).
- **OSS / GitHub hygiene** — PR template, CODEOWNERS, [`SUPPORT.md`](SUPPORT.md), frontend ESLint/Vitest in CI, CodeQL, dependency-review on PRs, npm Dependabot, release verify job, version-consistency guard (`scripts/check_version_consistency.py`), PyPI metadata enrichment (720+ tests).

### Security

- **Dependency advisories** — Bump transitive Python packages (`starlette` 1.3.1, `aiohttp` 3.14.1, `cryptography` 49.0.0, `python-multipart` 0.0.32) and frontend toolchain (`vite` 8.0.16+, `esbuild` 0.28.1+, `@babel/core` 7.29.7) to clear open Dependabot alerts.

## [1.9.15] - 2026-06-12

**Strict Mypy Compliance & Journal Phase-2 Bypass**

### Fixed

- **Mypy strictness (#60)** — Removed all 11 `# type: ignore` suppressions under `src/`; replaced with `cast()`, `isinstance()` narrowing, `Path()` coercion, a `_FilesystemObserver` Protocol, and lambda key functions so strict mypy passes without cheats.

### Changed

- **Journal Phase-2 skip** — Daily notes under `journals/` receive Phase-1 structural indexing only (AST cache refresh, link registry, OCC `mtime` ledger); semantic LLM indexing and dual embeddings are bypassed (`src/agent/maintenance_daemon.py`).

## [1.9.14] - 2026-06-10

**Contributor Readiness & Tech Debt Cleanup**

### Added

- **Good First Issues blueprints** — Root [`good_first_issues_blueprints.md`](good_first_issues_blueprints.md) with six curated v1.9.x audit issues and copy-paste GitHub contributor guide comments for external onboarding.

### Fixed

- **SessionAliasRegistry SLF001** — Centralized upstream private dict access in `safe_update_alias` / `safe_alias_items` helpers (`src/agent/alias_state.py`); `graph_tool_helpers.py` no longer mutates `_alias_to_uuid` directly (#64).
- **HTTP NoRedirect DRY** — Shared `NoRedirect` handler in `src/utils/network.py` replaces duplicate classes in `preflight.py` and `ui_server.py` (#62).

### Changed

- **README onboarding** — Narrative hook, Karpathy positioning, non-technical “What it does for you” list, comparison table vs Logseq AI / Obsidian plugins, PyPI Downloads badge; Architecture section moved below Quick Install.
- **Roadmap** — New root [`ROADMAP.md`](ROADMAP.md) (v1.9.x perfection track → v2.0 Shadow DB & Safe-Sync); linked from README Documentation Map.
- **Phase 2 semantic clustering** — Daily journal pages under `journals/` are excluded from Louvain neighborhood clustering and from `[CLUSTER FOCUS]` LLM context injection; they process in a flat `[journals]` group instead of bloating `[unclustered]` (`src/graph/semantic_clustering.py`, `src/agent/maintenance_daemon.py`).
- **Entity consolidation** — Skip `assess_entity_overlap` LLM calls when either title is a `journals/` page or a Logseq daily date string (e.g. `Tue, 22-10-2024`, `2024_10_22`); fixes wasted person-vs-date token spend (#68).

## [1.9.13] - 2026-06-10

**Enterprise Resilience Update — 12 architectural hardening fixes**

### Fixed

#### Security & Sandbox

- **`templates_subdir` path traversal** — `ensure_graph_runtime_directories` rejects `..` segments in wiki YAML `templates_subdir` and falls back to `templates`, so the Vault Sandbox cannot be bypassed via wiki config.
- **Bounded JSON read (TOCTOU)** — `read_bounded_json` reads at most `cap + 1` bytes in a single `open("rb")` call, closing the stat-then-read race that could bypass the memory-DoS cap.

#### RAG & AI Precision

- **Semantic cache key collision** — `semantic_cache_key` prefixes the parent directory name so pages with the same basename in different namespaces no longer share a cache entry.
- **Dual embedding text dedup** — `_block_text` skips identical `content`/`clean_text` pairs so plain blocks are not embedded twice (prevents cosine-score skewing).
- **Subtree heading filter** — `read_subtree_markdown` stops at the matched heading's indent so sibling sections are not leaked into the excerpt (saves tokens, prevents hallucinated context).
- **LLM JSON repair (unbalanced slice)** — `_recover_unbalanced_json_slice` finds the last structural `}`/`]` outside string literals, so truncated payloads with `}` inside values are not silently truncated.
- **LLM JSON repair (array roots)** — `extract_json_payload_regex()` prefers whichever of `{` or `[` appears first, so array-shaped payloads (e.g. `refactor_blocks` **reparent** groups) are no longer collapsed to their leading object; `balance_json_brackets()` closes truncated interleaved structures in correct nesting order (`}]` not `]}`).
- **LLM JSON repair (string-aware trim)** — `strip_trailing_json_garbage()` uses balanced object/array scanning instead of a regex, so `}` / `[` inside string values (code snippets, markdown) are not mistaken for trailing garbage.

#### Core Stability & Automation

- **Block vector store self-heal** — `load_block_vector_store` catches corrupt vector records (`ValueError`/`TypeError`) and falls back to an empty store instead of hard-crashing hybrid search.
- **Journey ledger restore** — `JourneyDayLedger.from_json` coerces corrupt numeric fields via `_coerce_int`, so hand-edited daemon state no longer blocks restart.
- **MCP tool options (`bounded_int_from_options`)** — JSON booleans (`true`/`false`) are rejected instead of silently coercing to `0`/`1` via `int()`.
- **`plumber stop` exit code** — CLI returns non-zero when `stop_daemon` reports `ok: false`, matching `start`/`audit`/`cluster` behavior for automation.
- **Alias index (comma in wikilink)** — `_split_alias_segments` reuses `split_logseq_property_list_values` so `alias:: [[Acme, Inc]], Acme Corp` no longer splits on commas inside `[[wikilinks]]`.
- **Link verification (`*`/`+` bullets)** — `_BULLET_RE` matches `[-*+]` bullets like the rest of `src/graph/`, so URLs/assets on star/plus blocks are extracted and verified.
- **Daemon launch reliability** — PID file is published at foreground worker lock acquisition (before heavy bootstrap); bootstrap `SIGINT`/`SIGTERM` handlers and startup failure paths remove stale PID/lock files; Sovereign UI **Start Engine** spawns `plumber start --foreground` and treats a live published PID as success even when the launcher subprocess exits; stale PID files pointing at live non-Plumber processes return `foreign_pid` instead of being overwritten.
- **CI sandbox-read gate** — `scripts/check_graph_read_sandbox.py` allowlists daemon pid/lock sidecar reads via inline `# sandbox-read-ok` markers instead of brittle hardcoded line numbers.

### Changed

- **Docs** — [`docs/resilience-llm-json-triz.md`](docs/resilience-llm-json-triz.md), [`docs/openspec/security-sandbox.md`](docs/openspec/security-sandbox.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), and [`docs/PROJECT_DIARY.md`](docs/PROJECT_DIARY.md) harmonized with the JSON-repair and daemon-launch fixes above.

## [1.9.11] - 2026-06-10

**Sovereign UI reliability — large vault operator fixes**

### Fixed

- **Sovereign UI reliability** — lazy runtime bootstrap (`eager_graph=False`) on settings save, graph-path save, L1 provision, and **Start Engine** so large vaults no longer hit the 10s fetch timeout; `GET /api/config` reads `LOGSEQ_GRAPH_PATH` from `.env` file values; Settings drawer blocks save until config loads, confirms discard on close, and shows API errors (not `engineError`); pre-flight treats `warn` as non-blocking; modal auto-dismisses when checks pass; graph-path pre-flight surfaces post-save verification failures; graph analytics uses 18s server cache, 60s client timeout, and marks telemetry offline on poll failure.

## [1.9.10] - 2026-06-09

**Sovereign UI fast startup — operator command clarity**

### Changed

- **Sovereign UI fast startup** — `matryca plumber status` / `ui` skip eager AST bootstrap in `cli.main()` and use `eager_graph=False` in the UI lifespan so port `8500` and the React shell bind in seconds; graph analytics load on the first dashboard request. **Docs:** `README.md`, `CONTRIBUTING.md`, `docs/ARCHITECTURE.md`, `llms.txt`, and OpenSpec (`runtime-bootstrap`, `agent-dx`, `agent-onboarding`) clarify **`status`/`ui` vs `start`**.
- **Documentation harmonization (v1.9.9)** — `README.md`, `llms.txt` / `.well-known/llms.txt` (§2.4 Security & Sandbox), `SECURITY.md`, `CONTRIBUTING.md`, `SYSTEM_PROMPT.md`, `docs/ARCHITECTURE.md`, and OpenSpec index aligned with v1.9.9 Security & Sandbox code; new [`docs/openspec/security-sandbox.md`](docs/openspec/security-sandbox.md).

## [1.9.9] - 2026-06-09

**Security & Sandbox — v1.9.x perfection track (milestone closure)**

### Security

- **Link verification sandbox** — `_resolve_asset_path` and link-registry `page_relpath` values are validated with `path_sandbox` before any read; traversal refs and tampered registry rows are treated as missing/invalid ([#27](https://github.com/MarcoPorcellato/matryca-plumber/issues/27), [#28](https://github.com/MarcoPorcellato/matryca-plumber/issues/28)).
- **Bounded JSON checkpoints** — graph-local JSON loaders use `read_bounded_json()` with `MATRYCA_JSON_MAX_BYTES` (default 64 MiB) to prevent local memory DoS ([#31](https://github.com/MarcoPorcellato/matryca-plumber/issues/31)).
- **wiki_lint symlink filter** — prefixed page lint skips non-scannable paths via `is_scannable_graph_markdown()` ([#32](https://github.com/MarcoPorcellato/matryca-plumber/issues/32)).
- **LLM debug log hardening** — `MATRYCA_LLM_DEBUG_LOG_PATH` must lie under allowed roots; NDJSON payloads are secret-redacted before append ([#29](https://github.com/MarcoPorcellato/matryca-plumber/issues/29)).
- **UI explicit token default** — `.env.example` templates `MATRYCA_UI_REQUIRE_EXPLICIT_TOKEN=true`; ephemeral-token startup warning cites `/api/config` risk ([#30](https://github.com/MarcoPorcellato/matryca-plumber/issues/30)).
- **Defense-in-depth graph reads** — graph/agent/rag modules migrate to `read_graph_file_text()`; CI `sandbox-read-check` blocks new direct `read_text()` bypasses ([#33](https://github.com/MarcoPorcellato/matryca-plumber/issues/33)).

## [1.9.8] - 2026-06-07

**Documentation harmonization — AX Robustness aligned with code**

### Changed

- **`llms.txt` / `.well-known/llms.txt`** — Bumped to v1.9.8; added §2.3 AX robustness (lenient page titles, `Page Title|block` writes, `warnings` contract), zero-shot mutate example, and anti-patterns for filename hand-crafting.
- **`SYSTEM_PROMPT.md`** — Updated `mutate_graph` / `write_outline` targets, X-Ray pipe form, namespace normalization, and `heading_level` disk contract.
- **`docs/ARCHITECTURE.md`** — New AX robustness component table (`page_input_normalizer`, write target resolver, empty-page writer).
- **`docs/openspec/`** — New [`agent-ax-robustness.md`](docs/openspec/agent-ax-robustness.md); index, `agent-onboarding.md`, and `agent-dx.md` cross-linked.
- **`README.md`** — Current version v1.9.8; agent callout links AX spec.
- **MCP tool docstrings** — `mutate_graph` / `write_outline` documents `Page Title|block` and `warnings` field.

## [1.9.7] - 2026-06-07

**Agent Experience (AX) Robustness & Lenient Resolution**

### Added

- **MCP page-input normalization** — `src/agent/page_input_normalizer.py` leniently resolves agent page titles (`/` ↔ `___`, `.md` / `pages/` stripping, case-insensitive match) at MCP read/mutate/refactor entrypoints without touching `logseq-matryca-parser`.
- **Chaos-hardened AX tests** — `tests/test_agent_experience_robustness.py` stress-tests path traversal rejection, namespace edge cases, and safe fallback writes for hallucinated LLM targets.

### Fixed

- **MCP outline validation** — Automatic type coercion (`int` → `str`) for `heading_level` in `mutate_graph` / `write_outline` payloads; parser echo keys are hoisted from `properties` and stripped before disk write so `heading_level::` never lands in Logseq `.md` files (improves Agent Experience with local LLMs such as Hermes).
- **MCP write resilience** — `write_outline` / `inject_query` with `Page Title|block` targets perform a safe page-bottom append when the block UUID or `[n]` alias is invalid but the page exists; empty or blockless pages append at EOF; warnings are returned in the JSON payload and logged to stderr.
- **MCP input hardening** — Path traversal in page titles is rejected before filesystem lookup; repeated `/` and inline `.md` segments are normalized; integer targets like `0` are coerced safely.

## [1.9.6] - 2026-06-07

### Added

- **Hermes Agent MCP integration** — [`docs/integrations/hermes-agent.md`](docs/integrations/hermes-agent.md) with verified host config, `connect_timeout` vs tool `timeout` guidance, troubleshooting, and `tests/test_hermes_mcp_handshake.py` (stdio `tools/list` within 30 s on a fixture vault).
- **README** — Panoramic Mermaid architecture diagram in the intro (three-surface runtime, shared `graph_dispatch` plane, vault, local LLM); links to [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **README** — Live GitHub star history chart at the bottom via [star-history.com](https://www.star-history.com) SVG API (`<picture>` with light/dark theme).
- **Release notes** — [`docs/releases/v1.9.6-GITHUB.md`](docs/releases/v1.9.6-GITHUB.md) (GitHub Release copy-paste).

### Changed

- **Lazy AST bootstrap for MCP stdio** — `prepare_matryca_runtime(..., eager_graph=False)` in MCP lifespan defers `LogseqGraph.load_directory` until the first graph tool call; daemon/CLI/UI remain eager. Structured stderr telemetry: `AST cache bootstrap started|complete` with `markdown_files`, `duration_s`, `pages_indexed`.
- **PyPI metadata** — Added Python 3.12/3.13 Trove classifiers so `pypi/pyversions` works after the next PyPI publish.
- **Documentation** — `llms.txt`, `.well-known/llms.txt`, ARCHITECTURE, OpenSpec index, and `agent-onboarding.md` aligned with Hermes host config and lazy MCP handshake (v1.9.6).

### Fixed

- **GitHub traffic badges** — README Shields.io endpoints now read badge JSON from the `metrics` branch (`raw.githubusercontent.com/.../metrics/metrics/...`); `metrics-saver` publishes a metrics-only orphan branch via `METRICS_TOKEN` instead of bloating the branch with the full repo tree.
- **README badges** — Python badge reads `requires-python` from `pyproject.toml` (PyPI `pyversions` showed `missing` without Trove classifiers); coverage anchor and test-count badge aligned with current suite (`640+`, `cov-fail-under=70` at `pyproject.toml` L138).
- **L1 provisioning test** — `tests/test_provision_l1.py` isolates from repo `.env` via `reload_plumber_dotenv` noop so local developer vault paths do not leak into CI/local runs.

## [1.9.5] - 2026-06-05

### Added

- **LLM OS agent contract** — `SYSTEM_PROMPT.md` § "LLM OS" documents two-tier Gardener vs Cognitive Agent architecture, Master Index **Soft Gate** (Local Daemon / Blind Search / Cloud Indexing), and Safe-Sync rules; `llms.txt` §6 points external hosts to the full contract.
- **`read_graph_data` / `bootstrap_status`** — Phase 1 semaphore for MCP and CLI (`matryca --json read bootstrap_status`) exposing `bootstrap_complete`, `soft_gate_active`, harvest progress, and catalog health (`src/graph/bootstrap_status.py`).
- **OpenSpec** — [`docs/openspec/llm-os-instructions.md`](docs/openspec/llm-os-instructions.md) (maintainer single-source spec + v2.0 SQLite migration trigger).
- **L1 starter** — `matryca-l1/llm-os-rules.md` seeded on L1 provision alongside `session-rules.md`.
- **Release notes** — [`docs/releases/v1.9.5-GITHUB.md`](docs/releases/v1.9.5-GITHUB.md) (GitHub Release copy-paste).

### Changed

- **MCP docstrings** — `read_graph_data` and `search_graph` include Soft Gate prerequisite text for Tier-2 agents.
- **Documentation** — README, ARCHITECTURE, PROJECT_DIARY, OpenSpec index, `agent-dx.md`, and `agent-onboarding.md` aligned with the LLM OS contract and `bootstrap_status` read target; `llms.txt` / `.well-known/llms.txt` bumped to v1.9.5.
- **ARCHITECTURE diagrams** — Expanded Mermaid coverage: three-surface runtime, Phase 1→2 state machine, Safe-Sync read/write paths, LLM OS Soft Gate + `bootstrap_status` sequence, `plumber_entry` routing, atomic `ingest_document` pipeline, and richer agent/MCP/CLI dispatch map.

## [1.9.4] - 2026-06-05

### Changed

- **Journey Log** — Daemon duty cycles now upsert a **single cumulative** `- 🤖 Matryca Activity` bullet in today's journal (incrementing daily totals) instead of appending a new `##` section every cycle; idle cycles with no activity skip the write; legacy duplicate sections on today's file are removed on first upsert (`src/agent/journey_log.py`, `src/graph/journal_task_scan.py`).
- **Documentation** — README, ARCHITECTURE, PROJECT_DIARY, OpenSpec [`agent-dx.md`](docs/openspec/agent-dx.md) §4, and `llms.txt` aligned with the consolidated Journey Log contract.

## [1.9.3] - 2026-06-05

### Added

- **Live telemetry (Sovereign UI)** — Cooperative **5-second** checkpoint heartbeat during long LLM work and idle duty-cycle waits; Phase 1 control-room pills flush every `MATRYCA_BOOTSTRAP_PILL_CHECKPOINT_EVERY` pages (default **5**); `GET /api/state` exposes **`daemon_pid`** for background daemon discovery.
- **Env** — `MATRYCA_TELEMETRY_HEARTBEAT_SECONDS`, `MATRYCA_BOOTSTRAP_PILL_CHECKPOINT_EVERY` (documented in [`.env.example`](.env.example)).
- **OpenSpec** — [`docs/openspec/live-telemetry-ui.md`](docs/openspec/live-telemetry-ui.md) (pull-based UI telemetry contract).

### Changed

- **Real-time UI** — Frontend polls `/api/state` on a **5s** cycle; token counters merge live ops-log totals on the API (same policy as the TUI) so counters move during inference, not only on engine stop.
- **Auto-unfreeze** — Sovereign UI detects a live Plumber PID (`daemon_pid` or `running`/`idle` status) and resumes state polling even when started from `matryca plumber start` in another terminal; full logs/analytics still require **Start Engine**.

### Fixed

- **Thread-safe daemon checkpoints** — Telemetry persistence uses `threading.Lock` plus immutable `DaemonState` JSON snapshots so heartbeat threads never race the main LLM loop during `index_page()`.
- **Stuck progress bar & pills** — Progress, bootstrap pills, and Phase 2 file pills reach disk on heartbeat and per-file checkpoints instead of appearing only after **Stop Engine**.

## [1.9.2] - 2026-06-05

### Added

- **Agent onboarding (`llms.txt`)** — `.well-known/llms.txt` standard for autonomous agents (Cursor, Claude Code, Windsurf, Hermes): zero-shot `uvx matryca-plumber` examples, `LOGSEQ_GRAPH_PATH` (no `--graph`), verified `--json read` / `context load` / `plumber audit`, FastMCP stdio (`MATRYCA_MCP_ENABLED`), and anti-patterns to avoid local CLI hallucinations; root `llms.txt` mirror; README agent hook updated.

### Changed

- **Documentation (v1.9.2)** — Aligned README, ARCHITECTURE, PROJECT_DIARY, CONTRIBUTING, SECURITY, SYSTEM_PROMPT, and OpenSpec index with `llms.txt` agent onboarding; added [`docs/openspec/agent-onboarding.md`](docs/openspec/agent-onboarding.md); RELEASE_PROCESS/BRANDING cross-links; test count badges updated to 610+.
- **Dependabot lockfile sync** — `.github/workflows/dependabot-uv-fix.yml` runs `uv lock` on Dependabot PRs and pushes `uv.lock` fixes so CI stays green.
- **README** — Restructured agent/web-scraper entry to prefer PyPI `uvx matryca-plumber` over `git clone`.
- **Dependencies** — Routine bumps: `openai`, `rich`, `packaging`, `mypy`, `pytest-cov` (Dependabot).

### Security

- **Transitive `aiohttp`** — `uv.lock` pins `aiohttp` ≥3.14.0 to remediate upstream CVEs pulled via the dependency tree (Dependabot #5, #6).
- **CLI stdout / CodeQL** — Cleared clear-text-logging false positives: transport layer documents intentional `sys.stdout` use; machine output stays secret-sanitized via `redact_secrets_in_text` and targeted suppressions (`safe_str` helper).

## [1.9.1] - 2026-06-01

### Changed

- **Link verification** — Ruff formatting and minor readability in `src/graph/link_verification.py` and `src/semantic/store.py`; registry batch tests use consolidated mock patches (`tests/test_link_verification.py`).

## [1.9.0] - 2026-06-01

### Added

- **Structural link verification (#15)** — Passive extract of `http(s)://` URLs and local `assets/` paths into `.matryca_link_registry.json`; async HTTP HEAD + filesystem checks on the daemon duty cycle; OCC-safe `dead-link::` / `missing-asset::` block properties after repeated failures (`src/graph/link_verification.py`).
- **Agent-centric DX (#16)** — Global CLI `--json` for machine-readable stdout; `matryca context load` semantic macro; `read subtree` for focused block/header extracts; Journey Log appends `## 🤖 Matryca Activity` to today's journal after each duty cycle (`src/cli/__init__.py`, `src/agent/journey_log.py`, `src/agent/context_load.py`).
- **Documentation (v1.9)** — OpenSpec [`docs/openspec/link-verification.md`](docs/openspec/link-verification.md) and [`docs/openspec/agent-dx.md`](docs/openspec/agent-dx.md); ARCHITECTURE/README/SYSTEM_PROMPT/PROJECT_DIARY aligned with mermaid diagrams for link hygiene and agent DX.
- **Dual embedding strategy (Phase 3)** — Applicability synthesis + dual vectors per block (`vec_content`, `vec_applicability`) in `.matryca_semantic_cache/block_vectors.json`; hybrid cosine retrieval via `search_graph` / `method=semantic`; daemon indexing gated by `MATRYCA_DUAL_EMBEDDING_ENABLED` (`src/semantic/`, `docs/openspec/dual-embedding.md`).
- **Atomic document ingestion (Phase 2)** — **`ingest_document`** MCP tool parses external markdown via OS temp files (never under `pages/`), stamps fresh block UUIDs, appends to daily `Ingest/YYYY-MM-DD` or `MATRYCA_INGEST_PAGE`, and updates `LOG` / `GLOSSARY` ledgers with OCC-safe writes (`src/agent/ingestion.py`, `docs/openspec/ingest.md`).
- **Telos & Identity layer** — In-graph persona on `matryca/config` or `matryca-config` (`- # Telos`, `- # AI Constraints`); reactive refresh via AST cache + file watcher; LLM system-prompt injection; MCP identity footer; **`store_fact`** MCP tool appends durable preferences under AI Constraints on `pages/matryca-config.md` (`src/daemon/config_layer.py`, `src/agent/memory_tools.py`, `docs/openspec/identity-config.md`).
- **Reactive daemon file watching** — `watchdog` observer on `pages/` and `journals/` with debounced change detection (`MATRYCA_WATCH_DEBOUNCE_MS`) wakes the maintenance duty cycle instead of waiting only on poll interval (`src/daemon/file_watcher.py`).
- **In-memory AST cache** — `LogseqGraph` bootstrap and per-file `invalidate_and_reload_page` deltas for MCP/daemon reads (`src/daemon/ast_cache.py`).
- **Surgical robot git commits** — Post-write GitPython commits stage only the modified `.md` file(s) with `robot(matryca): AI auto-update - …` messages; on by default when the graph root is a git repo (`MATRYCA_GIT_ROBOT_COMMIT`, `src/daemon/git_audit.py`).
- **Sovereign UI settings** — Infrastructure drawer exposes `LLM_API_KEY` as **API Token** (password field); persisted to `.env` on save. Required only for cloud OpenAI-compatible endpoints.

### Fixed

- **Journey log pending leak** — After appending `## 🤖 Matryca Activity` to today's journal, the daemon records `journals/YYYY_MM_DD.md` in file state so `list_pending_files` does not re-queue it on the next cycle (`src/agent/maintenance_daemon.py`).
- **Link verification hygiene** — Re-check flagged registry entries; GET fallback when HEAD is inconclusive; merge-safe registry persistence; prune removed page links; clear on-graph `dead-link::` / `missing-asset::` on recovery; journey log splits URL vs asset flag counts (`src/graph/link_verification.py`, `src/agent/maintenance_daemon.py`).
- **Dual embedding durability** — `block_vectors.json` uses cross-process flock + atomic write, survives `clear_semantic_cache`, prunes stale block UUIDs per page, validates embedding dimensions, caps search scan via `MATRYCA_SEMANTIC_SEARCH_MAX_CANDIDATES` (`src/semantic/`).
- **`context load` subtree** — Subtree reads run in a worker thread; invalid `Page|uuid` queries return structured errors instead of raising (`src/agent/context_load.py`).
- **Second-pass hygiene** — Link recovery waits for successful on-graph property clear; block-vector cache reloads when `block_vectors.json` mtime changes; indexer prunes vectors for empty/missing AST pages; metrics workflow uses strict JSON parse and timezone-aware dates (`.github/workflows/metrics-saver.yml`).
- **Third-pass hardening** — Idempotent link flag when hygiene property already exists; bounded GET fallback (404→GET); no strike inflation on already-flagged rows; registry purge when page file deleted; AST-miss indexing skips prune; vector save under instance lock; semantic search cap prefers newest blocks (`src/graph/link_verification.py`, `src/semantic/`).
- **Fourth-pass hardening** — Indexer keeps vectors on transient embed failures; link registry purge on watcher `deleted`; canonical AST page keys for `block_vectors.json`; lexical pre-filter before semantic search cap; bounded GET with range + explicit close; empty-page semantic apply records `skipped` (`src/semantic/`, `src/agent/maintenance_daemon.py`).

### Changed

- **Documentation** — OpenSpec, `SYSTEM_PROMPT.md`, `README.md`, `ARCHITECTURE.md`, `PROJECT_DIARY.md`, and roadmaps aligned for seven MCP tools (`ingest_document` + `store_fact`).
- **Git audit trail** — Retired pre-write `MATRYCA_GIT_SNAPSHOT_ON_WRITE` / `git add -A` snapshots; robot commits run after successful atomic writes via post-write hooks.

### Removed

- **`src/agent/git_snapshot.py`** — Replaced by `src/daemon/git_audit.py` post-write commits.

### Security

- **CLI stdout sanitization** — Machine output masks OpenAI (`sk-`), Anthropic (`sk-ant-`), Bearer, and Logseq credential properties in-place via `redact_secrets_in_text` instead of replacing entire payloads; CodeQL `py/clear-text-logging-sensitive-data` suppressions document stdout as the intentional CLI channel (`src/cli/__init__.py`).

## [1.8.5] - 2026-05-29

### Changed

- **`.env.example`** — Every tunable key documents **Default (code)** vs **Template** values; fixed `MATRYCA_PLUMBER_COMPRESSION_TRIGGER_TOKENS` to `100000`; added `MATRYCA_PLUMBER_NICE_LEVEL`, `MATRYCA_PLUMBER_IONICE_IDLE`, LLM/service-manager notes; `MATRYCA_LLM_PROMPT_CACHE_MODE` marked reserved. CI: `tests/test_env_example_coverage.py`.
- **Cursor rule `07-env-example.mdc`** — Agents must update `.env.example` when env vars change; file split into **Operator essentials** vs **Advanced / high impact** sections.

### Fixed

- **v1.8 audit (round 4)** — `generate_graph_insights` is stateless so ontology reports do not pollute Ermes history; context-compression summaries are prose-sanitized before persistence; semantic-index block catalogs cap at 8k chars; Phase 2 LLM inference no longer holds `page_rmw_lock` (write-only lock in `apply_semantic_page_result`); `id::` lines are excluded from property-line hygiene so Logseq block UUIDs are never edited as properties.
- **Gemma JSON degeneration** — Structured LLM completions cap at `MATRYCA_LLM_MAX_COMPLETION_TOKENS` (default 2048); `json_repair` uses balanced-brace extraction (not greedy `{.*}`), strips post-`}` `\n` token loops, and normalizes Gemma `\n  \"key` leakage before indexing Logseq pages.
- **LLM resilience audit** — Context compression now uses `MATRYCA_LLM_MAX_COMPRESSION_TOKENS`; prose/markdown completions sanitized; Ermes history turns cleaned before append; balanced `[` `]` extraction; collapse of `\t`/`\"` repetition loops; debug NDJSON gated behind `MATRYCA_LLM_DEBUG_JSON`.
- **LLM resilience (round 2)** — Unbalanced/truncated JSON recovery; MCP `parse_json_object` uses `loads_repaired_json`; Path B correction errors stripped of degeneration; cluster focus capped via `MATRYCA_CLUSTER_FOCUS_MAX_CHARS`.
- **Semantic cache hygiene** — `validate_cached_model` evicts schema-invalid or oversize `.matryca_semantic_cache` entries instead of replaying poisoned LLM JSON into the graph pipeline.

### Added

- **Docs** — [`docs/resilience-llm-json-triz.md`](docs/resilience-llm-json-triz.md): TRIZ / resilience-engineering narrative for local LLM JSON (Gemma tail of death, defense-in-depth layers, verification).

## [1.8.4] - 2026-05-29

### Changed

- **README** — Expanded professional badge block at the top (PyPI, GitHub Release, CI quality gates, platform, MCP, Logseq OG, security, contributing, code of conduct).

### Fixed

- **CI** — Pin `astral-sh/setup-uv` to immutable `v8.1.0` (major tag `@v8` was removed in setup-uv v8.0.0).

## [1.8.3] - 2026-05-29

### Fixed

- **CI** — `ruff format` on `maintenance_daemon.py`; GitHub Actions upgraded to Node 24–compatible action majors (`checkout@v6`, `setup-node@v6`, `setup-uv@v8`).

## [1.8.2] - 2026-05-28

### Changed

- **`logseq-matryca-parser`** — minimum dependency raised to **1.1.1** (latest on PyPI; was `>=0.3.3`).

### Fixed

- **Cognitive KV-cache alignment** — `run_cognitive_lint_pipeline` rebuilds `PagePromptSession` after on-disk mutations so semantic index LLM calls no longer use a stale stable prefix.
- **Master catalog load safety** — transient `OSError` no longer caches an empty catalog that could overwrite `master_catalog.json`; corrupt JSON is quarantined or restored from `.bak`; `save()` is blocked until a successful load.
- **Phase 2 page locking** — daemon holds `page_rmw_lock` through cognitive lint, LLM inference, and apply (replacing probe-only locking); in-process lock is re-entrant so nested module writes do not deadlock.
- **Bootstrap failure state** — `bootstrap_failed` persisted in daemon checkpoint; Phase 2 LLM cycles are skipped until Phase 1 succeeds.
- **LLM transport retries** — exponential backoff on transient HTTP errors (`MATRYCA_LLM_TRANSPORT_RETRIES`, default 3).
- **CPU affinity parsing** — invalid `MATRYCA_PLUMBER_CPU_AFFINITY` tokens are logged and skipped instead of crashing startup.
- **`nice_applied` telemetry** — set only when `os.nice` succeeds.

### Security

- **UI token hardening** — startup warning when `MATRYCA_UI_TOKEN` is unset; optional `MATRYCA_UI_REQUIRE_EXPLICIT_TOKEN` refuses UI without an explicit token; `SECURITY.md` / `.env.example` document MCP trust boundary and loopback session risk.

## [1.8.1] - 2026-05-28

### Fixed

- **CI formatting** — `ruff format` on `page_prompt_session.py`, `process_priority.py`, and `master_catalog.py` so `make ci` passes on `main`.

## [1.8.0] - 2026-05-28

### Added

- **v1.8 edge software plan** — [`docs/v1.8-SOFTWARE-EDGE-PLAN.md`](docs/v1.8-SOFTWARE-EDGE-PLAN.md): CPU sandbox, frozen KV prefix, adaptive structured output, mmap reads.
- **Adaptive LLM client** — [`src/agent/llm_client.py`](src/agent/llm_client.py): capability probe, logits JSON-schema fast path, 3-try validation self-correction on legacy servers, `StructuredOutputExhaustedError`.
- **Frozen prompt prefix** — `FrozenPromptPrefix` + SHA-256 verify before LLM calls; `kv_prefix_hash` in ops JSONL.
- **CPU sandbox** — `MATRYCA_CPU_SANDBOX`, optional `MATRYCA_PLUMBER_CPU_AFFINITY`; `psutil` via `[edge]` extra.
- **Mmap graph reads** — [`src/graph/markdown_io.py`](src/graph/markdown_io.py) for Phase 1 bootstrap regex path (`MATRYCA_GRAPH_READ_MMAP`).
- **v1.8 edge computing documentation** — [`docs/v1.8-OPTIMIZATION-PLAN.md`](docs/v1.8-OPTIMIZATION-PLAN.md), [`docs/openspec/llm-performance.md`](docs/openspec/llm-performance.md), ARCHITECTURE / PROJECT_DIARY / README updates.
- **PagePromptSession** — stable per-page LLM prefix reused across cognitive tasks; alias map in capped user block (`MATRYCA_ALIAS_PROMPT_MAX_CHARS`), not system prompt.
- **Stable semantic system prompt** — `semantic_lint_prompts.py` for KV-friendly compiler rules shared by index + cognitive pipeline.
- **Backlink index** — persisted `.matryca_semantic_cache/backlink_counts.json` replaces full-graph rescans during bootstrap.
- **Memory budget** — `release_phase1_memory()`, RSS snapshots (`MATRYCA_RAM_BUDGET_MB`), semantic cache in-process LRU.
- **Cooperative yield** — `yield_host()` during bootstrap; env-tunable intervals and I/O batch pauses.
- **Synthetic graph script** — `scripts/gen_synthetic_graph.py`; slow tests via `make perf` (`pytest -m slow`).

### Changed

- **Documentation** — README, ARCHITECTURE, PROJECT_DIARY, openspec, and v1.8 plans aligned to **1.8.0**; `.env.example` marks legacy `MATRYCA_LM_INSTRUCTOR_*` vars as deprecated (probe-driven `llm_client` Path A/B).
- **Bootstrap harvest** — `build_cache_aligned_prompt` for `harvest_page_summary` and MapReduce reduce; `stateless=True` on per-page LLM paths.
- **BM25 corpus** — postings-lite `doc_term_freqs` (lower RAM); `MATRYCA_BM25_MODE=resident|ondemand`; `release_bm25_corpus()` on Phase 1 teardown.
- **Semantic cache purge** — TTL sweep skips `master_catalog.json`, `backlink_counts.json`, and `semantic_clusters.json`.
- **Daemon** — post-bootstrap `release_phase1_memory()`, cluster precompute after Phase 1, `apply_cpu_sandbox()` / `apply_plumber_priority`, LLM `probe_backend()` at foreground start, `MATRYCA_BOOTSTRAP_CHECKPOINT_EVERY`.
- **Structured output** — `InstructorLLMClient` moved to `llm_client.py`; instructor mode carousel replaced by probe-driven Path A/B.

### Fixed

- **Semantic cache TTL** — no longer deletes the master catalog when purging expired inference cache files.

## [1.7.5] - 2026-05-27

### Added

- **Concurrency preflight** — `probe_concurrency_capability()` and a Sovereign UI checklist row for cross-process `flock` vs in-process-only mode; daemon logs the active contract at startup.
- **`outline_models.py`** — shared `OutlineNode` validation for MCP and `graph_dispatch` (breaks circular import).
- **Tests** — `json_flock`, semantic cache router, page lock probe, bounded JSON ints, LAN UI token policy, in-root symlink sandbox cases.

### Changed

- **Lock-before-LLM** — daemon probes `page_rmw_lock` before paid inference; `lock_backoff` ledger status with exponential retry instead of infinite re-inference.
- **Page lock registry** — refuses growth past 4096 entries (`PageLockUnavailableError`).
- **Semantic cache** — disk read/write wrapped in `cross_process_json_flock`.
- **Path sandbox** — symlinks allowed when resolved target stays under the graph root; `read_graph_file_text` defaults to strict UTF-8.
- **Graph markdown I/O** — `markdown_blocks` reads/writes use strict UTF-8 for vault content.
- **Sovereign UI API** — blocking routes offloaded with `asyncio.to_thread`; daemon start/stop no longer block the event loop; `MATRYCA_UI_ALLOW_LAN` requires an explicit `MATRYCA_UI_TOKEN`.
- **CI** — single `ci.yml` workflow with `make ci` (`ruff format --check` without mutating the tree); Ruff `ASYNC`/`S`/`PERF`/`RUF`; pytest coverage gate (70% on `src`).

### Fixed

- **`graph_dispatch`** — safe integer parsing for JSON tool options (no bare `ValueError` escapes).
- **Phase 2 progress bar (Sovereign UI)** — vault-wide and per-cluster progress now share one resolver with the TUI and daemon checkpoints (`progress_*` on `GET /api/state`); persisted `phase2_cognitive_*` counters and in-flight cluster file subtitles so the bar no longer stays at 0% while the engine works.

## [1.7.0] - 2026-05-27

### Added

- **Pre-flight onboarding (graph + L1)** — Sovereign UI checklist step 2 saves the Logseq test vault path inline; step 3 **Create matryca-l1 folder** calls `POST /api/provision-l1` to provision sibling `matryca-l1/` (README + `session-rules.md`, wiki `memory_path` sync). Template `MATRYCA_L1_PATH` values from `.env.example` are ignored and cleared on provision.
- **Auto `.env` provisioning** — `ensure_repo_dotenv_from_example()` copies `.env.example` → `.env` on first startup (CLI, UI lifespan, `reload_plumber_dotenv`) with a clear Loguru info line.
- **Pre-flight API & wizard** — `GET /api/preflight` validates graph path, L1 memory, and local LLM `/v1/models`; Sovereign UI modal blocks **Start Engine** until all checks pass. Step 3 includes Matryca.ai mission copy, Qwen 3.5 (4B / 1.7B Instruct) sizing, Ministral 3 (3B), and MoE hardware guidance.
- **Branding guide** — [`docs/BRANDING.md`](docs/BRANDING.md): product name **Matryca Plumber** (not “Matryca” alone), Matryca.ai attribution; README, CONTRIBUTING, and pre-flight UI aligned.
- **Runtime bootstrap** (`src/utils/runtime_bootstrap.py`) — `prepare_matryca_runtime()` provisions log directories, sibling `matryca-l1/`, `.matryca_semantic_cache/`, `templates/`, and seeds `matryca-wiki.yml` before harvest or MCP lifecycles (daemon, CLI, Sovereign UI, MCP stdio). Spec: [`docs/openspec/runtime-bootstrap.md`](docs/openspec/runtime-bootstrap.md).
- **L1 directory provisioning** — `ensure_matryca_l1_dir()` creates `<parent-of-vault>/matryca-l1/` with operator docs (`README.md`, not loaded into LLM context) and starter `session-rules.md` when no other content `*.md` exists; override via `MATRYCA_L1_PATH` or `memory_path` in wiki YAML.
- **CI test workflow** (`.github/workflows/test.yml`) — Pytest, Ruff, and Mypy on `main` and pull requests (with Sovereign UI frontend build).
- **Phase 1 catalog pills** — bootstrap harvest persists `bootstrap_recent` (per-page harvest status) so the control room shows live indexing pills during cataloging, not only Phase 2 checkpoints.
- **Page Summaries metric** — `GET /api/graph-analytics` exposes `page_summaries` (master catalog + session ledger); Sovereign UI **Plumber Agent Cognition** panel shows a fourth tile.

### Changed

- **Pre-flight & docs** — Sovereign UI wizard and README recommend only **Gemma 4-E4b Instruct** (`gemma-4-e4b-it`); removed Qwen/Ministral model lists; note on testing additional models for CPU-only 16 GB RAM. `.env.example` default updated to match.
- **README** — documents Sovereign UI pre-flight checklist (operator steps, live checks, `status` vs `start`, `uvx` zero-install), Marco Porcellato · Matryca.ai attribution, and links to `docs/BRANDING.md`.
- **Loguru bootstrap** — `configure_loguru()` delegates log parent-dir creation to the same runtime bootstrap helper as ops JSONL sinks.
- **`.env.example`** — `MATRYCA_L1_PATH` left commented (sibling `matryca-l1/` via pre-flight); documents log path overrides and runtime layout pointers.

### Fixed

- **Phase 1 catalog pills (empty state)** — pills no longer read only `state.files` during Phase 1 when the daemon has not yet started Phase 2 file checkpoints.
- **Phase 1 thermal delay** — bootstrap pauses reload `MATRYCA_THERMAL_DELAY_BOOTSTRAP` from `.env` after every catalog LLM turn (Settings Drawer value is honored); cool-down sleeps wake promptly on Stop.
- **Phase 1 cooperative stop** — bootstrap harvest checks shutdown between pages and during map-reduce chunks instead of running the full vault after Stop.
- **Sovereign UI Stop** — `POST /api/daemon/stop` is exempt from UI rate limiting; the 1s poll loop no longer hammers `/api/config`, avoiding 429 responses that blocked stop requests.
- **Pre-flight graph save** — `POST /api/config/graph-path` (and ``PATCH``) updates only ``LOGSEQ_GRAPH_PATH``; API errors surface in the UI; verified graph clears stale save errors.
- **Sovereign UI start gate** — `GET /api/state` reports `stopped` when no live Plumber PID is present, so opening `status` alone does not imply the engine is running or disable **Start Engine** on a stale `idle` checkpoint.
- **Sovereign UI polling** — `GET /api/state` returns only the daemon checkpoint (no full-graph scan); topology telemetry moves to async `GET /api/graph-analytics` via `asyncio.to_thread`, so the 1s poll loop no longer blocks the FastAPI event loop.
- **Phase 1 progress** — bootstrap harvest persists `bootstrap_scanned` / `bootstrap_total` every 50 pages; the control-room progress bar advances during cataloging instead of staying at 0%.
- **CLI logging** — reject or redact operator payloads that would log secrets in clear text (`secret_violations_in_text` on CLI paths).

## [1.6.1] - 2026-05-25

No user-facing changes (version alignment with PyPI / lockfile).

## [1.6.0] - 2026-05-25

### Added

- **Shared LLM SSRF policy** (`src/utils/llm_url_policy.py`) — `validate_llm_proxy_url()` guards Sovereign UI model discovery, `.env` persistence, and daemon `InstructorLLMClient` outbound calls (metadata IPs, non-HTTP schemes, hostile DNS).
- **Graph path allowlist** — `validate_logseq_graph_path_for_config()` restricts `LOGSEQ_GRAPH_PATH` updates from the Settings UI to home, repo, temp, current graph, and optional `MATRYCA_ALLOWED_GRAPH_ROOTS`.
- **Split UI rate limits** — `MATRYCA_UI_RATE_LIMIT_UNAUTH_PER_MINUTE` (default 30) for anonymous `/api/*` traffic; authenticated budget remains `MATRYCA_UI_RATE_LIMIT_PER_MINUTE` (default 120). `/api/health` and loopback-only `/api/auth/session` are exempt.
- **`MATRYCA_MCP_ENABLED`** — FastMCP stdio is **off by default**; bare `matryca-plumber` exits with guidance until the flag is set (Claude Desktop / Cursor hosts).

### Changed

- **MCP tool errors** — `mcp_tool_guard` returns sanitized messages (no raw filesystem paths) unless `MATRYCA_DEBUG=true`.
- **Sovereign UI default port** — aligned dev API base and Uvicorn default to **8500** (was 8000 in some paths).
- **Sovereign UI frontend** — rebuilt production bundle shipped in the PyPI wheel.

## [1.5.17] - 2026-05-24

### Changed

- **Security modules** — consolidated regex policies and secret-redaction helpers for stricter typing and reuse across CLI, UI, and daemon surfaces.

## [1.5.16] - 2026-05-24

### Changed

- **`uv.lock`** — synced for CI reproducibility (no application logic changes).

## [1.5.15] - 2026-05-24

### Fixed

- **MCP log bridge** — reset/re-register Loguru MCP telemetry sink after `logger.remove()` (fixes flaky `test_mcp_telemetry` under full pytest collection).
- **Sovereign UI daemon start** — treat successful detached launcher exit (code 0) as success when a live PID is published.
- **Optimistic concurrency** — capture OCC baseline before page reads; re-baseline after cognitive lint self-writes; re-check mtime immediately before atomic commit.
- **`plumber_entry`** — lazy-import MCP entrypoint so CLI routing does not load FastMCP at import time.
- **Page lock registry** — LRU eviction of unlocked entries instead of clearing the entire registry at 4096 entries.
- **`.env` persistence** — atomic writes from the Sovereign UI settings drawer.
- **UI auth session** — restrict `/api/auth/session` to loopback clients unless `MATRYCA_UI_ALLOW_LAN=1`; refuse `0.0.0.0` bind without that flag.
- **Daemon PID handling** — return `foreign_pid` when a live non-plumber process holds the PID file; tighten `is_plumber_process` heuristics.
- **Frontend auth** — validate session tokens, fail fast on bootstrap errors, default production API base to `window.location.origin`, polyfill `AbortSignal.any`.

## [1.5.14] - 2026-05-24

### Changed

- **MCP telemetry** — clearer context management in structured MCP log events.

## [1.5.13] - 2026-05-24

### Fixed

- **MCP Loguru sink** — thread-safe `enqueue` pickling for telemetry under pytest and multi-threaded hosts.

## [1.5.12] - 2026-05-24

### Added

- **`matryca-plumber` console router** — route shorthand CLI invocations (`status`, `start`, …) to `matryca plumber` while preserving MCP stdio as the default.

## [1.4.1] - 2026-05-20

### Added

- **`search_graph` / `method=resolve_entity`** — vault-wide alias index resolution via `cached_build_alias_index` (canonical page, collisions, `safe_to_create_new_page`).
- **X-Ray alias support in `read_graph_data` / `block_ast`** — `Page Title|[n]` resolves through `.matryca_xray_state.json` before disk lookup.

### Changed

- **`mutate_graph` / `write_outline`** success responses now include `"ok": true` for a uniform JSON contract.
- **Routing hints** for entity outlines point agents to `search_graph` / `resolve_entity` instead of a removed standalone tool.
- **`.env.example`** — removed obsolete `LOGSEQ_API_*` variables (headless-only since v1.4.0).

### Removed

- **`src/bridge/`** — empty legacy package left after the HTTP client purge.

## [1.4.0] - 2026-05-19

### Added

- **FastMCP integration** — MCP server (`FastMCP`) with stdio transport, lifespan wiring, and five mega-tools (`src/main.py`).
- **Makefile developer experience** — targets for install (`uv`), format, lint, typecheck, test, aggregate `check`, and clean (`Makefile`).
- **GitHub Actions CI** — workflow running Ruff, Mypy, and Pytest on push and pull request to `main` (`.github/workflows/ci.yml`).
- **Pydantic data validation** — hierarchical `OutlineNode` models and validated tool payloads (`src/agent/mcp_server.py`).
- **Apache License 2.0** — project licensing as declared in `LICENSE` and `pyproject.toml`.

### Removed

- **Logseq HTTP JSON-RPC client** — `httpx` / `LogseqClient` / `src/bridge/logseq_client.py` (100% headless disk writes).
