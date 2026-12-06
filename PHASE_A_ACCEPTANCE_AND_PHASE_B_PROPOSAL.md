# Decision proposal — Phase A acceptance and bounded Phase B

Status: **proposal only; no approval or implementation**. Phase A remains
`validating` and [PR #693](https://github.com/MarcoPorcellato/matryca-plumber/pull/693)
remains a draft. Accepting one decision below does not imply the other.

## Decision 1 — Accept Phase A for the exact experimental slice

**Recommendation: GO within the recorded scope.** Accept the unchanged signed
harness `6c4c08df97ced7f776c098d9a52a17c9ad15e872`, tree
`50b1f46756c63d1609d7bb3e6a94c44e9f691518`, and the evidence bound by manifest
SHA-256 `b61083698bbe547a63a6570a164981b60ba9301aedc0b4186c38256d58f6036f`. The [runtime addendum](review-public/PHASE_A_R3_RUNTIME_ADDENDUM.md)
records four successes with no retries, matching text and structured
responses, expected response hashes, kernel-enforced read-only graph,
separate application denials and verified cleanup. The
[independent runtime review](RUNTIME_INDEPENDENT_REVIEW.md) is
`PASS_WITH_NOTES`. The earlier code review is a separate
`PASS_WITH_NOTES`; its nonblocking renderer unit-test caveat remains open.

The acceptance is restricted to the disposable Linux arm64 environment and
the fixed synthetic fixture; Hermes v0.22.1 at
`297552a9d646119871391d202509822cd86330df`; and two separate producer cohorts:
the original PyPI wheel Plumber 2.0.0 (SHA-256
`d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653`)
and planning source `6ed2965694e09c0479fdabc7194e4157e0f493d4`. R3 proves
the typed MCP and Hermes read responses for the selected operations, plus
direct-client lint and application denials; it is not raw JSON-RPC lexical,
macOS/Windows, broad version-range or general compatibility evidence.
Previous blocked attempts remain blocked. Prior Shadow evidence remains
limited to its separate scope, including metadata-based freshness, not
verification of current canonical bytes.

## Decision 2 — After explicit A acceptance, authorize B0–B3 only

**Recommendation:** begin the declarative plugin path described in the
Phase B architecture study. Use Portable Agent Plugins v1
([Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins#portable-agent-plugins-v1-packages)).
Start with the exact accepted Hermes and the original stable wheel cohort;
keep the planning-source cohort separately documented. The primary evidence
for B must be generated on the exact selected host and plugin revision.

- **B0 — Freeze scope:** fix package location, expected paths, producer
  executable origin and hash, synthetic fixture, no-network boundary,
  profile collision policy and independent review gate. Block on
  unknown or broadened tool exposure.
- **B1 — Static package:** add only the manifest, namespaced skill,
  separate example of a native profile-owned stdio configuration, and
  operator/rollback documentation. No bundled auto-starting MCP entry,
  Python hook, dependency install, Hermes Core or Plumber runtime change.
- **B2 — Disposable lifecycle proof:** verify install in a disabled state;
  enable the package with zero automatic connection; then test a separate
  native profile opt-in with a pinned executable and just
  `read_graph_data` and `search_graph`. Disable resources and prompts.
  Retain Plumber's independent read-only policy and prove graph, cache and
  profile separation, replica identity, deny controls and process cleanup.
  Test collision or config drift, absence/unapproved origin, disable and
  rollback. For rollback, disable the native MCP entry first, prove the
  owned process exited and tools disappeared, then remove the disposable
  plugin only within its explicit test scope. The skill is not enforcement.
- **B3 — Review:** independently review the exact package candidate and
  sanitized positive/negative receipts. Stop before merge, release,
  distribution, real graph access or operational installation.

No live graph, write authority, new retrieval or indexing engine, real
Hermes installation, Ermete/Efesto changes, MemoryProvider/Phase C, Trama
admission, merge or release follows from either decision. Leave raw
containers and originals private. Any broader use needs its own decision.
