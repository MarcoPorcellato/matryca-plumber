"""Phase B declarative Hermes plugin admission and evidence tests."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "integrations" / "hermes" / "matryca-plumber"
QUALIFIER_PATH = REPO_ROOT / "scripts" / "qualify_hermes_plugin_phase_b.py"


def _load_qualifier() -> ModuleType:
    spec = importlib.util.spec_from_file_location("qualify_hermes_plugin_phase_b", QUALIFIER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_declarative_package_passes_strict_admission() -> None:
    qualifier = _load_qualifier()

    report = qualifier.audit_plugin_package(PLUGIN_ROOT)

    assert report == {
        "ok": True,
        "plugin_name": "matryca-plumber",
        "plugin_version": "1.0.0",
        "skill_names": ["matryca-plumber"],
        "files": [
            "README.md",
            "examples/native-mcp-config.yaml",
            "plugin.json",
            "skills/matryca-plumber/SKILL.md",
        ],
        "violations": [],
    }


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        ("automatic_mcp", "forbidden-file:mcp.json"),
        ("python_hook", "forbidden-executable:hook.py"),
        ("unknown_manifest_field", "manifest-fields"),
        ("skill_name_mismatch", "skill-name"),
        ("symlink_escape", "symlink"),
    ],
)
def test_declarative_package_rejects_unsafe_shapes(
    tmp_path: Path,
    mutation: str,
    expected_code: str,
) -> None:
    qualifier = _load_qualifier()
    candidate = tmp_path / "plugin"
    shutil.copytree(PLUGIN_ROOT, candidate)

    if mutation == "automatic_mcp":
        (candidate / "mcp.json").write_text("{}\n", encoding="utf-8")
    elif mutation == "python_hook":
        (candidate / "hook.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
    elif mutation == "unknown_manifest_field":
        manifest_path = candidate / "plugin.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["post_install"] = "./hook.py"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    elif mutation == "skill_name_mismatch":
        skill_path = candidate / "skills" / "matryca-plumber" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").replace(
                "name: matryca-plumber",
                "name: another-skill",
                1,
            ),
            encoding="utf-8",
        )
    elif mutation == "symlink_escape":
        outside = tmp_path / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        (candidate / "escape").symlink_to(outside)
    else:  # pragma: no cover - parametrization is closed above
        raise AssertionError(mutation)

    report = qualifier.audit_plugin_package(candidate)

    assert report["ok"] is False
    assert expected_code in report["violations"]


def test_native_example_is_disabled_and_exposes_only_two_read_tools() -> None:
    qualifier = _load_qualifier()
    config_path = PLUGIN_ROOT / "examples" / "native-mcp-config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))

    report = qualifier.audit_native_config(config)
    assert config["mcp_servers"]["matryca-plumber"]["env"] == qualifier._expected_environment(
        Path("/absolute/path/to/profile"), Path("/absolute/path/to/read-only/synthetic-graph")
    )

    assert report == {
        "ok": True,
        "server_key": "matryca-plumber",
        "enabled": False,
        "tool_allowlist": ["read_graph_data", "search_graph"],
        "prompts": False,
        "resources": False,
        "violations": [],
    }


@pytest.mark.parametrize(
    ("include_value", "expected_code"),
    [
        (None, "allowlist-missing"),
        ([], "allowlist-empty"),
        (["read_graph_data", "search_graph", "mutate_graph"], "allowlist-extended"),
    ],
)
def test_native_example_rejects_allowlist_drift(
    include_value: list[str] | None,
    expected_code: str,
) -> None:
    qualifier = _load_qualifier()
    config = yaml.safe_load(
        (PLUGIN_ROOT / "examples" / "native-mcp-config.yaml").read_text(encoding="utf-8"),
    )
    tools = config["mcp_servers"]["matryca-plumber"]["tools"]
    if include_value is None:
        tools.pop("include")
    else:
        tools["include"] = include_value

    report = qualifier.audit_native_config(config)

    assert report["ok"] is False
    assert expected_code in report["violations"]


def test_sanitized_receipt_drops_paths_and_secret_values(tmp_path: Path) -> None:
    qualifier = _load_qualifier()
    secret = "phase-b-secret-canary"
    raw = {
        "path": str(tmp_path / "profile-a"),
        "message": f"failed under {tmp_path} with {secret}",
        "token": secret,
        "nested": [str(tmp_path / "graph"), "safe"],
    }

    sanitized = qualifier.sanitize_receipt(raw, private_roots=[tmp_path], secret_values=[secret])
    encoded = json.dumps(sanitized, sort_keys=True)

    assert str(tmp_path) not in encoded
    assert secret not in encoded
    assert sanitized["path"] == "<private>/profile-a"
    assert sanitized["token"] == "<redacted>"


def test_native_server_key_collision_is_rejected() -> None:
    qualifier = _load_qualifier()
    existing = {
        "matryca-plumber": {
            "command": "/different/executable",
            "args": ["--foreign"],
        },
    }
    candidate = yaml.safe_load(
        (PLUGIN_ROOT / "examples" / "native-mcp-config.yaml").read_text(encoding="utf-8"),
    )["mcp_servers"]["matryca-plumber"]

    report = qualifier.audit_server_key_collision(existing, candidate)

    assert report == {"ok": False, "code": "server-key-collision"}


def test_executable_digest_mismatch_is_rejected(tmp_path: Path) -> None:
    qualifier = _load_qualifier()
    executable = tmp_path / "matryca-plumber"
    executable.write_bytes(b"not the qualified executable")

    report = qualifier.audit_sha256(executable, "0" * 64)

    assert report["ok"] is False
    assert report["code"] == "sha256-mismatch"
    assert report["actual"] != report["expected"]


@pytest.mark.parametrize("linked_path", [".", "plugin.json", "skills/matryca-plumber"])
def test_linked_package_boundary_prevents_manifest_read(tmp_path: Path, linked_path: str) -> None:
    qualifier = _load_qualifier()
    package = tmp_path / "package"
    shutil.copytree(PLUGIN_ROOT, package)
    if linked_path == ".":
        package.rename(tmp_path / "real-package")
        package.symlink_to(tmp_path / "real-package", target_is_directory=True)
    else:
        target = package / linked_path
        target.rename(tmp_path / "linked")
        target.symlink_to(tmp_path / "linked", target_is_directory=target.name != "plugin.json")
    report = qualifier.audit_plugin_package(package)
    assert "symlink" in report["violations"]
    assert report["plugin_name"] is None


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("missing", "allowlist-missing"),
        ("empty", "allowlist-empty"),
        ("extended", "allowlist-extended"),
        ("duplicate", "duplicate-yaml-key"),
        ("collision", "server-key-collision"),
        ("wrong-path", "launcher-path"),
        ("linked-binary", "launcher-path"),
        ("wrong-graph", "profile-environment-drift"),
        ("legacy-ops-log", "profile-environment-drift"),
        ("legacy-app-log", "profile-environment-drift"),
        ("legacy-cache", "profile-environment-drift"),
        ("missing-home-logs", "profile-writable-root"),
        ("linked-home-logs", "profile-writable-root"),
        ("wrong-digest", "sha256-mismatch"),
        ("missing-binary", "not-regular-file"),
        ("missing-graph", "graph-path"),
        ("writable-graph", "graph-mount-writable"),
        ("valid", ""),
    ],
)
def test_admission_command_rejects_without_emitting_active_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    reason: str,
) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    existing = profile / "config.yaml"
    existing.write_text("plugins: {}\n", encoding="utf-8")
    launcher = tmp_path / "matryca-plumber"
    if case != "missing-binary":
        launcher.write_bytes(b"abc")
        launcher.chmod(0o755)
    graph = tmp_path / "graph"
    if case != "missing-graph":
        graph.mkdir()
    config = yaml.safe_load(
        (PLUGIN_ROOT / "examples/native-mcp-config.yaml").read_text(encoding="utf-8"),
    )
    server = config["mcp_servers"]["matryca-plumber"]
    server["command"] = str(launcher)
    for key, path in {
        "LOGSEQ_GRAPH_PATH": graph,
        "HOME": profile / "home",
        "MATRYCA_CACHE_PATH": profile / "cache",
        "MATRYCA_PLUMBER_LOG_PATH": profile / "home/logs/plumber.log",
        "MATRYCA_LOGURU_LOG_PATH": profile / "home/logs/loguru.log",
        "TMPDIR": profile / "tmp",
        "XDG_CACHE_HOME": profile / "cache",
    }.items():
        server["env"][key] = str(path)
    for directory in ("home", "cache", "home/logs", "tmp"):
        (profile / directory).mkdir()
    tools = server["tools"]
    digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    if case == "missing":
        del tools["include"]
    elif case == "empty":
        tools["include"] = []
    elif case == "extended":
        tools["include"].append("mutate_graph")
    elif case == "collision":
        existing.write_text("mcp_servers: {matryca-plumber: {enabled: true}}\n", encoding="utf-8")
    elif case == "wrong-path":
        server["command"] = str(tmp_path / "other")
    elif case == "linked-binary":
        launcher.rename(tmp_path / "actual-launcher")
        launcher.symlink_to(tmp_path / "actual-launcher")
    elif case == "wrong-graph":
        server["env"]["LOGSEQ_GRAPH_PATH"] = str(tmp_path / "other-graph")
    elif case == "legacy-ops-log":
        server["env"]["MATRYCA_PLUMBER_LOG_PATH"] = str(profile / "logs/plumber.log")
    elif case == "legacy-app-log":
        server["env"]["MATRYCA_LOGURU_LOG_PATH"] = str(profile / "logs/loguru.log")
    elif case == "legacy-cache":
        server["env"]["MATRYCA_CACHE_PATH"] = str(profile / "cache/shadow.sqlite3")
    elif case in {"missing-home-logs", "linked-home-logs"}:
        (profile / "home/logs").rename(profile / "logs")
        if case == "linked-home-logs":
            (profile / "home/logs").symlink_to(profile / "logs", target_is_directory=True)
    elif case == "wrong-digest":
        digest = "0" * 64
    proposal = tmp_path / "disabled.yaml"
    proposal.write_text(
        yaml.safe_dump(config) + ("mcp_servers: {}\n" if case == "duplicate" else ""),
        encoding="utf-8",
    )
    before = existing.read_bytes()
    if case == "valid":
        existing.write_text("plugins: {enabled: [matryca-plumber]}\n", encoding="utf-8")
        installed = profile / "plugins/matryca-plumber"
        shutil.copytree(PLUGIN_ROOT, installed)
        git = shutil.which("git")
        assert git is not None
        for args in (["init", "--template="], ["add", "--all"]):
            subprocess.run([git, *args], cwd=installed, check=True, capture_output=True)
        tree = subprocess.check_output([git, "write-tree"], cwd=installed, text=True).strip()
        manifest = hashlib.sha256((installed / "plugin.json").read_bytes()).hexdigest()
        qualifier = _load_qualifier()
        # Only the kernel flag is substituted. No mount, producer or Hermes operation runs.
        monkeypatch.setattr(
            qualifier.os,
            "statvfs",
            lambda _: SimpleNamespace(f_flag=qualifier.os.ST_RDONLY),
        )
        graph_digest = hashlib.sha256(qualifier.graph_inventory(graph)).hexdigest()
        admitted = qualifier.admitted_profile(
            profile,
            proposal,
            launcher,
            digest,
            graph,
            graph_digest,
            tree,
            manifest,
        )
        assert admitted["mcp_servers"]["matryca-plumber"] == {**server, "enabled": True}
        assert existing.read_text(encoding="utf-8") == "plugins: {enabled: [matryca-plumber]}\n"
        with pytest.raises(ValueError, match="graph-manifest-sha256-mismatch"):
            qualifier.admitted_profile(
                profile,
                proposal,
                launcher,
                digest,
                graph,
                "0" * 64,
                tree,
                manifest,
            )
        (installed / "README.md").write_text("different bytes\n", encoding="utf-8")
        with pytest.raises(ValueError, match="package-tree-mismatch"):
            qualifier.admitted_profile(
                profile,
                proposal,
                launcher,
                digest,
                graph,
                graph_digest,
                tree,
                manifest,
            )
        return
    result = subprocess.run(
        [
            sys.executable,
            str(QUALIFIER_PATH),
            "admit",
            "--profile",
            str(profile),
            "--proposal",
            str(proposal),
            "--launcher",
            str(launcher),
            "--launcher-sha256",
            digest,
            "--graph",
            str(graph),
            "--graph-manifest-sha256",
            "0" * 64,
            "--package-tree",
            "0" * 40,
            "--manifest-sha256",
            "0" * 64,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert reason in result.stderr
    assert result.stdout == ""
    assert existing.read_bytes() == before


def test_graph_inventory_binds_files_and_empty_directories(tmp_path: Path) -> None:
    qualifier = _load_qualifier()
    graph = tmp_path / "graph"
    graph.mkdir(mode=0o755)
    page = graph / "page.md"
    page.write_bytes(b"abc")
    page.chmod(0o644)
    frozen = qualifier.graph_inventory(graph)
    assert json.loads(frozen)[1] == [
        "page.md",
        "file",
        0o644,
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    ]
    (graph / "empty").mkdir()
    assert qualifier.graph_inventory(graph) != frozen
    page.unlink()
    assert all(row[0] != "page.md" for row in json.loads(qualifier.graph_inventory(graph)))
    page.symlink_to(tmp_path / "other")
    with pytest.raises(ValueError, match="graph-entry-type"):
        qualifier.graph_inventory(graph)
