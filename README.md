# Hermes MCP Phase A — R3 reviewer packet

This evidence-only branch is not a release or a change to the candidate.
Review [PR #693](https://github.com/MarcoPorcellato/matryca-plumber/pull/693) at
[6c4c08df97ced7f776c098d9a52a17c9ad15e872](https://github.com/MarcoPorcellato/matryca-plumber/commit/6c4c08df97ced7f776c098d9a52a17c9ad15e872),
tree `50b1f46756c63d1609d7bb3e6a94c44e9f691518`. Phase A remains validating;
Phase B is not authorized.

1. [R3 runtime addendum](review-public/PHASE_A_R3_RUNTIME_ADDENDUM.md):
   four authorized runs, four completions, no retries. The two producer
   cohorts and the two client paths remain distinct.
2. [Receipts and environment](review-public/), [attempt ledger](review-public/readonly-v3-ledger.json)
   and [runtime checksums](review-public/SHA256SUMS). The earlier attempts,
   including the four blocked R3 attempts, remain in the
   [candidate ledger](https://github.com/MarcoPorcellato/matryca-plumber/blob/6c4c08df97ced7f776c098d9a52a17c9ad15e872/tests/fixtures/hermes_mcp_phase_a_receipts/attempt-ledger.json).
3. [Independent runtime review](RUNTIME_INDEPENDENT_REVIEW.md) and
   [verification receipt](RUNTIME_REVIEW_RECEIPT.json): `PASS_WITH_NOTES`
   for the runtime evidence. Keep the separate earlier code-review caveat
   about the renderer unit test distinct from the 4/4 runtime result.
4. [Decision proposal](PHASE_A_ACCEPTANCE_AND_PHASE_B_PROPOSAL.md) and
   [Phase B architecture study](PHASE_B_ARCHITECTURE_STUDY.md). These are
   proposals only. Both decisions remain with the maintainer.

Verify this archive from its root with `shasum -a 256 -c SHA256SUMS`; verify
the runtime bundle independently in `review-public/` with the same command.
Local logs, private mappings, session metadata and raw container identifiers
are intentionally excluded. The evidence is limited to the exact synthetic
Linux arm64 profile, not operational rollout or broader compatibility.
