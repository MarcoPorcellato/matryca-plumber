# Installing the fork beside an existing Matryca, migrating and rolling back

The fork keeps upstream's package name and version (`matryca-plumber` 2.1.0),
so `uv tool install` of the fork would replace an existing
`uv tool`-installed Matryca. Install it into its own environment instead. The
steps below never touch an existing installation or its launcher.

Paths are examples; adjust `FORK_ENV` and the graph path.

## 1. Build and install into an isolated environment

```bash
cd ~/repos/matryca-plumber
git checkout fork/unified-graph-access
```

```bash
uv build --wheel -o dist
```

```bash
uv venv ~/.local/share/matryca-fork
```

```bash
uv pip install --python ~/.local/share/matryca-fork/bin/python dist/matryca_plumber-2.1.0-py3-none-any.whl
```

The server binary is then `~/.local/share/matryca-fork/bin/matryca-plumber`.
Installing a wheel (not an editable checkout) means later edits in the
repository do not change what is deployed.

## 2. Create a second launcher

Keep the existing launcher. Add a new one, for example
`~/.local/bin/logseq-mcp-fork`:

```bash
#!/usr/bin/env bash
set -euo pipefail

export LOGSEQ_GRAPH_PATH="/path/to/graph"
export MATRYCA_MCP_ENABLED=true
export MATRYCA_READ_ONLY=true
export MATRYCA_SHADOW_DB_ENABLED=false
export MATRYCA_PLUMBER_LOG_PATH="$HOME/.local/state/matryca-fork/ops.log"
export MATRYCA_LOGURU_LOG_PATH="$HOME/.local/state/matryca-fork/server.log"

exec "$HOME/.local/share/matryca-fork/bin/matryca-plumber"
```

```bash
mkdir -p ~/.local/state/matryca-fork && chmod +x ~/.local/bin/logseq-mcp-fork
```

Keep `MATRYCA_READ_ONLY=true` until you decide to allow writes. In that mode
every mutation tool still returns an exact diff preview with `dry_run=true`.

Log paths must lie under your home directory, the graph, or a path listed in
`MATRYCA_ALLOWED_GRAPH_ROOTS`.

## 3. Check it before any client uses it

With read-only on, this starts the server, lists tools and exits when stdin
closes. Nothing is written to the graph.

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"check","version":"0"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' | ~/.local/bin/logseq-mcp-fork | head -c 600
```

The tool list should contain the eight original tools and `graph_overview`,
`list_pages`, `read_pages`, `get_block`, `query_blocks`, `get_references`,
`resolve_reference`, `create_page`, `append_blocks`, `update_block`,
`move_block`.

## 4. Migrate clients one at a time

Each client only needs its command changed from the old launcher to the new
one. Nothing else in the client configuration changes, because the original
eight tools keep their names and schemas.

| Client | Where the command lives |
|---|---|
| Codex CLI (WSL) | `~/.codex/config.toml`, `[mcp_servers.logseq] command` |
| Codex / ChatGPT desktop plugin | the plugin's `mcp.json`, last element of `args` |
| Claude Code | the project's `.mcp.json` or `claude mcp` configuration |

Move one client, use it for a while, then move the next.

## 5. Roll back

Point the client's command back at the old launcher and restart the client.
The old installation was never modified, so there is nothing to restore. To
remove the fork entirely:

```bash
rm -rf ~/.local/share/matryca-fork ~/.local/state/matryca-fork ~/.local/bin/logseq-mcp-fork
```

The fork writes nothing into the graph in read-only mode, so removing it
leaves no trace there. If writes were enabled, the only files it touched are
the pages and journals named in each tool result's `path`.

## Enabling writes later

Set `MATRYCA_READ_ONLY=false` in the fork's launcher only. Consider first:

- Agents should still call mutation tools with the default `dry_run=true`,
  show the diff, and repeat with `dry_run=false` and `expected_sha256`.
- Each written page gets a `.<name>.matryca.lock` file beside it, and the
  first write that adds a block id creates `.matryca-graph-ids.lock` at the
  graph root. They stay there; they are how separate server processes take
  turns. Exclude `*.matryca.lock` and `.matryca-graph-ids.lock` in your sync
  client, and do not delete them while a server is running.
- Outside read-only mode upstream's start-up provisions helper files in the
  graph (for example its wiki configuration and lock sweep). Run the server
  once against a copy of the graph and compare before enabling writes on the
  real one.
- The legacy write tools (`mutate_graph`, `refactor_blocks`, `store_fact`,
  `ingest_document`, `import_tana`) become active too. Restrict them in the
  client's tool allowlist if only the new mutation tools are wanted.

## Updating the fork

Here `upstream` is the original project's remote and `origin` is your own
copy of the fork.

```bash
cd ~/repos/matryca-plumber && git fetch upstream && git rebase upstream/main
```

Then run the tests, rebuild the wheel and reinstall it into the same
environment. The fork's own code lives in `src/graph/access/` and
`src/agent/mcp_graph_access.py`; the only upstream files it edits are
`src/main.py` (three lines) and one test.
