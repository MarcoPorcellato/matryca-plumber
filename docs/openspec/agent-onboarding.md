---
type: Document
---
# Agent onboarding (`llms.txt`) — v2.1.0rc2 first-stable scope and prerelease history

**Milestone:** v1.9.2 — Agent-zero-friction distribution · v1.9.5 — LLM OS / `bootstrap_status` · v1.9.6 — Hermes lazy AST · v1.9.7 — AX robustness · v1.9.8 — doc harmonization · v1.9.9 — Security & Sandbox · v1.9.10 — Sovereign UI fast startup + `status` vs `start` docs · v1.9.11 — Sovereign UI reliability (lazy bootstrap on save/start/L1) · v1.11.x — Tana import, graph layer boundary refactor  
**Artifacts:** [`llms.txt`](../../llms.txt) (repo root), [`.well-known/llms.txt`](../../.well-known/llms.txt) (canonical URL path)  
**Companion specs:** [`agent-dx.md`](agent-dx.md) (CLI `--json`, `context load`, Journey Log) · [`agent-ax-robustness.md`](agent-ax-robustness.md) (lenient page titles, safe writes) · [`security-sandbox.md`](security-sandbox.md) (path sandbox, bounded JSON, CI read gate)

The [v2.1.0 first-stable qualification plan](../quality/V2_1_0_STABLE_RELEASE_QUALIFICATION_PLAN_2026-11-15.md)
targets ordinary Logseq OG/Markdown operation on Linux x86_64 and macOS arm64.
Use only published versions with applicable release evidence. Windows installation
qualification, the experimental gateway, and admission by Trama remain separate
from this package-version scope.

External LLM hosts must reach Matryca Plumber through a **published versioned PyPI
wheel**, not a cloned development tree. The stable `v2.0.0` distribution contract uses
default-on external Shadow with an explicit false opt-out and the fail-closed fallback
and Read Only rules described below. It was qualified with parser 1.7.1, while package
metadata accepts `logseq-matryca-parser>=1.7.1,<2.0.0`; fresh installations must record
their exact resolved parser. The published `v2.0.1-rc.1` artifact adds bounded canonical
journal-day retrieval; it does not change Shadow defaults or write authority, but its
public wheel resolved parser 1.8.0 during the independent 2026-08-24 package check and
therefore retained incomplete Tier 2 dependency gates. That result is historical and
does not qualify a later source revision. `v2.0.1-rc.2` is immutable terminal
failed-publication history: no GitHub Release or PyPI package exists. `v2.0.1-rc.3` is
a published historical prerelease. Unpublished RC4 preparation was superseded by the
2.1.0 alpha line; historical RC4 source selections and unfinished obligations remain
preserved. The signed alpha.1 tag and failed publisher, plus alpha.2's published assets
and failed public verification, remain unchanged. The published
[alpha.3 OG producer handoff](../quality/OG_OPERATIONAL_V1_ALPHA3_PUBLIC_HANDOFF.md)
and its synthetic Trama acceptance remain historical and unchanged; they do not
qualify alpha.4 or establish new real-vault admission.

The active [alpha.4 qualification plan](../quality/V2_1_0A4_RELEASE_QUALIFICATION_PLAN_2026-11-14.md)
covers bounded, cancellable `dashboard` reads and four explanatory `bootstrap_status`
fields. Dashboard execution has an 1800-second Linux/macOS budget and a five-second
cleanup deadline; it is containment, not a performance claim, and Windows retains its
legacy route. Bootstrap catalog progress is distinct from external Shadow readiness.
Pre-tag source checkpoint [43678299031, attempt 1](https://github.com/MarcoPorcellato/matryca-plumber/actions/runs/43678299031)
passed all eight installed rows, source controls and Windows refusal for commit
[`6b86b02b17d37abcc68eec4af546c483280b7f3e`](https://github.com/MarcoPorcellato/matryca-plumber/commit/6b86b02b17d37abcc68eec4af546c483280b7f3e),
tree `2fca9ac1e7608b415cc28c3b02f0b15664f3ee25`. This source-bound checkpoint does
not qualify later source or documentation changes, public alpha.4 bytes, or public-byte
qualification; packaged descriptor rows remain planned and operational results remain
unqualified. At the 2026-11-15 pre-publication checkpoint no alpha.4 tag or public
artifact existed and public-byte qualification had not occurred. Consult the
[release page](https://github.com/MarcoPorcellato/matryca-plumber/releases) and
active plan for later results. Alpha.4 establishes no stable-support or network-isolation claim. Keep
`v2.0.0` as the default;
`2.0.1rc3` remains solely an evaluation candidate. Current operator behavior belongs
to the [canonical Shadow operator
contract](../knowledge/architecture/shadow-db.md); release evidence belongs to the
[readiness record](../quality/issue-bodies/v2-rc-stable-readiness.md), the
[historical RC1 qualification plan](../quality/V2_0_1_RELEASE_QUALIFICATION_PLAN_2026-08-23.md),
the [RC2 failed-publication record](../releases/v2.0.1-rc.2-FAILED-PUBLICATION.md),
the [RC3 publication record](../releases/v2.0.1-rc.3-GITHUB.md), and the
[historical RC4 preparation](../quality/V2_0_1_RC4_RELEASE_PREPARATION_2026-09-06.md).
The [RC4 supersession record](../quality/RC4_TO_V2_1_0_SUPERSESSION_2026-10-16.md)
preserves the unfinished Windows, full Stage A and dual-profile Gate B gates.

---

## Discovery paths

| Path | Audience |
|------|----------|
| `https://github.com/MarcoPorcellato/matryca-plumber/blob/main/.well-known/llms.txt` | Tools that resolve `.well-known/llms.txt` on the repository or published site |
| `llms.txt` at repo root | README agent hook, raw GitHub links, local checkouts |
| [`README.md`](../../README.md) agent callout | Human operators redirecting assistants to PyPI |

Both files must stay **byte-identical**; edit one and mirror the other in the same change.

---

## Execution contract (non-negotiable)

1. **`LOGSEQ_GRAPH_PATH`** — Absolute path to the Logseq OG vault root (`pages/`, usually `journals/`). There is **no** `--graph` CLI flag in the v1.9 line.
2. **Full CLI:** invoke `matryca` with `uvx --from matryca-plumber matryca …`. The separate `uvx matryca-plumber` entrypoint starts the MCP stdio server when MCP is enabled; selected `status` and `start` shortcuts remain available as documented in `llms.txt` §2.0. Both resolve the PyPI package without a permanent install.
3. **`--json` before subcommand** — Machine-readable stdout; secrets redacted in-place (`redact_secrets_in_text`).
4. **No raw Markdown scraping** — Use `read`, `search`, `context load`, or MCP tools on the shared `graph_dispatch` plane.

### Bounded journal-day retrieval

Use `read_graph_data` with `target_type="journal_day"` and an ISO date such as
`2026-08-23`. The target returns one canonical journal with a bounded trust envelope
and source digest. A structured query may carry a pagination cursor and maximum
character budget. The handler does not query or initialize Shadow and never mutates
the graph; ordinary CLI/MCP profile bootstrap may prepare Shadow before dispatch.
Invalid, missing, empty, or out-of-range requests return explicit bounded statuses.

### Anti-patterns (documented in `llms.txt`)

| Do not | Do instead |
|--------|------------|
| `git clone` + `pip install -e .` to “use” the tool | `uvx --from matryca-plumber matryca …` |
| `grep` / `find` on `pages/` | `uvx --from matryca-plumber matryca --json read page "…"` |
| Invent `doctor`, `--graph`, `mcp --port 8080` | Commands listed in section 2 of `llms.txt` |
| Run `plumber start` expecting the browser dashboard | `status` / `ui` for `:8500`; `start` is daemon-only (see `llms.txt` §2.0) |

---

## MCP stdio (optional)

FastMCP runs over **stdio**, not HTTP. Requires `MATRYCA_MCP_ENABLED=true` and a trusted host process. See [`SECURITY.md`](../../SECURITY.md) for the trust boundary.

Host pattern (Cursor / Claude Desktop):

```json
{
  "mcpServers": {
    "matryca-logseq": {
      "command": "uvx",
      "args": ["matryca-plumber"],
      "env": {
        "LOGSEQ_GRAPH_PATH": "/absolute/path/to/vault",
        "MATRYCA_MCP_ENABLED": "true"
      }
    }
  }
}
```

### Hermes Agent (v1.9.6+)

Hermes spawns the same stdio MCP server via `~/.hermes/config.yaml`. Prerequisites:

1. Install the **host** MCP client: `uv pip install -e ".[mcp]"` inside `~/.hermes/hermes-agent`.
2. Set `MATRYCA_MCP_ENABLED=true` and `LOGSEQ_GRAPH_PATH` in the server's `env` block.
3. **`connect_timeout`** (handshake): **60–120 s** — covers `initialize` + `tools/list` only. MCP lifespan uses **lazy AST** (`eager_graph=False`); it does not parse the full vault before the handshake.
4. **`timeout`** (per tool): raise for large vaults on the **first** graph tool call (cold AST load). `bootstrap_status` and `memory` reads do not trigger AST bootstrap.

Verified guide: [`../integrations/hermes-agent.md`](../integrations/hermes-agent.md). Integration test: `tests/test_hermes_mcp_handshake.py`.

### AX robustness (v1.9.7+)

Section 2.3 of `llms.txt` documents lenient page title normalization and safe `write_outline` fallback for local LLMs. Full spec: [`agent-ax-robustness.md`](agent-ax-robustness.md). Regression tests: `tests/test_agent_experience_robustness.py`.

---

## LLM OS contract (Tier-2 agents)

Section 6 of `llms.txt` points to the full cognitive law in [`SYSTEM_PROMPT.md`](../../SYSTEM_PROMPT.md) § "LLM OS":

- Two-tier Gardener vs Cognitive Agent awareness
- Mode-aware Master Index **Soft Gate** (Local Daemon / Blind Search / Cloud Indexing in writable mode only)
- `read_graph_data` / `bootstrap_status` semaphore before blind search

The bootstrap response's informational `read_only` flag selects the appropriate
guidance. Read-only observers cannot create missing graph-local catalogs; their
checkpoint's 0/0 defaults are not external Shadow progress. Query `shadow_status`
separately, do not suggest graph-writing bootstrap/indexing, and preserve explicit
authorization before uncatalogued discovery. Existing catalog values remain true
to disk; neither status grants new permissions or proves dashboard health.

The two sources are separate: `bootstrap_status` (with `catalog_gate_reasons` and
`catalog_bootstrap_action`) describes the graph-local catalog and checkpoint, while external
Shadow readiness comes only from `shadow_status`. `catalog_bootstrap_action` states
graph-local catalog-bootstrap policy; it is not a repair instruction or permission grant.

Spec: [`llm-os-instructions.md`](llm-os-instructions.md).

---

## Maintainer checklist

When adding or renaming CLI subcommands:

1. Run the command locally with `LOGSEQ_GRAPH_PATH` set.
2. Update **`llms.txt`** and **`.well-known/llms.txt`** in the same PR.
3. Cross-check [`agent-dx.md`](agent-dx.md), [`agent-ax-robustness.md`](agent-ax-robustness.md), [`security-sandbox.md`](security-sandbox.md) (when touching graph reads or JSON sidecars), [`SYSTEM_PROMPT.md`](../../SYSTEM_PROMPT.md), and [`llm-os-instructions.md`](llm-os-instructions.md) if MCP discriminators or agent contracts change.
4. Ship a **patch release** so `uvx` consumers pick up accurate instructions on PyPI.

For Shadow-related agent-contract changes, follow the post-migration ownership rules in
[`llm-os-instructions.md`](llm-os-instructions.md). Current operator behavior belongs to
the [canonical Shadow operator contract](../knowledge/architecture/shadow-db.md).

---

## Contributor quality bar (codebase)

Patches that touch `src/` must pass **`make check`**, including **mypy strict with zero `# type: ignore` in `src/`** ([#60](https://github.com/MarcoPorcellato/matryca-plumber/issues/60)). Use `typing.Protocol`, `cast()` after runtime checks, and `isinstance()` narrowing — not suppressions. Full policy: [`CONTRIBUTING.md`](../../CONTRIBUTING.md#strict-typing-zero-mypy-suppressions-in-src).

Daemon duty-cycle changes must respect the **journal Phase-2 bypass**: `journals/` pages get structural AST/OCC settle only; semantic LLM indexing applies to `pages/` — [`llm-performance.md`](llm-performance.md#journal-pages--phase-2-semantic-bypass).

---

## Related reading

- [`llm-os-instructions.md`](llm-os-instructions.md) — two-tier architecture, Soft Gate, `bootstrap_status`
- [`agent-dx.md`](agent-dx.md) — JSON envelope, `context load`, `read subtree`, Journey Log
- [`l1-l2-routing.md`](l1-l2-routing.md) — L1 memory vs L2 graph for agents
- [`security-sandbox.md`](security-sandbox.md) — path sandbox, bounded JSON, contributor read gate (v1.9.9)
- [`ARCHITECTURE.md`](../ARCHITECTURE.md) — three-surface runtime and distribution
- [`RELEASE_PROCESS.md`](../RELEASE_PROCESS.md) — tagging and PyPI publish via CI
