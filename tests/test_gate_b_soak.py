from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import cast
from unittest.mock import Mock, call

import pytest

_SCRIPTS = Path(__file__).parents[1] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))


def _module() -> ModuleType:
    path = _SCRIPTS / "qualify_gate_b_soak.py"
    spec = importlib.util.spec_from_file_location("gate_b_soak", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _graph(tmp_path: Path) -> Path:
    graph = tmp_path / "graph"
    for directory in ("pages", "journals", "logseq"):
        (graph / directory).mkdir(parents=True)
    (graph / "pages" / "Alpha.md").write_text("- Alpha\n", encoding="utf-8")
    return graph


def _payload(*, crud: str = "PASS") -> dict[str, object]:
    return {
        "flag_off": True,
        "flag_on": True,
        "restart_health": True,
        "fts": True,
        "recovery": True,
        "subtree": "PASS",
        "synthetic_crud": crud,
        "source_count": 1,
        "indexed_count": 1,
        "quarantined_count": 0,
        "rss_kib": 100,
    }


def test_manifest_detects_non_markdown_and_mode_changes(tmp_path: Path) -> None:
    module = _module()
    graph = _graph(tmp_path)
    before = module._graph_manifest_digest(graph)
    hidden = graph / ".hidden"
    hidden.write_bytes(b"one")
    assert module._graph_manifest_digest(graph) != before
    changed = module._graph_manifest_digest(graph)
    hidden.chmod(0o600)
    assert module._graph_manifest_digest(graph) != changed


def test_profile_binding_rejects_profile_or_cache_drift(tmp_path: Path) -> None:
    module = _module()
    output = tmp_path / "evidence"
    first = module._load_or_create_profile(output, "default-on", tmp_path / "cache-a")
    assert first["profile"] == "default-on"
    with pytest.raises(module.EvidenceError, match="gate_b_profile_mismatch"):
        module._load_or_create_profile(output, "read-only-external", tmp_path / "cache-a")
    with pytest.raises(module.EvidenceError, match="gate_b_profile_mismatch"):
        module._load_or_create_profile(output, "default-on", tmp_path / "cache-b")


def test_external_cache_rejects_every_protected_tree(tmp_path: Path) -> None:
    module = _module()
    roots = {name: tmp_path / name for name in ("source", "working", "output", "repo")}
    for root in roots.values():
        root.mkdir()
    for protected in roots.values():
        with pytest.raises(module.EvidenceError, match="gate_b_cache_unsafe"):
            module._resolve_external_cache_root(
                protected / "cache",
                source=roots["source"],
                working=roots["working"],
                output=roots["output"],
                repo=roots["repo"],
            )


@pytest.mark.parametrize(
    ("profile", "read_only", "crud"),
    (("default-on", False, "PASS"), ("read-only-external", True, "SKIPPED")),
)
def test_profile_probe_uses_unset_default_and_preserves_graph(
    tmp_path: Path,
    profile: str,
    read_only: bool,
    crud: str,
) -> None:
    module = _module()
    graph = _graph(tmp_path)
    observed: list[dict[str, str]] = []
    clock_values = iter((10.0, 10.125))

    def command(_command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        observed.append(environment)
        return subprocess.CompletedProcess([], 0, json.dumps(_payload(crud=crud)), "")

    result = module._run_profile_probe(
        Path(sys.executable),
        graph,
        tmp_path / "cache",
        profile,
        30,
        0,
        command_runner=command,
        clock=lambda: next(clock_values),
    )

    assert result["synthetic_crud"] == crud
    assert result["elapsed_ms"] == 125.0
    soak_module = importlib.import_module("beta_evidence.soak")
    assert soak_module._validate_probe_payload(result)["elapsed_ms"] == 125.0
    assert "MATRYCA_SHADOW_DB_ENABLED" not in observed[0]
    assert (observed[0].get("MATRYCA_READ_ONLY") == "true") is read_only


def test_profile_probe_fails_closed_on_graph_mutation(tmp_path: Path) -> None:
    module = _module()
    graph = _graph(tmp_path)

    def command(_command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        (graph / ".unexpected").write_bytes(b"mutation")
        return subprocess.CompletedProcess([], 0, json.dumps(_payload()), "")

    with pytest.raises(module.EvidenceError, match="working_copy_changed"):
        module._run_profile_probe(
            Path(sys.executable),
            graph,
            tmp_path / "cache",
            "default-on",
            30,
            0,
            command_runner=command,
        )


@pytest.mark.parametrize("kind", ["gate_b", "soak"])
@pytest.mark.parametrize("occupied", [None, "", "_renamed"])
def test_writable_probe_preserves_graph_and_refuses_fixture_collisions(
    tmp_path: Path, kind: str, occupied: str | None
) -> None:
    module = _module()
    graph = _graph(tmp_path)
    if occupied is not None:
        existing = graph / "pages" / f"matryca_{kind}_fixture{occupied}.md"
        existing.write_text("- existing page\n", encoding="utf-8")
    before = module._graph_manifest_digest(graph)
    probe = (
        module._DEFAULT_ON_PROBE
        if kind == "gate_b"
        else importlib.import_module("beta_evidence.soak")._ON_PROBE
    )
    # Cycle 1 cannot mask a cleanup error with the periodic rebuild.
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=module._safe_environment(graph, tmp_path / "cache", "default-on", 1),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert module._graph_manifest_digest(graph) == before
    if occupied is None:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["synthetic_crud"] == "PASS"
    else:
        assert result.returncode != 0
        assert "FileExistsError" in result.stderr


def test_default_on_cleanup_clears_quarantine_after_failure_before_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _check_quarantine_cleanup(tmp_path, monkeypatch, kind="gate_b", after_rename=False)


@pytest.mark.parametrize("kind", ["gate_b", "soak"])
def test_writable_probe_clears_quarantine_and_old_index_after_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    _check_quarantine_cleanup(tmp_path, monkeypatch, kind=kind, after_rename=True)


def _check_quarantine_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, kind: str, after_rename: bool
) -> None:
    probe = (
        _module()._DEFAULT_ON_PROBE
        if kind == "gate_b"
        else importlib.import_module("beta_evidence.soak")._ON_PROBE
    )
    graph = _graph(tmp_path)
    cache = tmp_path / "cache"
    monkeypatch.setenv("MATRYCA_SHADOW_DB_ENABLED", "true")
    monkeypatch.setenv("MATRYCA_CACHE_PATH", str(cache))

    import src.shadow.sync as sync_module
    from src.graph.bounded_ast_graph import parse_graph_page_bounded as real_parse
    from src.shadow.bootstrap import handle_shadow_watchdog_change, rebuild_shadow_from_graph
    from src.shadow.connection import open_shadow_db
    from src.shadow.health import ShadowHealthState, resolve_shadow_health
    from src.shadow.meta import (
        META_INDEXED_PAGE_COUNT,
        META_QUARANTINED_PAGE_COUNT,
        META_SOURCE_PAGE_COUNT,
        get_meta,
    )
    from src.shadow.quarantine import quarantined_file_paths
    from src.shadow.query import search_blocks_fts

    rebuild_shadow_from_graph(graph)
    fixture = graph / "pages" / f"matryca_{kind}_fixture.md"
    renamed = fixture.with_name(f"matryca_{kind}_fixture_renamed.md")
    fixture.write_text("- boundedtimeoutfixture\n", encoding="utf-8")
    if after_rename:
        handle_shadow_watchdog_change(graph, fixture, "created")
        with open_shadow_db(graph) as connection:
            assert search_blocks_fts(connection, "boundedtimeoutfixture")
        fixture.rename(renamed)
    owned = renamed if after_rename else fixture

    class _Failure:
        error = "timeout"
        content_hash = "deadbeef"
        byte_count = owned.stat().st_size
        line_count = 1

    def fail_fixture(path: Path, root: Path):  # type: ignore[no-untyped-def]
        if path == owned:
            return type("Result", (), {"ok": False, "page": None, "failure": _Failure()})()
        return real_parse(path, root)

    monkeypatch.setattr(sync_module, "parse_graph_page_bounded", fail_fixture)
    handle_shadow_watchdog_change(graph, owned, "created")

    with open_shadow_db(graph) as connection:
        assert quarantined_file_paths(connection) == [owned.relative_to(graph).as_posix()]
        assert connection.execute("SELECT reason FROM quarantined_pages").fetchall() == [
            ("parse_timeout",)
        ]
        # A failed parse at the new name leaves the old indexed row until cleanup.
        indexed = 2 if after_rename else 1
        assert get_meta(connection, META_SOURCE_PAGE_COUNT) == str(indexed + 1)
        assert get_meta(connection, META_INDEXED_PAGE_COUNT) == str(indexed)
        assert get_meta(connection, META_QUARANTINED_PAGE_COUNT) == "1"
    # The parked page is accounted for. A genuine count mismatch remains stale.
    assert resolve_shadow_health(graph) is ShadowHealthState.READY

    probe_tree = ast.parse(probe)
    cleanup = next(
        node
        for node in ast.walk(probe_tree)
        if isinstance(node, ast.Try)
        and any(
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Call)
            and isinstance(statement.value.func, ast.Attribute)
            and statement.value.func.attr == "unlink"
            for statement in node.finalbody
        )
    )
    cleanup_module = ast.fix_missing_locations(ast.Module(body=cleanup.finalbody, type_ignores=[]))
    notify = Mock(wraps=handle_shadow_watchdog_change)
    exec(
        compile(cleanup_module, "<probe-cleanup>", "exec"),
        {
            "fixture": fixture,
            "owned": owned,
            "renamed": renamed,
            "graph": graph,
            "handle_shadow_watchdog_change": notify,
        },
    )

    assert notify.call_args_list == [
        call(graph, fixture, "deleted"),
        call(graph, renamed, "deleted"),
    ]
    with open_shadow_db(graph) as connection:
        assert quarantined_file_paths(connection) == []
        assert connection.execute("SELECT file_path FROM pages").fetchall() == [("pages/Alpha.md",)]
        assert not search_blocks_fts(connection, "boundedtimeoutfixture")
        assert get_meta(connection, META_SOURCE_PAGE_COUNT) == "1"
        assert get_meta(connection, META_INDEXED_PAGE_COUNT) == "1"
        assert get_meta(connection, META_QUARANTINED_PAGE_COUNT) == "0"
    assert not fixture.exists()
    assert not renamed.exists()
    assert resolve_shadow_health(graph) is ShadowHealthState.READY


def test_manifest_binding_is_stable_and_fail_closed(tmp_path: Path) -> None:
    module = _module()
    output = tmp_path / "evidence"
    cache = tmp_path / "cache"
    graph = _graph(tmp_path)
    module._load_or_create_profile(output, "read-only-external", cache)
    module._bind_manifest(output, "read-only-external", cache, graph)
    module._bind_manifest(output, "read-only-external", cache, graph)
    (graph / ".unexpected").write_bytes(b"mutation")
    with pytest.raises(module.EvidenceError, match="working_copy_changed"):
        module._bind_manifest(output, "read-only-external", cache, graph)


def test_invalid_probe_payload_is_rejected() -> None:
    module = _module()
    payload = _payload()
    payload["flag_on"] = False
    with pytest.raises(module.EvidenceError, match="probe_invalid"):
        module._validate_payload(payload)


def test_public_rc_wheel_binding_records_exact_installed_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _module()
    output = tmp_path / "evidence"
    wheel = tmp_path / "matryca_plumber-2.0.1rc3-py3-none-any.whl"
    wheel.write_bytes(b"public rc wheel")
    expected_sha256 = module._sha256(wheel.read_bytes())
    provenance = "b" * 64
    observed: list[tuple[Path, str]] = []

    def verifier(python: Path, package: str) -> str:
        observed.append((python, package))
        return provenance

    monkeypatch.setattr(module, "_verify_candidate_python", verifier)
    assert (
        module._bind_public_rc_wheel(
            output,
            candidate_package="2.0.1rc3",
            candidate_python=Path(sys.executable),
            candidate_wheel=wheel,
            expected_wheel_sha256=expected_sha256,
        )
        == provenance
    )
    assert observed == [(Path(sys.executable).absolute(), "2.0.1rc3")]
    checkpoint = json.loads((output / "checkpoint.json").read_text(encoding="utf-8"))
    details = checkpoint["gates"]["wheel"]["details"]
    assert details["candidate_package"] == "2.0.1rc3"
    assert details["wheel_sha256"] == expected_sha256
    assert details["candidate_provenance_digest"] == provenance
    assert details["installed_record_verified"] is True


def test_public_rc_wheel_binding_rejects_digest_mismatch(tmp_path: Path) -> None:
    module = _module()
    wheel = tmp_path / "candidate.whl"
    wheel.write_bytes(b"wrong artifact")
    with pytest.raises(module.EvidenceError, match="wheel_sha256_mismatch"):
        module._bind_public_rc_wheel(
            tmp_path / "evidence",
            candidate_package="2.0.1rc3",
            candidate_python=Path(sys.executable),
            candidate_wheel=wheel,
            expected_wheel_sha256="a" * 64,
        )


def test_public_rc_wheel_binding_rejects_candidate_version_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _module()
    output = tmp_path / "evidence"
    wheel = tmp_path / "matryca_plumber-2.0.1rc3-py3-none-any.whl"
    wheel.write_bytes(b"public rc wheel")
    expected_sha256 = module._sha256(wheel.read_bytes())
    monkeypatch.setattr(module, "_verify_candidate_python", lambda *_args: "b" * 64)

    module._bind_public_rc_wheel(
        output,
        candidate_package="2.0.1rc3",
        candidate_python=Path(sys.executable),
        candidate_wheel=wheel,
        expected_wheel_sha256=expected_sha256,
    )

    with pytest.raises(module.EvidenceError, match="gate_resume_mismatch"):
        module._bind_public_rc_wheel(
            output,
            candidate_package="2.0.1rc4",
            candidate_python=Path(sys.executable),
            candidate_wheel=wheel,
            expected_wheel_sha256=expected_sha256,
        )


def test_cli_candidate_package_reaches_initial_and_resume_verifiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _module()
    source = _graph(tmp_path)
    source_realpath = tmp_path / "source-realpath.txt"
    source_realpath.write_text(f"{source.resolve()}\n", encoding="utf-8")
    wheel = tmp_path / "matryca_plumber-2.0.1rc3-py3-none-any.whl"
    wheel.write_bytes(b"public rc wheel")
    observed: list[tuple[str, str]] = []
    provenance = "b" * 64

    def bind(_output: Path, *, candidate_package: str, **_kwargs: object) -> str:
        observed.append(("initial", candidate_package))
        return provenance

    def verify(_python: Path, candidate_package: str) -> str:
        observed.append(("resume", candidate_package))
        return provenance

    def collect(_output: Path, **kwargs: object) -> object:
        candidate_verifier = cast(Callable[[Path], str], kwargs["candidate_verifier"])
        assert candidate_verifier(Path(sys.executable)) == provenance
        return object()

    monkeypatch.setattr(module, "_bind_public_rc_wheel", bind)
    monkeypatch.setattr(module, "_verify_candidate_python", verify)
    monkeypatch.setattr(module, "collect_soak", collect)

    assert (
        module.main(
            [
                "--profile",
                "default-on",
                "--output",
                str(tmp_path / "evidence"),
                "--candidate-package",
                "2.0.1rc3",
                "--candidate-python",
                sys.executable,
                "--candidate-wheel",
                str(wheel),
                "--expected-wheel-sha256",
                module._sha256(wheel.read_bytes()),
                "--source-vault",
                str(source),
                "--expected-source-realpath-file",
                str(source_realpath),
                "--working-root",
                str(tmp_path / "working"),
                "--cache-root",
                str(tmp_path / "cache"),
            ]
        )
        == 0
    )
    assert observed == [("initial", "2.0.1rc3"), ("resume", "2.0.1rc3")]


def test_main_reports_privacy_safe_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _module()
    result = module.main(
        [
            "--profile",
            "default-on",
            "--output",
            str(tmp_path / "evidence"),
            "--candidate-package",
            "2.0.1rc3",
            "--candidate-python",
            str(tmp_path / "missing-python"),
            "--candidate-wheel",
            str(tmp_path / "missing.whl"),
            "--expected-wheel-sha256",
            "a" * 64,
            "--source-vault",
            str(tmp_path / "missing-source"),
            "--expected-source-realpath-file",
            str(tmp_path / "missing-source.txt"),
            "--working-root",
            str(tmp_path / "working"),
            "--cache-root",
            str(tmp_path / "cache"),
        ]
    )
    assert result == 2
    assert capsys.readouterr().err.strip() == "gate b soak: storage_error"
