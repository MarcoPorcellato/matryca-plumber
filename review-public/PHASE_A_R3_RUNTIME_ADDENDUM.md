# Phase A — R3 runtime evidence addendum

Date: 2026-12-06. Control status: **validating**. This addendum is separate from the signed candidate and does not change it. It supersedes the earlier 0/4 disposition only for the newly authorized campaign; the four blocked attempts remain genuine historical evidence.

Candidate: [PR #693](https://github.com/MarcoPorcellato/matryca-plumber/pull/693), commit [6c4c08df97ced7f776c098d9a52a17c9ad15e872](https://github.com/MarcoPorcellato/matryca-plumber/commit/6c4c08df97ced7f776c098d9a52a17c9ad15e872), tree `50b1f46756c63d1609d7bb3e6a94c44e9f691518`. [Frozen baseline dossier](https://github.com/MarcoPorcellato/matryca-plumber/blob/6c4c08df97ced7f776c098d9a52a17c9ad15e872/docs/integrations/hermes-phase-a-resolution.md). GitHub verified the signature and the hosted check snapshot belongs to that same HEAD. The local checkout and probe mount remained at the same candidate.

## New runtime results

| Producer and client | Attempt and disposition |
|---|---|
| Original PyPI wheel 2.0.0, direct MCP | [ro-009](readonly-v3-stable-direct.json): completed; exact block, regex and one unresolved lint finding; five `graph_read_only` application denials |
| Original PyPI wheel 2.0.0, pinned real Hermes | [ro-010](readonly-v3-stable-hermes.json): completed; live registry exposed two allowed tools; exact block and regex matched the same result before and after rendering |
| Planning source `6ed2965694e09c0479fdabc7194e4157e0f493d4`, direct MCP | [ro-011](readonly-v3-main-direct.json): completed; exact block, regex and one unresolved lint finding; five `graph_read_only` application denials |
| Planning source `6ed2965694e09c0479fdabc7194e4157e0f493d4`, pinned real Hermes | [ro-012](readonly-v3-main-hermes.json): completed; live registry exposed two allowed tools; exact block and regex matched the same result before and after rendering |

All four: typed MCP text and structured representations equal, protocol
`2025-11-25`, expected response SHA-256 values reproduced (the two direct
rows also require the lint digest), sentinel returned `EROFS`, five
separate scratch-area positive controls passed, graph manifest identical
before and after, child-process cleanup checked inside the container, and
engine terminal exit 0 with no live PID or OOM. Host-side fixture digests
also matched before and after. The five application denials are a distinct
direct-client check; they were not attributed to filesystem failure or to
Hermes. The [environment](readonly-v3-environment.json) binds the exact
image, admission, probe, fixture and expected hashes. The [ledger](readonly-v3-ledger.json)
records four launches, four observations, zero blocks and zero retries.
No older campaign was rerun, no software updated, and no existing container
or artifact was removed.

## R1–R6 disposition

- **R1 — completeness:** the 47 historical attempts, earlier four read-only observations, earlier four R3 blocks, and new four observations are separate denominators. In particular `hist-011` remains blocked. Only the new campaign is the 4/4 qualification of the corrected oracle.
- **R2 — immutability:** scope is the fixed synthetic graph, mounted read-only and tested under the kernel, with equivalent writable controls and five application denials per direct run. Neither protocol tests nor this mount qualify personal graphs or operational deployments.
- **R3 — response assertions:** new evidence demonstrates the strict complete responses and pre/post Hermes result equality on the two pinned producers. This is coverage after typed SDK decoding, not of raw JSON-RPC lexical details. Code review of the unchanged candidate previously returned `PASS_WITH_NOTES`; its nonblocking renderer unit-test note is separate from these live registry observations.
- **R4 — identity:** execution verified the original stable wheel and relevant retained source/lock identities; full regular-file tree hashes for the planning source and for Hermes where applicable. These are not a full dependency provenance or build attestation.
- **R5 — receipts:** review bundle contains opaque attempt IDs, selected observations and hashes. Private original records and engine mappings are retained separately; historical Git commits are unchanged.
- **R6 — Shadow:** no new tests or broader claim. Prior Shadow detects indexed path size or nanosecond mtime drift and verifies indexed result identity, not current canonical bytes. Retrieval-time canonical content, generation and hash validation remains Phase C work.

## Limits

Local disposable Linux arm64 with network disabled and Hermes v0.22.1
(source `297552a9d646119871391d202509822cd86330df`); no model, interactive
chat, live DB, real user data, macOS/Windows runtime, general compatibility
range, distribution or operational activation. Wheel and planning source
are not interchangeable evidence.

Independent runtime evidence verification is a separate step. Neither
this record nor the earlier code review constitutes maintainer acceptance
of Phase A or authorization to implement Phase B.
