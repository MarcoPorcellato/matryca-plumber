#!/usr/bin/env python3
"""Offline package verification and native-profile admission for Phase B."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

PLUGIN_NAME = "matryca-plumber"
PLUGIN_VERSION = "1.0.0"
PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
EXPECTED_FILES = {
    "README.md",
    "examples/native-mcp-config.yaml",
    "plugin.json",
    "skills/matryca-plumber/SKILL.md",
}
EXPECTED_TOOLS = ["read_graph_data", "search_graph"]
MANIFEST_FIELDS = {
    "$schema",
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
EXECUTABLE_SUFFIXES = {".bat", ".cmd", ".exe", ".js", ".py", ".sh", ".zsh"}


class ToolsConfig(BaseModel):
    """Strict subset of the native Hermes MCP tool policy used by this profile."""

    model_config = ConfigDict(extra="forbid")

    include: list[str]
    prompts: bool
    resources: bool


class ServerConfig(BaseModel):
    """Strict native MCP server shape admitted by the example."""

    model_config = ConfigDict(extra="forbid")

    command: str
    args: list[str]
    env: dict[str, str]
    enabled: bool
    timeout: int
    connect_timeout: int
    tools: ToolsConfig


ServerConfig.model_rebuild(_types_namespace={"ToolsConfig": ToolsConfig})


def _frontmatter_name(skill_path: Path) -> str | None:
    text = _read_regular(skill_path).decode("utf-8")
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, flags=re.DOTALL)
    if match is None:
        return None
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        return None
    name = data.get("name")
    return name if isinstance(name, str) else None


def _read_regular(path: Path) -> bytes:
    """Open path components without following links and read only regular files."""
    path = path.absolute()
    with ExitStack() as stack:
        directory = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, directory)
        for component in path.parts[1:-1]:
            directory = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=directory,
            )
            stack.callback(os.close, directory)
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("not-regular-file")
            return stream.read()


def audit_plugin_package(plugin_root: Path, *, git_checkout: bool = False) -> dict[str, Any]:
    """Audit the complete portable package without following symbolic links."""
    violations: list[str] = []
    files: list[str] = []

    if plugin_root.is_symlink() or not plugin_root.is_dir():
        return {
            "ok": False,
            "plugin_name": None,
            "plugin_version": None,
            "skill_names": [],
            "files": [],
            "violations": ["symlink" if plugin_root.is_symlink() else "plugin-root"],
        }

    def walk_error(exc: OSError) -> None:
        violations.append("package-traversal")

    for root, directories, filenames in os.walk(
        plugin_root,
        followlinks=False,
        onerror=walk_error,
    ):
        root_path = Path(root)
        for directory in list(directories):
            candidate = root_path / directory
            if candidate.is_symlink():
                violations.append("symlink")
                directories.remove(directory)
            elif git_checkout and root_path == plugin_root and directory == ".git":
                directories.remove(directory)
            elif not any(
                file.startswith(candidate.relative_to(plugin_root).as_posix() + "/")
                for file in EXPECTED_FILES
            ):
                violations.append("unexpected-directory")
        for filename in filenames:
            candidate = root_path / filename
            relative = candidate.relative_to(plugin_root).as_posix()
            files.append(relative)
            if candidate.is_symlink():
                violations.append("symlink")
            elif not stat.S_ISREG(candidate.lstat().st_mode):
                violations.append("not-regular-file")
            elif candidate.lstat().st_mode & 0o111:
                violations.append(f"forbidden-executable:{filename}")
            if filename == "mcp.json":
                violations.append("forbidden-file:mcp.json")
            if candidate.suffix.lower() in EXECUTABLE_SUFFIXES:
                violations.append(f"forbidden-executable:{filename}")

    files.sort()
    unexpected = sorted(set(files) - EXPECTED_FILES)
    missing = sorted(EXPECTED_FILES - set(files))
    if unexpected:
        violations.append("unexpected-files")
    if missing:
        violations.append("missing-files")
    if violations:
        return {
            "ok": False,
            "plugin_name": None,
            "plugin_version": None,
            "skill_names": [],
            "files": files,
            "violations": sorted(set(violations)),
        }

    plugin_name: str | None = None
    plugin_version: str | None = None
    manifest_path = plugin_root / "plugin.json"
    try:
        manifest = json.loads(_read_regular(manifest_path).decode("utf-8"))
    except (OSError, ValueError):
        violations.append("manifest-json")
        manifest = {}
    if isinstance(manifest, dict):
        plugin_name = manifest.get("name") if isinstance(manifest.get("name"), str) else None
        version = manifest.get("version")
        plugin_version = version if isinstance(version, str) else None
        if set(manifest) - MANIFEST_FIELDS:
            violations.append("manifest-fields")
        if manifest.get("$schema") != PLUGIN_SCHEMA:
            violations.append("manifest-schema")
        if plugin_name != PLUGIN_NAME:
            violations.append("manifest-name")
        if plugin_version != PLUGIN_VERSION:
            violations.append("manifest-version")
    else:
        violations.append("manifest-shape")

    skill_names: list[str] = []
    skill_path = plugin_root / "skills" / PLUGIN_NAME / "SKILL.md"
    if skill_path.is_file() and not skill_path.is_symlink():
        try:
            skill_name = _frontmatter_name(skill_path)
        except (OSError, ValueError, yaml.YAMLError):
            skill_name = None
        if skill_name is not None:
            skill_names.append(skill_name)
        if skill_name != PLUGIN_NAME:
            violations.append("skill-name")

    unique_violations = sorted(set(violations))
    return {
        "ok": not unique_violations,
        "plugin_name": plugin_name,
        "plugin_version": plugin_version,
        "skill_names": skill_names,
        "files": files,
        "violations": unique_violations,
    }


def audit_native_config(config: object) -> dict[str, Any]:
    """Audit the separate, disabled native MCP example fail closed."""
    violations: list[str] = []
    server: object = None
    if isinstance(config, dict):
        servers = config.get("mcp_servers")
        if isinstance(servers, dict):
            if set(servers) != {PLUGIN_NAME}:
                violations.append("server-collision")
            server = servers.get(PLUGIN_NAME)
        else:
            violations.append("mcp-servers")
    else:
        violations.append("config-shape")

    parsed: ServerConfig | None = None
    if isinstance(server, dict):
        raw_tools = server.get("tools")
        if isinstance(raw_tools, dict):
            if "include" not in raw_tools:
                violations.append("allowlist-missing")
            elif raw_tools.get("include") == []:
                violations.append("allowlist-empty")
            elif raw_tools.get("include") != EXPECTED_TOOLS:
                violations.append("allowlist-extended")
        else:
            violations.append("tools-shape")
        try:
            parsed = ServerConfig.model_validate(server, strict=True)
        except ValidationError:
            violations.append("server-schema")
    else:
        violations.append("server-shape")

    enabled = parsed.enabled if parsed is not None else None
    allowlist = parsed.tools.include if parsed is not None else None
    prompts = parsed.tools.prompts if parsed is not None else None
    resources = parsed.tools.resources if parsed is not None else None
    if parsed is not None:
        if enabled:
            violations.append("enabled-by-default")
        if not Path(parsed.command).is_absolute():
            violations.append("command-not-absolute")
        if parsed.args:
            violations.append("unexpected-arguments")
        if (parsed.timeout, parsed.connect_timeout) != (120, 30):
            violations.append("timeout-drift")
        if parsed.env.get("MATRYCA_MCP_ENABLED") != "true":
            violations.append("mcp-not-enabled")
        if parsed.env.get("MATRYCA_READ_ONLY") != "true":
            violations.append("read-only-missing")
        if prompts:
            violations.append("prompts-enabled")
        if resources:
            violations.append("resources-enabled")

    unique_violations = sorted(set(violations))
    return {
        "ok": not unique_violations,
        "server_key": PLUGIN_NAME,
        "enabled": enabled,
        "tool_allowlist": allowlist,
        "prompts": prompts,
        "resources": resources,
        "violations": unique_violations,
    }


def audit_server_key_collision(
    existing_servers: dict[str, object],
    candidate: dict[str, object],
) -> dict[str, object]:
    """Reject reuse of the dedicated native server key by a different definition."""
    existing = existing_servers.get(PLUGIN_NAME)
    if existing is None or existing == candidate:
        return {"ok": True, "code": None}
    return {"ok": False, "code": "server-key-collision"}


def audit_sha256(path: Path, expected: str) -> dict[str, object]:
    """Verify one regular file against a complete lowercase SHA-256 digest."""
    if not path.is_file() or path.is_symlink():
        return {
            "ok": False,
            "code": "not-regular-file",
            "expected": expected,
            "actual": None,
        }
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "ok": actual == expected,
        "code": None if actual == expected else "sha256-mismatch",
        "expected": expected,
        "actual": actual,
    }


def sanitize_receipt(
    value: Any,
    *,
    private_roots: list[Path],
    secret_values: list[str],
) -> Any:
    """Redact private roots and canary values from nested evidence."""
    if isinstance(value, dict):
        return {
            key: sanitize_receipt(item, private_roots=private_roots, secret_values=secret_values)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            sanitize_receipt(item, private_roots=private_roots, secret_values=secret_values)
            for item in value
        ]
    if isinstance(value, str):
        sanitized = value
        for root in sorted((str(path) for path in private_roots), key=len, reverse=True):
            sanitized = sanitized.replace(root, "<private>")
        for secret in secret_values:
            sanitized = sanitized.replace(secret, "<redacted>")
        return sanitized
    return value


def _git_object_digest(kind: str, data: bytes) -> bytes:
    # Git object identifiers for this SHA-1 repository, not a byte-authentication primitive.
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data, usedforsecurity=False).digest()


def _git_tree_digest(files: dict[str, bytes]) -> bytes:
    rows = []
    for name in sorted(
        {path.split("/", 1)[0] for path in files},
        key=lambda name: name if name in files else name + "/",
    ):
        if name in files:
            mode = "100644"
            digest = _git_object_digest("blob", files[name])
        else:
            mode = "40000"
            digest = _git_tree_digest(
                {
                    path[len(name) + 1 :]: data
                    for path, data in files.items()
                    if path.startswith(name + "/")
                }
            )
        rows.append(f"{mode} {name}\0".encode() + digest)
    return _git_object_digest("tree", b"".join(rows))


def verify_package(
    root: Path,
    tree: str,
    manifest_sha256: str,
    *,
    git_checkout: bool = False,
) -> None:
    """Compare installed or exported bytes to the frozen package identities."""
    audit = audit_plugin_package(root, git_checkout=git_checkout)
    if not audit["ok"]:
        raise ValueError(",".join(audit["violations"]))
    data = {name: _read_regular(root / name) for name in EXPECTED_FILES}
    if _git_tree_digest(data).hex() != tree:
        raise ValueError("package-tree-mismatch")
    if hashlib.sha256(data["plugin.json"]).hexdigest() != manifest_sha256:
        raise ValueError("manifest-sha256-mismatch")


def _load_profile(path: Path) -> dict[str, Any]:
    raw = _read_regular(path)
    pending = [yaml.compose(raw, Loader=yaml.SafeLoader)]
    seen: set[int] = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            raise ValueError("yaml-alias")
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            keys: set[str] = set()
            for key, value in node.value:
                if key.tag != "tag:yaml.org,2002:str":
                    raise ValueError("invalid-yaml-key")
                if key.value in keys:
                    raise ValueError("duplicate-yaml-key")
                keys.add(key.value)
                pending.append(value)
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    config = yaml.safe_load(raw)
    if not isinstance(config, dict):
        raise ValueError("config-shape")
    return config


def _real_path(path: Path) -> bool:
    return path.is_absolute() and path.resolve() == path and "${" not in str(path)


def graph_inventory(graph: Path) -> bytes:
    """Canonical byte inventory of the bounded synthetic fixture, including directories."""
    if not _real_path(graph) or not graph.is_dir():
        raise ValueError("graph-path")
    pending = [graph]
    rows: list[tuple[str, str, int, str | None]] = []
    total_bytes = 0
    root_device = graph.stat().st_dev
    while pending:
        path = pending.pop()
        info = path.lstat()
        relative = path.relative_to(graph).as_posix()
        mode = stat.S_IMODE(info.st_mode)
        if info.st_dev != root_device:
            raise ValueError("graph-entry-device")
        if len(pending) + len(rows) >= 1024:
            raise ValueError("graph-inventory-limit")
        if stat.S_ISDIR(info.st_mode):
            for entry in path.iterdir():
                pending.append(entry)
                if len(pending) + len(rows) >= 1024:
                    raise ValueError("graph-inventory-limit")
            rows.append((relative, "directory", mode, None))
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            total_bytes += info.st_size
            if total_bytes > 16 * 1024**2:
                raise ValueError("graph-inventory-limit")
            rows.append((relative, "file", mode, hashlib.sha256(_read_regular(path)).hexdigest()))
        else:
            raise ValueError("graph-entry-type")
    return (json.dumps(sorted(rows), separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def _expected_environment(profile: Path, graph: Path) -> dict[str, str]:
    return {
        "MATRYCA_MCP_ENABLED": "true",
        "MATRYCA_READ_ONLY": "true",
        "LOGSEQ_GRAPH_PATH": str(graph),
        "MATRYCA_CACHE_PATH": str(profile / "cache"),
        "MATRYCA_PLUMBER_LOG_PATH": str(profile / "home/logs/plumber.log"),
        "MATRYCA_LOGURU_LOG_PATH": str(profile / "home/logs/loguru.log"),
        "HOME": str(profile / "home"),
        "TMPDIR": str(profile / "tmp"),
        "XDG_CACHE_HOME": str(profile / "cache"),
    }


def admitted_profile(
    profile: Path,
    proposal: Path,
    launcher: Path,
    launcher_sha256: str,
    graph: Path,
    graph_manifest_sha256: str,
    package_tree: str,
    manifest_sha256: str,
) -> dict[str, Any]:
    """Render the approved second opt-in without modifying or launching the profile."""
    if not _real_path(profile) or not profile.is_dir():
        raise ValueError("profile-path")
    candidate = _load_profile(proposal)
    if set(candidate) != {"mcp_servers"}:
        raise ValueError("proposal-shape")
    audit = audit_native_config(candidate)
    if not audit["ok"]:
        raise ValueError(",".join(audit["violations"]))

    server = candidate["mcp_servers"][PLUGIN_NAME]
    existing = _load_profile(profile / "config.yaml")
    existing_servers = existing.get("mcp_servers", {})
    if not isinstance(existing_servers, dict) or set(existing_servers) - {PLUGIN_NAME}:
        raise ValueError("profile-mcp-servers")
    if PLUGIN_NAME in existing_servers and (
        not audit_native_config({"mcp_servers": existing_servers})["ok"]
        or not audit_server_key_collision(existing_servers, server)["ok"]
    ):
        raise ValueError("server-key-collision")
    if (
        not _real_path(launcher)
        or launcher.is_relative_to(profile)
        or server["command"] != str(launcher)
    ):
        raise ValueError("launcher-path")
    identity = audit_sha256(launcher, launcher_sha256)
    if not identity["ok"]:
        raise ValueError(str(identity["code"]))
    if not os.access(launcher, os.X_OK):
        raise ValueError("launcher-not-executable")
    if (
        not _real_path(graph)
        or not graph.is_dir()
        or graph.is_relative_to(profile)
        or launcher.is_relative_to(graph)
        or (profile.is_relative_to(graph))
    ):
        raise ValueError("graph-path")
    if server["env"] != _expected_environment(profile, graph):
        raise ValueError("profile-environment-drift")
    for name in ("home", "cache", "tmp", "home/logs"):
        directory = profile / name
        if not _real_path(directory) or not directory.is_dir():
            raise ValueError("profile-writable-root")
    for key in ("MATRYCA_CACHE_PATH", "MATRYCA_PLUMBER_LOG_PATH", "MATRYCA_LOGURU_LOG_PATH"):
        if not _real_path(Path(server["env"][key])):
            raise ValueError("profile-output-path")
    if not os.statvfs(graph).f_flag & os.ST_RDONLY:
        raise ValueError("graph-mount-writable")
    if hashlib.sha256(graph_inventory(graph)).hexdigest() != graph_manifest_sha256:
        raise ValueError("graph-manifest-sha256-mismatch")
    plugins = existing.get("plugins")
    if (
        not isinstance(plugins, dict)
        or plugins.get("enabled") != [PLUGIN_NAME]
        or (
            not isinstance(plugins.get("disabled", []), list)
            or PLUGIN_NAME in plugins.get("disabled", [])
        )
    ):
        raise ValueError("plugin-opt-in-missing")
    verify_package(
        profile / "plugins" / PLUGIN_NAME,
        package_tree,
        manifest_sha256,
        git_checkout=True,
    )
    existing["mcp_servers"] = {PLUGIN_NAME: {**server, "enabled": True}}
    return existing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    package = commands.add_parser("verify-package", help="Check all four package files.")
    package.add_argument("root", type=Path)
    package.add_argument("--git-checkout", action="store_true")
    inventory = commands.add_parser("graph-inventory", help="Render the synthetic graph manifest.")
    inventory.add_argument("graph", type=Path)
    admission = commands.add_parser("admit", help="Render approved native YAML to stdout.")
    for name in ("profile", "proposal", "launcher", "graph"):
        admission.add_argument(f"--{name}", type=Path, required=True)
    admission.add_argument("--launcher-sha256", required=True)
    admission.add_argument("--graph-manifest-sha256", required=True)
    for command in (package, admission):
        command.add_argument("--package-tree", required=True)
        command.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.action == "verify-package":
            verify_package(
                args.root,
                args.package_tree,
                args.manifest_sha256,
                git_checkout=args.git_checkout,
            )
            print("package-verified")
        elif args.action == "graph-inventory":
            sys.stdout.buffer.write(graph_inventory(args.graph))
        else:
            config = admitted_profile(
                args.profile,
                args.proposal,
                args.launcher,
                args.launcher_sha256,
                args.graph,
                args.graph_manifest_sha256,
                args.package_tree,
                args.manifest_sha256,
            )
            print(yaml.safe_dump(config, sort_keys=False), end="")
    except ValueError as exc:
        print(f"Admission refused: {exc}", file=sys.stderr)
        return 2
    except (OSError, RuntimeError, TypeError, yaml.YAMLError):
        print("Admission refused: unreadable-or-invalid-input", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
