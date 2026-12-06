---
type: Document
---
# Hermes MCP Phase A — correction and qualification record

Status: **validating**. This record supports independent review;
it does not accept Phase A or authorize Phase B. The review baseline was
[#693 at 03af8ecc](https://github.com/MarcoPorcellato/matryca-plumber/pull/693/commits/03af8ecc254f5e2b1beff3f7b208be45ac7675c4),
tree `d65472a05cd4791902ca566e217af333faea2852`. The
[compatibility report](hermes-agent.md) specifies the inputs, platform,
reproduction steps and rollback.

| Requirement | Resolution and evidence |
|---|---|
| R1 — Complete evidence | [Attempt ledger](../../tests/fixtures/hermes_mcp_phase_a_receipts/attempt-ledger.json) reconciles every historical container. [The recovered result](../../tests/fixtures/hermes_mcp_phase_a_receipts/blocked-v1-main-shadow-ready.json), `hist-011`, is the original observation projected to the public format: exit 2, empty recorded child exit list and `owned_cleanup_unproven`. It is not a pass. No earlier attempt was replayed. |
| R2 — Filesystem immutability | Four runs on an independently provisioned synthetic graph bind: [wheel direct MCP](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-stable-direct.json), [wheel Hermes](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-stable-hermes.json), [source direct MCP](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-main-direct.json), [source Hermes](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-main-hermes.json). All four required kernel `EROFS`, successful separate scratch writes, unchanged graph and owned-process cleanup. Each direct run separately required five application `graph_read_only` denials. |
| R3 — Response assertions | **Runtime qualification blocked (0/4).** The corrected [probe](../../scripts/qualify_hermes_mcp_readonly.py) requires whole regex and linter responses. It verifies both representations of the MCP result and compares the same result before and after the pinned Hermes renderer. [Regression controls](../../tests/test_hermes_mcp_readonly.py) reject trailing errors, errors quoting the expected hit, added content, contradictory representations and duplicate Hermes JSON keys. The exact block identity/excerpt check is unchanged. The final contract has only offline evidence. |
| R4 — Source identity | [Environment binding](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-environment.json) distinguishes selected immutable Git inputs from verified runtime byte sets. Plumber source: 1,068 paths exact. Hermes: 19,680 paths, of which 38 PowerShell files use the exact CRLF transformation specified by the selected tree. There were no missing or extra paths. Full regular-file manifests of the relevant trees were verified at runtime. |
| R5 — Public receipt boundary | Current public records use opaque attempt identifiers, closed error categories and selected result fields. Original observations and engine identity mappings are retained privately. The [manifest](../../tests/fixtures/hermes_mcp_phase_a_receipts/SHA256SUMS) binds the current files. No Git history has been rewritten; this does not remove identifiers from earlier commits. |
| R6 — Shadow freshness | The historical Recall control checks the indexed path's file size and nanosecond mtime against Shadow's stored values. It verifies the returned indexed block hash, generation and repeated fingerprint, not a hash of the current canonical file. A same-size edit with the same mtime is outside the demonstrated check. Validation of current content, generation and hash at retrieval remains a Phase C requirement. |

## Denominators and different profiles

The 47 historical containers comprise 24 final observations, 13 completed
observations superseded by later attempts, and 10 blocked attempts. Final
counts are 6/6 initial cases (3 per producer), 14/14 incremental cases (7 per
producer), and 4/4 supplemental ordinary-read cases (2 per producer).
The first 4/4 filesystem-read-only observations are a **separate**
denominator for the original probe. The later R3 campaign is 0/4, also
separate. Negative scenarios that returned the
expected denial count as observations; blocked launches, failed probes
and superseded successes do not count toward a final denominator.

Initial and supplemental receipts remain evidence for their exact
environment: final manifest invariance, application denial where checked,
and ordinary reads with Shadow absent or stale. The first filesystem-read-only
profile strengthened the block assertion, but did not prove the full regex
or linter responses. The R3 correction does not replace independently observed
transport deadline,
disconnect/reconnection, or Shadow READY/absence/staleness results.
None of those historical controls is relabelled filesystem-enforced.

## R3 runtime stop and offline fix

The [attempt environment](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-v2-environment.json)
binds the exact probe bytes that ran. Results:
[wheel/direct](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-v2-stable-direct.json),
[wheel/Hermes](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-v2-stable-hermes.json),
[source/direct](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-v2-main-direct.json)
and [source/Hermes](../../tests/fixtures/hermes_mcp_phase_a_receipts/readonly-v2-main-hermes.json).
All four stopped after the first read request. Terminal exit 2 with no
live container PID is not proof of the probe's in-container cleanup gate.
No new application-denial or successful read receipt came from this campaign.
The four original filesystem-read-only receipts remain byte-identical.

Both Hermes runs identified a pre-render MCP envelope rejection. The direct
runs recorded the more general `unexpected_failure` category. Offline
reproduction using the published wheel and planning source's return
annotations and the retained FastMCP serializer showed a text block plus
`structuredContent.result` with the same text. Rejecting that sidecar
unconditionally rejects a valid response. The fixed oracle requires one
text block, explicit non-error status and exactly the matching structured
value. The pinned Hermes renderer preserves the plain text and its
structured result, so the probe checks both against the same observed
MCP response. This checks typed SDK results and the registry JSON, not
raw JSON-RPC framing before SDK decoding. No retry was launched.

## Identity, limitations and decision boundary

The full source checks concern the Plumber planning source and the pinned
Hermes source—not the review candidate's newer harness or a wheel built
from current source. For the published producer, the retained project
manifests match the source-selection commit and the probe checks the
original 2.0.0 wheel and installed package source identity. The runtime
evidence records locks and selected versions; it does not attest the
complete dependency closure, builder or upstream provenance.

Both filesystem-read-only campaigns used the same disposable Linux arm64 image,
with no network, no operational configuration, and no personal data.
They exercised the pinned Hermes tool registry, not a model-driven chat,
automatic memory, native macOS/Windows, or a general compatibility range.
Shadow metadata checks do not prove canonical content freshness.

The technical recommendation remains **NO-GO** for closing Phase A.
Review the signed harness correction separately from runtime qualification.
A new, explicitly approved four-run campaign on the corrected probe is
needed for the strengthened response claim. Retain **validating**; do not
merge this PR or enable Hermes, the plugin, or a MemoryProvider as a
consequence of this record.
