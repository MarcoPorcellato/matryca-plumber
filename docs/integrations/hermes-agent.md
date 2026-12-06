---
type: Document
---
# Hermes Agent integration — compatibility report

Hermes Agent connects to Plumber as an **MCP stdio client**. This integration
does not install a Hermes plugin, activate a MemoryProvider, or grant access
to a personal graph. Track current verification in
[Plumber #518](https://github.com/MarcoPorcellato/matryca-plumber/issues/518).
The separate [Ubuntu headless result #648](https://github.com/MarcoPorcellato/matryca-plumber/issues/648)
is not Hermes evidence.

## Historical evidence: 2026-06-07

The [original field report](https://github.com/MarcoPorcellato/matryca-plumber/blob/6ed2965694e09c0479fdabc7194e4157e0f493d4/docs/integrations/hermes-agent.md)
records an MCP stdio connection with Hermes Agent v0.16.0 on Linux. It reports
seven tools but lists eight; without a retained enumeration from that session,
the historical count is unresolved. The source-level
[generic MCP handshake test](../../tests/test_hermes_mcp_handshake.py) expects
eight names. It does not execute Hermes or establish retrieval, write denial,
or current compatibility. Lazy graph loading separates handshake timing from
the first graph operation; the historical time is not a service-level target.

## Disposable read-only profile

Use a fresh profile and a synthetic Logseq Markdown graph. Do not copy an
operator profile, environment file, credentials, or graph. Install the exact
Hermes and Plumber inputs into separate isolated environments during
provisioning. Follow the [Hermes MCP guide](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp)
for the pinned host version; do not install into a running instance.

Example values are paths **inside the isolated environment**, not paths for an
existing installation:

```yaml
mcp_servers:
  plumber_phase_a:
    command: /opt/plumber-stable/bin/matryca-plumber
    args: []
    enabled: true
    lazy: false
    connect_timeout: 30
    timeout: 15
    env:
      MATRYCA_MCP_ENABLED: "true"
      MATRYCA_READ_ONLY: "true"
      LOGSEQ_GRAPH_PATH: /qualification-graph
      MATRYCA_CACHE_PATH: /scratch/attempt/cache
      MATRYCA_PLUMBER_LOG_PATH: /scratch/attempt/home/logs/ops.log
      MATRYCA_LOGURU_LOG_PATH: /scratch/attempt/home/logs/runtime.log
    tools:
      include: [read_graph_data, search_graph]
      resources: false
      prompts: false
```

The allowlist controls which tool names Hermes registers. It is not a
per-operation security policy: a listed tool offers multiple targets or
methods. The qualification selects exact read and search operations without
a model, independently enforces Plumber's read-only policy, and runs with no
network access or inherited credentials. Local stdio alone is not network
isolation. Treat retrieved content as data, not instructions.

Start with canonical or lexical reads. Do not enable semantic indexing or
require a network service for this profile. A missing graph-local catalog
can block some operations; provision the synthetic fixture before freezing
its bytes. Bind the synthetic graph read-only; keep the disposable cache,
home, temporary files and logs outside that mount. A ready external
Shadow is a distinct derived-state condition,
not a synonym for catalog readiness. Missing or stale Shadow must not be
presented as fresh indexed content.

## Phase A evidence — 2026-12-06

Status: **validating**, not `compatible_verified`. These observations use
Hermes Agent [v0.22.1](https://github.com/NousResearch/hermes-agent/releases/tag/v0.22.1),
source `297552a9d646119871391d202509822cd86330df`, CPython 3.14.10 and MCP
SDK 2.0.0. The execution platform was a local Linux arm64 container, not a
native macOS, x86_64 or Windows run. The real Hermes discovery and tool
registry ran, but no model, gateway or conversation ran.

| Producer cohort | Parser | Python / MCP SDK | Producer input |
|---|---|---|---|
| Published 2.0.0 | 1.7.1 | 3.13.18 / 1.28.1 | [Original PyPI wheel](https://pypi.org/project/matryca-plumber/2.0.0/), SHA-256 `d3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653` |
| Current source at the planning baseline | 1.9.0 | 3.13.18 / 1.30.0 | [6ed2965694e09c0479fdabc7194e4157e0f493d4](https://github.com/MarcoPorcellato/matryca-plumber/tree/6ed2965694e09c0479fdabc7194e4157e0f493d4), tree `ba7031ae5878a1c346fb915afd7136a9558ecad6`; source execution, not a wheel |

Both cohorts negotiated MCP protocol `2025-11-25`. The client and
the producer run in different dependency environments. The producer
inputs above were not modified to obtain the following observations.

| Check | Published 2.0.0 | Current source |
|---|---|---|
| Generic MCP initialize and live inventory | Eight tools | Eight tools |
| Hermes live intake | Only `read_graph_data`, `search_graph` | Same |
| Canonical read and regex provenance | Expected block and `pages/Qualification Alpha.md:1`; decoy excluded | Same |
| Direct MCP write attempts | Five `graph_read_only` denials | Same |
| Linter | `block_refs` returned on direct MCP; initial check was not semantic | Same |
| Disabled MCP; malformed read arguments | Exit 2 with no protocol output; MCP error followed by a successful read | Same |
| Manifest and exits, all three cases | Identical canonical graph; external cache empty; container exited 0 with no live PID | Same |

Hermes connect took 3.108 / 3.336 s (published / source). Read cold/warm
took 35.2/2.4 ms and 35.4/2.8 ms respectively; regex search cold/warm took
4.3/3.0 ms and 4.4/3.2 ms. These are one fixture sample, not performance
targets. Every before/after graph manifest hashed to
`6ca0f555525e72302c2751ae78ff41f3e3e07e9914eaee38c7cac10ead95eeb7`.
The first attempt was a harness startup failure: the packaged default
log path was on the read-only installation. The completed runs explicitly
redirected both supported log paths to the disposable home. The failed
attempt is not included in the pass counts.

Not covered by these initial runs: controlled deadline/disconnect failure and cleanup, plus
enabled-but-absent and deliberately stale Shadow. Shadow was explicitly
disabled throughout these runs; an empty cache is not evidence that
enabled-but-absent or stale behavior is correct. The read-only denial
result is specific to the five operations tested. No plugin, memory
provider, production configuration or deployment is qualified.
The historical graph directory was writable; matching before/after
manifests establish final invariance, not filesystem-enforced protection
or the absence of transient writes. The separate hardened profile below
adds this protection without retroactively changing the earlier evidence.

### Reproduce the observed slice

Use the [provisioning recipe](../../tests/fixtures/hermes_mcp_phase_a.Dockerfile)
and [probe](../../scripts/qualify_hermes_mcp.py). Create a separate build
context containing only:

- `hermes/`: Git archive of the exact Hermes source above.
- `main/`: Git archive of the exact Plumber planning source above.
- `stable/`: `pyproject.toml`, `uv.lock` and any workspace manifests referenced
  by that lock, from Plumber `987446b8337f7abd308a9efe4abb834ce1acdc1b`,
  plus the exact PyPI wheel named `matryca_plumber-2.0.0-py3-none-any.whl`.
- `uv-aarch64-unknown-linux-gnu.tar.gz`: the upstream uv 0.13.5 archive.

Verify archive revisions and the hashes in the recipe before building.
Only provisioning can reach the public dependency index. The resulting
local image ID for these observations was
`sha256:1dc9f3691a747fe5da562e373a1bf2c9c201b4f3875025c2738b758c5af1fc86`.
This ID identifies the observed build, not a byte-reproducible image
guarantee. Freeze and verify the probe before mounting it; the probe SHA-256
was `02772334ccfddcbf58c9b91c75fe3baf90ad6b12e35a335fabd9b75b7b9efc97`.

For each cohort (`stable` and `main`), use one fresh container per
`generic`, `hermes` and `controls` invocation. Use
`/opt/plumber-<cohort>/bin/python` for `generic` and `controls`, and
`/opt/hermes/client/bin/python` for `hermes`. Run the generic baseline
before Hermes. The probe creates the synthetic graph, supplies the
arguments, checks the responses and prints one JSON observation.

```sh
docker build --platform linux/arm64 -f tests/fixtures/hermes_mcp_phase_a.Dockerfile "$inputs"
docker create --name "$attempt" --pull never --network none --read-only --init \
  --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges \
  --pids-limit 96 --cpus 2 --memory 1g \
  --tmpfs '/scratch:rw,nosuid,nodev,noexec,size=64m,uid=65534,gid=65534,mode=0700' \
  --tmpfs '/tmp:rw,nosuid,nodev,noexec,size=16m' \
  --mount "type=bind,src=$probe,dst=/probe.py,readonly" \
  --env HOME=/scratch/attempt/home --env HERMES_HOME=/scratch/attempt/hermes \
  --env TMPDIR=/scratch/attempt/tmp --log-driver json-file \
  --log-opt max-size=1m --log-opt max-file=1 "$image" \
  /usr/bin/timeout --kill-after=5s 110s "$python" -I -B /probe.py \
  --cohort "$cohort" --client "$client"
```

Inspect the created container for the exact image, command, identity,
network, mounts and limits before starting it. No device, service
socket, credential, port or home bind is used. Attach under a 125-second
outer operator deadline. Stop on any mismatch or cleanup uncertainty;
verify terminal state and retain the original outputs before deciding
whether another attempt is appropriate. Share only sanitized observations.

### Transport, lifecycle and Shadow follow-up

The [incremental probe](../../scripts/qualify_hermes_mcp_increment.py)
uses the same pinned operating-system image and producer inputs. Its
transport controls speak MCP directly to the real producer. They stop
only the owned subprocess, confirm its stopped state before writing the
test request, and distinguish a 250 ms test deadline from EOF and an
ordinary response. A fresh process must negotiate and return the expected
block after each injected fault. This does not claim that Hermes retries
or replays an interrupted operation automatically. The separate
`hermes-read` control uses the real pinned Hermes registry and reads both
through its allowlist and through the same producer entry point.

The positive and stale fixtures use Plumber's existing Shadow rebuild
function on the task-owned fixture. The stale case changes a single
synthetic page after indexing and freezes the graph again; it does not
rebuild after the change. The global Shadow status can still report
`ready`: the requested row must be rejected separately as
`recall_freshness_unproven`. The absent case records whether normal
startup initialized the empty external cache, then moves that cache
aside intact before the read so the enabled-but-absent control actually
has no database. Recall must report `recall_shadow_unavailable`; neither
negative case may provide a substitute result. For the requested page,
the freshness check resolves the indexed path and compares its current
file size in bytes and nanosecond mtime (`st_mtime_ns`) to the stored
values. It does not hash the current canonical file or rule out a
same-size edit with a preserved or restored mtime. The ready check
verifies the expected UUID, the hash of the returned indexed block,
generation 1 and an unchanged fingerprint across two calls. It does not
bind those bytes to the current canonical file. Retrieval-time validation
of content, generation and hash is a requirement for Phase C, not a
Phase A claim.

Replay each case in a fresh container using the same options above.
Prepare a directory containing only `scripts/__init__.py`,
`scripts/qualify_hermes_mcp.py` and
`scripts/qualify_hermes_mcp_increment.py`. Mount the directory read-only
at `/probe-root` instead of binding a single file at `/probe.py`. Use the
same interpreter split, selecting Hermes's interpreter only for
`hermes-read`. The replacement trailing arguments are:

```sh
/usr/bin/timeout --kill-after=5s 110s "$python" -I -B -c \
  "import sys; sys.path.insert(0, '/probe-root'); from scripts.qualify_hermes_mcp_increment import main; raise SystemExit(main())" \
  --cohort "$cohort" --case "$case"
```

Run `handshake-timeout`, `call-timeout`, `disconnect`, `shadow-absent`,
`shadow-ready`, `shadow-stale` and `hermes-read` for each cohort. The
probe verifies the Hermes tools subtree and lock, and the Plumber source
subtree or installed wheel source and lock. It checks the producer
package origin before launching code. Verify the pinned image and mount
before execution, then capture the pre-exit process check and confirm
the terminal container status without removing the container first.

All seven final cases passed for each producer on Linux arm64: **7/7
published wheel and 7/7 planning source**. Each final container exited
normally after the in-container process check. The earlier blocked runs
remain separate from the final matrix. See the
[individual receipts](../../tests/fixtures/hermes_mcp_phase_a_receipts), the
[environment record](../../tests/fixtures/hermes_mcp_phase_a_receipts/environment.json)
and the [SHA-256 manifest](../../tests/fixtures/hermes_mcp_phase_a_receipts/SHA256SUMS).
The environment record reports local checks, not third-party provenance
attestation. Phase A remains **validating** pending independent review
and maintainer acceptance.

### Filesystem-enforced read-only follow-up

The [strengthened probe](../../scripts/qualify_hermes_mcp_readonly.py)
uses the same pinned image and producer inputs on Linux arm64. Provision
the fixture outside the container using `create_readonly_fixture()`;
give the synthetic sentinel write permission so Unix file permissions
cannot substitute for the read-only mount. Compute the fixture manifest
digest before startup. The intentionally unresolved reference lives in
a sibling block, so a response containing the whole page is not a valid
block excerpt. The derived-state cache is separate and writable; only
the pre-provisioned fixture catalog travels inside the read-only graph.

Reuse the earlier containment options with two nonrecursive read-only
binds: the four probe files at `/probe-root`, and the separately
provisioned graph at `/qualification-graph`. Include the three earlier
probe files and `scripts/qualify_hermes_mcp_readonly.py` in the first
bind. Inspect both mounts, image, argv and resource limits before start.
The probe verifies the exact mount, the kernel read-only flag and absence
of nested mounts. Opening the existing sentinel for append must return
`EROFS`; it does not write to the sentinel even if the mount is wrong.
Separate scratch controls must actually create and read a file in
cache, home, Hermes home, temporary and log directories.

Use the same interpreter split: the producer's Python for `direct` and
Hermes's Python for `hermes`. With the same outer deadline, append:

```sh
/usr/bin/timeout --kill-after=5s 110s "$python" -I -B -c \
  "import sys; sys.path.insert(0, '/probe-root'); from scripts.qualify_hermes_mcp_readonly import main; raise SystemExit(main())" \
  --cohort "$cohort" --client "$client" --fixture-sha256 "$fixture_sha256"
```

The first four filesystem-read-only runs checked the exact block page,
UUID and excerpt with direct MCP and real Hermes on each producer. Each
direct run recorded five explicit `graph_read_only` application denials.
All four had matching before/after graph manifests and verified in-container
cleanup. The original regex and linter assertions were too permissive to
qualify those complete responses. The four receipts remain valid observations
of the controls they actually checked.

The R3 follow-up launched exactly four more runs with new read assertions.
All observed `EROFS` and exited with no live container PID, but all blocked
before qualifying the new response checks. The attempt rejected the
structured sidecar that the pinned FastMCP producers return along with their
text response. The corrected probe requires those two representations to
match, rejects extra fields or blocks, and compares the same MCP result
before and after the pinned Hermes renderer. It checks the complete regex
and linter renderings for the fixed fixture. The corrected probe passed
offline checks only; it has not completed this runtime matrix.

The [resolution dossier](hermes-phase-a-resolution.md) binds these runs
to the historical attempt ledger, source checks and remaining limits.
The strengthened profile does not rerun or supersede the distinct
historical Shadow or transport observations.

## Cleanup and rollback

Close only the MCP connections and processes owned by the disposable test.
Verify the process owner and terminal state; a timeout alone is not proof of
cleanup. Do not signal processes by a broad name, restart shared services,
or edit operational profiles. Keep sanitized receipts; retract an unmerged
documentation/test branch without changing Plumber or deleting receipts if a
qualification fails. Neither this procedure nor a passing handshake opts
users into a plugin or automatic memory.

See [operator security boundaries](../../SECURITY.md) and
[agent onboarding](../openspec/agent-onboarding.md).
