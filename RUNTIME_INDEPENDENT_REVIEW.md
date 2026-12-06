**PASS_WITH_NOTES — runtime evidence**  
Matryca Plumber #693 · `PHASE-A-R3-RUNTIME-EVIDENCE-6C4C08D`

**Phase A acceptance may be proposed** for the fixed synthetic graph, pinned Linux arm64 image, two producers and two client paths. All four expected combinations have a matching receipt. The decision remains with the maintainer. This review grants no Phase B authorization.

**Candidate and attempt binding.** The checkout was clean at HEAD `6c4c08df97ced7f776c098d9a52a17c9ad15e872`, tree `50b1f46756c63d1609d7bb3e6a94c44e9f691518`. Both match `readonly-v3-environment.json` and `readonly-v3-ledger.json`. All seven entries in `SHA256SUMS` verified. The candidate read-only probe matched its recorded SHA-256, `b94191769777d5f7e59d840b169e67076f2c563f8d623ff4344cf683305215d2`.

| Attempt | Producer | Client | Receipt-supported observations |
|---|---|---|---|
| `ro-009` | Stable wheel 2.0.0 | Direct MCP | Block, regex, lint, five application denials |
| `ro-010` | Stable wheel 2.0.0 | Hermes | Two registered tools, block and regex matched before and after rendering |
| `ro-011` | Planning source | Direct MCP | Block, regex, lint, five application denials |
| `ro-012` | Planning source | Hermes | Two registered tools, block and regex matched before and after rendering |

Each ledger ID, filename, cohort, client and environment reference matched its receipt. The ledger records one launch per cell, four completions, zero blocks and zero retries. The historical ledger separately retains 47 earlier attempts, four earlier filesystem observations and four blocked R3 attempts. `hist-011` remains blocked for unproven cleanup.

**Read-only and cleanup gates.** All four receipts reached `observations_complete`. That requires one exact read-only graph mount, a read-only `statvfs` flag, no nested mount, a symlink-free fixture manifest and the expected sentinel bytes. Opening the sentinel for append had to return `EROFS`. Each run also created, wrote and read back a control file in each of `cache`, `home`, `hermes`, `tmp` and `home/logs`. The probe rechecked the mount after client shutdown. Every in-container before/after digest and both host fixture digests matched `49bcc549b5ef03b0574e33579267dcc966e1747ee4eb48ba2b75667975728796`. Each receipt separately records the child-reaping check before exit and the engine terminal state `exited`, code `0`, no live PID, no OOM kill.

**Producer identities.** Each cell’s identity matched its corresponding earlier public receipt, including input and lock digests. Both stable rows identify wheel 2.0.0 with SHA-256 `d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653`. Both planning rows verified the pinned 1,068-file manifest for `6ed2965694e09c0479fdabc7194e4157e0f493d4`. Both Hermes rows additionally verified the pinned 19,680-file manifest for `297552a9d646119871391d202509822cd86330df`. These checks establish the recorded input identities. Full dependency provenance remains unverified.

**Response digests.** I independently hashed the complete expected UTF-8 strings from `tests/test_hermes_mcp_readonly.py`. All ten applicable receipt values matched.

| Response | SHA-256 | Meaning |
|---|---|---|
| Block · 4/4 | `b388bde1f92321518e46de6151cc018681e0212474386ae9f5b3dd7ab0915858` | Exact Qualification Alpha page, UUID and block excerpt, including the final newline. The digest resolves trailing whitespace that the block predicate alone tolerates. |
| Regex · 4/4 | `0ee5e420fd4b2987465c12d13568f052e58b5ca0c2ea2de1925c9c2ba3b452c8` | Exact graph and pattern, one hit at `pages/Qualification Alpha.md` line 1, with the expected line text. |
| Lint · 2/2 direct | `a7d3926d8c7dabc1ee2d25fa10f243e798eb3c56ea059d38167bcbcfe12326d4` | Three pages, five indexed nodes, one parsed reference and exactly one expected unresolved UUID finding. |

All rows recorded protocol `2025-11-25`. For each positive response, the probe required one typed MCP text item, `isError=false` and identical `structuredContent.result`. Each Hermes dispatch additionally required exactly one pre-render observation and equality with both result fields returned by the live registry. Its registered tools were `read_graph_data` and `search_graph`. Both direct rows separately required `ok=false` and `code=graph_read_only` for `mutate_graph`, `refactor_blocks`, `store_fact`, `ingest_document` and `import_tana`. Hermes lint and mutation calls were outside that two-tool allowlist.

**Evidence limits and code caveat.** The sanitized receipts record completed gates and response-text hashes. They support typed SDK and same-call renderer comparisons, with no raw JSON-RPC lexical evidence or independent engine-event replay. No contradiction or missing cell surfaced within the declared matrix. The earlier code verdict stands separately. Its renderer unit-test caveat remains valid because the test dispatch returns a prepared value independently of the mocked renderer’s return. The two live Hermes receipts supply runtime evidence for that path.