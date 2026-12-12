# Hermes plugin Phase B requalification preparation

Review snapshot, 12 December 2026. See the [decision record](../../REVIEW.md) for the applicable limits and status. This historical procedure is included for source review only. The previous authorization was consumed. The procedure requires a new sealed handoff and explicit approval before use.

## Candidate and installed package identity

Current package tree: `a60d04593fd7a2d5288bc97c2d08761594822605`. Manifest SHA-256: `811c5941b67da3dc7bb10b952bd642a745dcaf4d35af10f21ae038f4925ff7d4`. The corrected example and admission gate require `home/logs` beneath the profile home and use `cache` as a directory. Candidate `431a6285ca1e7225e158e6d93f113f7f1365ec34` used package tree `2e92dfead7cc1ce8011583ce5f7e047258945f72`. Its final campaign passed rows 1 and 2 and stopped at row 3. Those receipts apply only to that candidate.

The corrected package awaits runtime qualification. The maintainer has limited future B2 work to one separately authorized attempt after a new controller, seal and preflight. An inconclusive stop ends bench repairs and limits the qualification decision to the skill. The lifecycle gate remains open.

The blocked attempt installed commit `7dae3e3a406ee0b7047c4613b4c0664016586883` and package tree `551cca7a7ce710b67862ff6ca60fdfa849558536` in both profiles. The reviewed, blocked candidate `5f6ac8e8d90acc238e07046823c088c5abe3374d` held package tree `96774d133b5bd94e546c5dfda6d4e10f75f43b1e`. The two trees differ. Both are historical.

Take the corrected candidate's full commit, repository tree, package tree and manifest SHA-256 from the handoff. Reproduce the four checks in the clean isolated checkout. The shell blocks below are the future operator procedure. Any failed command or comparison stops the procedure.

```bash
set -euo pipefail
package_path=integrations/hermes/matryca-plumber
test "$(git rev-parse HEAD)" = "$candidate"
test "$(git rev-parse HEAD^{tree})" = "$candidate_tree"
test -z "$(git status --porcelain)"
test "$(git rev-parse "$candidate:$package_path")" = "$package_tree"
test "$(git show "$candidate:$package_path/plugin.json" | shasum -a 256)" = "$manifest_sha  -"
```

In the new private campaign workspace, use a fresh existing empty directory `$package_root` and a new archive path `$package_archive`. Use a pre-provisioned offline Python environment with the script's declared dependencies. `$gate` is the absolute path to `scripts/qualify_hermes_plugin_phase_b.py` from the frozen source.

```sh
git archive --format=tar --output="$package_archive" "$package_tree"
tar -xf "$package_archive" -C "$package_root"
"$gate_python" "$gate" verify-package "$package_root" \
  --package-tree "$package_tree" --manifest-sha256 "$manifest_sha"
git -C "$package_root" init --template= --object-format=sha1
git -C "$package_root" -c core.autocrlf=false add --all
test "$(git -C "$package_root" write-tree)" = "$package_tree"
git -C "$package_root" -c core.hooksPath=/dev/null commit -m 'Stage reviewed Phase B package'
package_commit="$(git -C "$package_root" rev-parse HEAD)"
test "$(git -C "$package_root" rev-parse HEAD^{tree})" = "$package_tree"
"$hermes" plugins validate "$package_root" --json
"$hermes" plugins install "file://$package_root" --ref "$package_commit" --no-deps --no-enable
```

Use an owned, absolute package path without URL-special characters. Run the Hermes commands with the disposable profile selected and network denied. Check the installed root at `$profile/plugins/matryca-plumber`: its Git HEAD must equal `$package_commit`, its Git tree must equal `$package_tree`, and the following check must pass on the worktree bytes. Repeat these checks immediately before enabling, after any restart that can reload the plugin, and after package rollback. Keep package repository metadata separate from package content. The verifier allows a root `.git` directory in checkout mode and rejects links in package content.

```sh
installed="$profile/plugins/matryca-plumber"
test "$(git -C "$installed" rev-parse HEAD)" = "$package_commit"
test "$(git -C "$installed" rev-parse HEAD^{tree})" = "$package_tree"
"$gate_python" "$gate" verify-package "$installed" --git-checkout \
  --package-tree "$package_tree" --manifest-sha256 "$manifest_sha"
```

## Mandatory operator admission before the second opt-in

After enabling the plugin alone and recording its inert state, fill the disabled example in a separate proposal. Keep `args: []`, both booleans off for prompt and resource helpers, the exact allowlist, and the published timeout defaults. Use the profile's own `home`, `cache`, `tmp` and `home/logs` directories and the exact filenames in the example. Use a minimal process environment and an isolated profile without other MCP entries, plugins or credential sources. Keep the approved launcher and installed dependencies fixed and outside the profile's writable roots. Verify the wheel and the full runtime identities independently at preflight. The launcher hash alone covers that launcher file.

```bash
set -euo pipefail
umask 077
original_config="$(shasum -a 256 "$profile/config.yaml")"
staged_yaml="$(mktemp "$profile/.phase-b-admitted.XXXXXXXX")"
if ! "$gate_python" "$gate" admit --profile "$profile" --proposal "$disabled_yaml" \
  --launcher "$launcher" --launcher-sha256 "$launcher_sha" --graph "$graph" \
  --graph-manifest-sha256 "$graph_manifest_sha" \
  --package-tree "$package_tree" --manifest-sha256 "$manifest_sha" > "$staged_yaml"; then
  exit 1
fi
test -s "$staged_yaml"
test "$(shasum -a 256 "$profile/config.yaml")" = "$original_config"
```

Use a private, fresh staging filename in the same profile directory with restrictive permissions. Capture the existing config digest before admission and compare it again before publishing the rendered bytes. Publish by atomic rename only after exit 0, success of the outer preflight, and a fresh comparison of all reviewed inputs. Record the emitted config digest and check the installed config against it immediately before launching the dedicated profile. Hold exclusive ownership of the profile and input paths through launch. Stop if that ownership cannot be assured. On refusal, an empty staging file may exist due to shell redirection. The controller must keep native configuration disabled, skip publication and skip the launch step.

This gate is a prerequisite of the approved operator workflow. Hermes reads the native entry and filters server-native tool names. Missing `include` previously registered eight tools, empty `include` still started Plumber, and an extended list registered three tools. Hermes does not implement this operator's package, binary, mount or same-key admission. Skill text supplies guidance. Plumber independently enforces the application read-only policy. The tool-name filter makes no claim about methods or targets within the two exposed tools. Requiring prevention beyond the controlled workflow would require a separate architecture decision.

## Future B2 fixtures, budget and acceptance matrix

Reuse [Phase A's read-only filesystem procedure](https://github.com/MarcoPorcellato/matryca-plumber/blob/6c4c08df97ced7f776c098d9a52a17c9ad15e872/scripts/qualify_hermes_mcp_readonly.py) and [accepted scope](https://github.com/MarcoPorcellato/matryca-plumber/issues/518#issuecomment-7461974332). Reuse `mount_is_read_only` and `require_write_denied` at `/qualification-graph` and the separate write controls. The historical [R3 environment](https://github.com/MarcoPorcellato/matryca-plumber/blob/f1e2872ea6533f71455c61d863fd9d1e00c42008/review-public/readonly-v3-environment.json) binds the source probe SHA-256 `b94191769777d5f7e59d840b169e67076f2c563f8d623ff4344cf683305215d2` and the image used in A. Bind the actual reusable function bytes, B2 image and environment evidence before authorizing B2. Reuse the Linux arm64 containment method with pinned Hermes `297552a9d646119871391d202509822cd86330df` and original Plumber 2.0.0 wheel SHA-256 `d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653`. Freeze the B2 fixture, dependency identities, probe, controller and tracing method before execution. The successful parts of the old macOS attempt grant no qualification to the corrected package or a new runtime row.

Provision the fixture with a write-permitted synthetic sentinel. Inspect the graph bind as a distinct nonrecursive read-only mount with no submounts. Reuse the in-process mount check and append-open probe from Phase A so the sentinel returns kernel `EROFS`. Perform real independent create/read/delete controls under Hermes home, process home, cache, temp and logs. Use `"$gate_python" "$gate" graph-inventory "$graph"` to save a private canonical manifest at preflight and after each row. Pin its SHA-256 as `$graph_manifest_sha`. The inventory covers relative directories, regular files, modes and file SHA-256 values. Compare complete inventories so additions, removals and byte changes are visible. The inventory rejects links and special files. The distinct mount and EROFS checks remain mandatory because a content inventory alone does not establish a mount boundary. Keep the graph and package/probe inputs read-only and A/B writable inputs disjoint.

Proposed ceiling for one campaign: one lifecycle owner, one case at a time, two disposable profiles, at most eight runtime rows and one execution per runtime row. Bundle pre-launch negative cases into one offline controller invocation. Use Phase A's 2 CPUs, 1 GiB memory and 96 PID cap per container, 64 MiB writable scratch and 16 MiB temp per row, a 110-second inner deadline with five seconds to kill, and 125-second outer deadline. Cap runtime allocation at 1,000 seconds and the full campaign at 30 minutes including setup and cleanup. Prepare pinned inputs before the campaign. Require no network, read-only container root, nobody user, init, all capabilities dropped and no new privileges. Set each live probe's deadline below the row limit. Seek fresh approval if these ceilings or containment cannot accommodate the workload.

| Row | Expected result and required observations |
|---|---|
| 1. Package validation and disabled install (A/B) | Verify source and installed commit, tree and bytes, disabled state, zero MCP connections/tools and zero Plumber execs in both profiles. |
| 2. Plugin enable alone (A) | Namespaced skill available. Native MCP absent or disabled. Zero Plumber execs, MCP connections and tools. Profile B stays disabled and untouched. |
| 3. Native positive (A) | Successful operator admission, approved config installed by digest, one owned stdio producer. Exact namespaced read/search tools, no prompt or resource helpers, known synthetic source UUID and search hit. No credential canary in the observed effective child environment. Record containment and fixture evidence. |
| 4. Native positive (B) | Repeat with isolated profile B and separately approved native opt-in. Assert no inherited tool registration, config, cache, log or activation from A. Verify A's roots did not change during B. |
| 5. Direct Plumber denial | Independent MCP transport under the same containment. Require explicit `graph_read_only` application denial and complete graph integrity, separately from `EROFS` and the successful scratch controls. Verify process exit. |
| Offline refusal batch | Wrong, missing or linked launcher, digest drift, wrong or missing graph, absent read-only mount, wrong package bytes, duplicate or conflicting server key, and missing, empty or extended allowlist. Each case takes the actual controller path through `admit`, returns nonzero, produces no usable enabled YAML, leaves profile config unchanged, and results in zero Hermes launches and zero Plumber exec events. Test failed attachment as a refused missing or wrong input at this boundary. |
| 6. Disable and re-enable | Disable native MCP and observe removal of tools and termination of the owned child with the plugin still enabled. Re-enable through fresh admission and verify the same two tools. Record the new producer start and termination. |
| 7. Upgrade and rollback | Disable native entry, verify zero tools and producer, then disable plugin. Upgrade to a separate pinned synthetic test package while disabled. Roll back to the exact corrected package root commit and verify installed bytes and disabled state. Confirm independent state in both profiles. |
| 8. Terminal observation | Verify zero live case-owned descendants after teardown and inspect stopped containers, mounts and profile roots. Keep sanitized receipts, then clean only owned temporary state as authorized. |

For zero-start evidence use complete, timestamped process creation/exec events from an independent observer covering the controller's owned process tree from before admission through row exit. Count the pinned launcher, its interpreter entry points, and any alternate producer invocation identified from the reviewed argv. Use a positive row with a recorded Plumber exec as the sensitivity control. Pair event counts with the controller's skipped launch branch, unchanged native configuration, and a terminal owned-process sweep. Registry counts and sampled process tables alone cannot demonstrate that no short-lived process started. If the observer is unavailable, drops events or needs weaker containment, stop before the campaign and record the missing evidence.

Inspect every row's terminal state. Stop at drift, unexpected launch/exposure, egress or credential signal, fixture changes, error/timeout, interrupted trace, false pass, or uncertain cleanup. Preserve failed receipts and stop before another case. After positive rows, disable native MCP first, reload or restart only the disposable profile as needed, and check registry removal and process termination before disabling the plugin. Bind each observed PID to the owned process and its lifetime. Verify stopped containers with zero live PID, absence of owned descendants, released mounts, disabled native entries, and separated writable roots. Preserve the completed evidence before releasing owned temporary resources. Uncertain cleanup blocks handoff and any retry.

## Evidence boundary

Preparation includes source inspection, 35 focused offline tests, lint and type checks, and repository documentation checks. The simulated positive admission uses a substituted kernel flag. The writable-graph negative uses the real local filesystem. The repository suite passed separately. The corrected package awaits B2. Record future observations under a fresh attempt ID with the approved identities, per-row result codes, positive and negative receipts, process-observer coverage, and cleanup timestamps. Keep raw paths, credentials, graph data and process identifiers out of the sanitized record. Future B3 needs an independent read-only session bound to the exact candidate and new B2 receipts, with attestation of effective reviewer model and effort and an audit of actions. Missing attestation leaves the gate open.
