# Matryca Plumber declarative plugin for Hermes Agent

This Portable Agent Plugins v1 package installs one namespaced skill. It deliberately contains no `mcp.json`, executable hook, dependency installer, bundled server, or runtime patch.

## Prepare an exact install source

Use `docs/quality/HERMES_PLUGIN_PHASE_B_REQUALIFICATION.md` in the reviewed parent checkout. Export the pinned integration subtree into a fresh local Git repository with `plugin.json` at its root. Verify the export, require the root commit's tree to equal the pinned integration subtree, and select that root commit with `--ref`. Compare the four files actually installed with the frozen package tree and check the manifest SHA-256 before enabling.

## Install without enabling

Use the exact Hermes version from the operator procedure. Validate the exported root. Use `hermes plugins install` with the local root repository URL, the verified root commit, `--no-deps`, and `--no-enable`. Provision the pinned Hermes runtime separately before the offline install.

Confirm that the plugin is disabled and that no Matryca Plumber process, MCP connection, or tool exists. Enabling the plugin is the first opt-in; it makes only the skill available:

```bash
hermes plugins enable matryca-plumber
```

## Separate native MCP opt-in

Set `MATRYCA_CACHE_PATH` to the dedicated profile's writable `cache` directory. Plumber derives the graph-specific database path within this directory. Keep both log targets under the profile's writable `home/logs` directory so Plumber resolves them under the producer's `HOME`. Provision the profile's private home, log, cache, and temporary directories before admission. This layout requires a reviewed admission gate with the same exact path mapping. Stop if the pinned gate expects different paths.

Make a separate disabled proposal from `examples/native-mcp-config.yaml`. The operator must run the admission command in the procedure with the frozen package tree, manifest SHA-256, approved launcher path and digest, and mounted synthetic graph with its inventory digest. Only the configuration emitted on successful admission may be published to that dedicated profile, immediately before its next launch. Treat a refusal or changed input as a stop. The skill provides usage guidance. Hermes applies the native tool-name filter, and Plumber enforces its read-only policy.

When enabled, the native profile must admit exactly the server-native names `read_graph_data` and `search_graph`. Hermes v0.22.1 exposes them through its automatic namespace as `mcp__matryca_plumber__read_graph_data` and `mcp__matryca_plumber__search_graph`. `tools.include` does not constrain internal Matryca Plumber methods. Prompts and resources remain disabled. Matryca Plumber's own `MATRYCA_READ_ONLY=true` boundary is mandatory and independent.

## Upgrade and rollback

Pin installs and upgrades to a complete reviewed commit. Preserve the prior commit so it can be reinstalled with `--force --ref <prior-commit> --no-deps --no-enable`.

Rollback order is mandatory:

1. set the native MCP entry to `enabled: false`;
2. reload Hermes and verify the Matryca Plumber process and both tools are absent;
3. disable the plugin with `hermes plugins disable matryca-plumber`;
4. reinstall the prior exact commit if package rollback is required.

Disabling a plugin does not remove its installed files. Removal or cleanup is a separate operator action.
