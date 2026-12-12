# Review request · Plumber startup and the declarative plugin

12 December 2026 · Source review only · Native qualification remains open

**Decision requested.** Is the corrected profile internally consistent enough to justify the last synthetic qualification attempt with the original 2.0.0 distribution? Separately, should the startup fix enter the pending 2.1.0 release? Please identify any blocking counterexample before either decision. The maintainer owns both decisions.

## What to inspect

| Subject | Evidence | Status |
|---|---|---|
| Startup fix | [PR #694](https://github.com/MarcoPorcellato/matryca-plumber/pull/694/files), head `278625080bbef27dafa90713bf60d059b58ada73` | Draft against main. At review time 23 checks succeeded and 2 were skipped. |
| Corrected plugin | [Four files](integrations/hermes/matryca-plumber), [operator gate](scripts/qualify_hermes_plugin_phase_b.py#L450), [tests](tests/test_hermes_plugin_phase_b.py#L230) | Source and offline tests verified. No native runtime verdict on these bytes. |
| Historical design | [Architecture study](https://github.com/MarcoPorcellato/matryca-plumber/blob/f1e2872ea6533f71455c61d863fd9d1e00c42008/PHASE_B_ARCHITECTURE_STUDY.md), [Phase A acceptance](https://github.com/MarcoPorcellato/matryca-plumber/issues/518#issuecomment-7461974332) | Phase A accepted with notes only for the specified synthetic profile. |
| Operator boundary | [Procedure for inspection](docs/quality/HERMES_PLUGIN_PHASE_B_REQUALIFICATION.md) | Historical guidance. The limits and ordering below supersede any older matrix. |

This review branch starts at main `6ed2965694e09c0479fdabc7194e4157e0f493d4`. Its package, gate and test file match the six source files from local commit `5e7b86f07c8dd70fe735beb97fb32e4216b50da1` byte for byte. The local repository tree was `c19632a5c491a8e9eb8e76f83fbaee50327219d1`. The review branch has different documentation and history. It deliberately keeps the baseline runtime so the two changes can be assessed independently. The [file inventory](REVIEW-SHA256SUMS) covers the six matching files.

## Why the separation matters

The package supplies one namespaced skill. An operator can enable that guidance without running a graph service. The second opt-in uses a dedicated native profile and the existing stdio server. No parallel index, retrieval engine or memory store is introduced. The only intended tools are `read_graph_data` and `search_graph`. Prompt and resource helpers stay disabled. Name filtering only limits the published surface. The producer's read-only policy and the filesystem independently constrain writes.

The operator gate validates a disabled proposal and emits enabled configuration only after admission. The host can still be configured manually outside that procedure. The skill cannot enforce the gate. The future controller must bind admission, atomic publication and the actual launch to one verified set of inputs. Review how a path replacement between those operations would be detected.

## Evidence chain

The final historical run used commit `431a6285ca1e7225e158e6d93f113f7f1365ec34`, package tree `2e92dfead7cc1ce8011583ce5f7e047258945f72`, host revision `297552a9d646119871391d202509822cd86330df` and the original Plumber 2.0.0 wheel. The single authorization was consumed.

| Stage | Observation | Boundary |
|---|---|---|
| 1 | Disabled installation in two profiles passed. 69 execution attempts, 65 successes, four failed path lookups. | Zero producer launches, MCP connections or tools. |
| 2 | Enabling only the skill in A passed. 18 execution attempts, all successful. | Zero producer launches, MCP connections or tools. No transfer of either pass to the new package. |
| 3 | First producer exited 1 after about 2.8 seconds. Host recovery launched it again. The live guard stopped on `EXEC_COUNTS`. | Category 2. The trace prefix covers 33,837 bytes in 27 chunks. No controller pass or independent terminal lifecycle verdict. |
| 4, rejection batch, 5–8 | Never reached. | No evidence for parent loss, all 18 operational refusals, denial, reload, upgrade or terminal sweep on this run. |

Post-stop cleanup confirmed the container was gone. That observation cannot establish normal child termination. The fixture returned EROFS with separate successful writable controls and equal inventories on completed rows. These measurements do not exclude every write attempt or transient change in writable areas.

### Root cause and residual uncertainty

A separate macOS reproduction used the twelve reconstructed environment values on a read-only copy of all 1,079 tracked files. Both explicit log paths were siblings of HOME and the temporary directory. Both resolvers silently chose installation-local files. Import reached [startup](src/main.py#L24), [logging configuration](src/utils/logging_config.py#L43) and [directory creation](src/utils/config_paths.py#L158). The operations directory creation failed with errno 30 before the file sink opened. Exit 1, stdout empty, 0.749 seconds. The four startup modules matched the pinned wheel. The host selected its own temporary directory because the original container paths did not exist. The original process traceback was unavailable. The reproduction establishes the product defect independently.

| Field | Historical value relative to the profile | Corrected value |
|---|---|---|
| Operations log | `logs/plumber.log` | `home/logs/plumber.log` |
| Application log | `logs/loguru.log` | `home/logs/loguru.log` |
| Cache root | `cache/shadow.sqlite3` | `cache` |

The cache setting supplies a directory under which the service derives the graph-specific database. Its misleading filename was a separate configuration defect. The exception occurred in log provisioning. The corrected example falls inside the existing home path policy, making a test with the original wheel plausible. Only a runtime measurement can establish that the intended files are actually used.

## Startup fix and release question

The three affected source files in release candidate `1f7666ceaae6f82d1447ec4a42ba6b0e1270eb35` match the faulty main baseline. No release decision has been made. The patch changes the implicit destination to `~/.matryca/logs/`, requests mode `0700` for newly created log directories, and reports a rejected override once per process per variable without printing its value. Existing files are left in place. Earlier history requires explicitly selecting the old allowed operations file.

Review both import and lifespan initialization. Application logging falls back to stderr when opening the file fails. A graph policy refusal must still propagate. The operations journal remains file-backed. [TokenLogger._prepare_log_append](https://github.com/MarcoPorcellato/matryca-plumber/blob/278625080bbef27dafa90713bf60d059b58ada73/src/utils/token_logger.py#L165) can fail later on directory creation or rotation, and the append itself can fail. Please assess the impact on callers that depend on the journal. Also check the boundary between an inaccessible home, a symlink escaping home, and a policy refusal.

## Offline verification and reproducibility

| Source under test | Full repository suite | Focused checks |
|---|---|---|
| Startup PR head | 4,372 passed, 7 skipped, 84.52% coverage | 13 passed, including a real non-writable directory and an injected EROFS on open |
| Local corrected plugin branch | 4,394 passed, 7 skipped, 84.52% coverage | 35 passed, including each obsolete path, missing log directory and linked log directory |

Both full runs reported four fork deprecation warnings in existing archive and file-lock tests. The successful synthetic admission substitutes the kernel read-only flag. The writable-graph negative uses the real local filesystem. A rejection with empty output proves the gate's response. Launch prevention requires separate process observation.

For offline review in a disposable checkout with development dependencies already available, compare the six digests, inspect the package tree and run the focused module. The package tree must be `a60d04593fd7a2d5288bc97c2d08761594822605`. The manifest SHA-256 must be `811c5941b67da3dc7bb10b952bd642a745dcaf4d35af10f21ae038f4925ff7d4`.

```sh
shasum -a 256 -c REVIEW-SHA256SUMS
git rev-parse HEAD:integrations/hermes/matryca-plumber
python -m pytest -q --no-cov tests/test_hermes_plugin_phase_b.py
```

## Remaining runtime decision

One future attempt requires a new candidate handoff, aligned controller, new seal, preflight and separate maintainer authorization. The old manifest and grant are spent. The planned sequence is 1, 2, 3, 4, the 18 refusals, then 5 through 8. One execution per row, 1,800 seconds including cleanup, 64 MiB scratch and 16 MiB temporary space. Use two isolated profiles, synthetic data, read-only graph and root filesystem, denied network and an unprivileged user.

- A checks normal shutdown. B kills only the identified worker while an independent observer survives. Require both producer and helper terminal within ten seconds of one monotonic start, with graph integrity preserved. Freeze the result before any harness cleanup. A zombie requires corroborated identity and exit.
- The verifier checks product claims against the independent trace and exact executable catalog. Whether the controller could emit a given witness depends on sealed controller bytes and tests. Graph hashes, readiness observations and the final pre-send liveness checks remain controller statements.
- Every block stops the attempt. A live guard stop is classified by its rule. Execution catalog or trace failures require product analysis. A controller pass followed by an uncorroborated terminal, only a late worker terminal in B, a clock discontinuity or a readiness deadline discrepancy can be inconclusive under the agreed rule. Other cases return to the maintainer.
- An inconclusive stop ends further bench repairs and leaves skill-only qualification for decision. Native qualification requires completed evidence and a separate independent review. There is no authorization here to execute any of these steps.

## Requested reviewer response

For each item please give a verdict, source location, smallest counterexample or missing observation, and whether it blocks the release decision or the final synthetic attempt.

1. Does the corrected example work with the original distribution without relying on the startup patch? Identify any further path or permission prerequisite.
2. Can admission pass with a redirected output or can the controller launch after a refusal? Distinguish source checks from the future operational evidence needed to settle this.
3. Is the residual operations-journal failure acceptable for the release, given the default change and impact on older history?
4. Which single observation would invalidate the lifecycle claim even if the container was removed cleanly? Is the proposed stop boundary sufficient for a skill-only decision?

## Evidence fingerprints

The following SHA-256 values identify retained private evidence for comparison by a reviewer with local access. They do not allow reconstruction of private traces. The public snapshot excludes raw environments, host paths, authorization files and execution logs.

| Object | SHA-256 |
|---|---|
| Original wheel | `d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653` |
| Historical image | `873a9ea1a57f456a939f983411b769fc06d80e2f9ba2507bae833f0d8cbbaf32` |
| Spent manifest | `84d792d285c7ab473ce01f2bdfb8683db4034d4ec6a4b441687653dc8359bb20` |
| Row 1 observation | `9e5f854c074e729e1edf7bdd6d9062dc278302bad7a12a6ec0544ae843494c78` |
| Row 2 observation | `60bd2731bd1bd7b231f8eca08cfd7f333bc8f077eec99912c586c9956291097b` |
| Row 3 trace prefix | `a2858c33e85de8534baa11d0ae05f4aa701b0baf8603508d62975ef1a233462c` |
| Offline traceback | `87e3aeac4118a92c07c87295033b320d341b7c2c75e001db9eb592822d93b39b` |
