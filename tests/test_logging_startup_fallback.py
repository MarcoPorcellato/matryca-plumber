"""Startup log fallback with synthetic paths and no server processes."""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest
from loguru import logger
from src.graph.safety.write_policy import GraphReadOnlyError
from src.utils import config_paths
from src.utils.logging_config import configure_loguru, reset_loguru_configuration
from src.utils.runtime_bootstrap import prepare_matryca_runtime
from src.utils.token_logger import TokenLogger


@pytest.fixture(autouse=True)
def isolate_logging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for key in ("LOGSEQ_GRAPH_PATH", "MATRYCA_PLUMBER_LOG_PATH", "MATRYCA_LOGURU_LOG_PATH"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(config_paths, "_override_warning_claims", {})
    reset_loguru_configuration()
    yield
    reset_loguru_configuration()


@pytest.mark.parametrize("override", [False, True])
def test_default_log_locations_are_shared_and_outside_installation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    override: bool,
) -> None:
    forbidden = tmp_path / "untrusted-override"
    if override:
        monkeypatch.setattr(config_paths, "_allowed_roots", lambda **_: [tmp_path / "home"])
        monkeypatch.setenv("MATRYCA_PLUMBER_LOG_PATH", str(forbidden / "ops.log"))
        monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(forbidden / "app.log"))

    configure_loguru(stderr=False)
    logger.info("application event")
    ops = TokenLogger()
    ops.log_compression_warning("ops event")

    logs = tmp_path / "home" / ".matryca" / "logs"
    assert "application event" in (logs / "matryca_plumber.log").read_text(encoding="utf-8")
    assert ops.log_path == logs / "matryca_plumber_ops.log"
    assert "ops event" in ops.tail_lines()[0]
    if os.name == "posix":
        assert stat.S_IMODE(logs.stat().st_mode) == 0o700
    assert not forbidden.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    if override:
        assert captured.err.count("MATRYCA_PLUMBER_LOG_PATH") == 1
        assert captured.err.count("MATRYCA_LOGURU_LOG_PATH") == 1
        config_paths.resolve_plumber_log_path()
        config_paths.resolve_loguru_log_path()
        assert capsys.readouterr().err == ""
        assert str(forbidden) not in captured.err
    else:
        assert captured.err == ""


def test_read_only_default_log_directory_keeps_stderr_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    logs = tmp_path / "home" / ".matryca" / "logs"
    logs.mkdir(parents=True)
    file_sink = logs / "matryca_plumber.log"
    # Inject the error at the OS file-open boundary, after the existing directory checks.
    read_only = Mock(side_effect=OSError(errno.EROFS, "Read-only file system", str(file_sink)))
    monkeypatch.setattr("loguru._file_sink.open", read_only, raising=False)
    configure_loguru(stderr=False)
    logger.info("default directory read-only")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert Path(read_only.call_args.args[0]) == file_sink
    assert f"errno {errno.EROFS}" in captured.err
    assert captured.err.count("default directory read-only") == 1
    assert list(logs.iterdir()) == []


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX directory modes")
def test_unwritable_home_logs_keeps_application_running(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logs = tmp_path / "home" / ".matryca" / "logs"
    logs.mkdir(parents=True)
    logs.chmod(0o500)
    try:
        if os.access(logs, os.W_OK):
            pytest.skip("effective user can bypass directory write permissions")
        configure_loguru(stderr=False)
        logger.info("actual read-only directory")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.count("actual read-only directory") == 1
        assert list(logs.iterdir()) == []
    finally:
        logs.chmod(0o700)


def test_default_log_symlink_into_installation_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installation = tmp_path / "home" / "installation"
    installation.mkdir()
    monkeypatch.setattr(config_paths, "__file__", str(installation / "src/utils/config_paths.py"))
    link = tmp_path / "home" / ".matryca" / "logs"
    link.parent.mkdir()
    link.symlink_to(installation, target_is_directory=True)

    with pytest.raises(PermissionError, match="inside the installation"):
        config_paths.resolve_loguru_log_path()


@pytest.mark.parametrize("stderr", [False, True])
@pytest.mark.parametrize("failure", ["mkdir", "open"])
def test_loguru_filesystem_failure_keeps_one_stderr_sink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stderr: bool,
    failure: str,
) -> None:
    app = tmp_path / "diagnostics" / "app.log"
    ops = tmp_path / "ops" / "ops.log"
    monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(app))
    monkeypatch.setenv("MATRYCA_PLUMBER_LOG_PATH", str(ops))
    if failure == "mkdir":
        mkdir = Path.mkdir

        def refuse_diagnostic_directory(
            self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
        ) -> None:
            if self == app.parent:
                raise OSError(errno.EROFS, "Read-only file system", str(self))
            mkdir(self, mode=mode, parents=parents, exist_ok=exist_ok)

        monkeypatch.setattr(Path, "mkdir", refuse_diagnostic_directory)
    else:
        app.mkdir(parents=True)

    configure_loguru(stderr=stderr)
    configure_loguru(stderr=stderr)
    logger.info("fallback sink event")

    assert ops.parent.is_dir()
    assert not app.is_file()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.count("fallback sink event") == 1
    assert "stderr" in captured.err
    assert str(app) not in captured.err


def test_ops_directory_failure_preserves_working_loguru_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    app = tmp_path / "diagnostics" / "app.log"
    parent_file = tmp_path / "cannot-be-a-directory"
    parent_file.touch()
    monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(app))
    monkeypatch.setenv("MATRYCA_PLUMBER_LOG_PATH", str(parent_file / "ops.log"))

    configure_loguru(stderr=False)
    logger.info("file sink event")

    assert "file sink event" in app.read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ops" in captured.err
    assert "file sink event" not in captured.err


def test_runtime_bootstrap_tolerates_unavailable_log_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    parent_file = tmp_path / "cannot-be-a-directory"
    parent_file.touch()
    monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(parent_file / "app.log"))

    prepare_matryca_runtime()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Loguru" in captured.err


def test_policy_error_from_log_mkdir_remains_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = tmp_path / "diagnostics" / "app.log"
    monkeypatch.setenv("MATRYCA_LOGURU_LOG_PATH", str(app))
    mkdir = Path.mkdir

    def reject_graph_write(
        self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
    ) -> None:
        if self == app.parent:
            raise GraphReadOnlyError("create_log_path", reason="injected_policy_violation")
        mkdir(self, mode=mode, parents=parents, exist_ok=exist_ok)

    monkeypatch.setattr(Path, "mkdir", reject_graph_write)

    with pytest.raises(GraphReadOnlyError, match="injected_policy_violation"):
        configure_loguru(stderr=False)


def test_invalid_read_only_cache_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = tmp_path / "synthetic-graph"
    graph.mkdir()
    monkeypatch.setenv("LOGSEQ_GRAPH_PATH", str(graph))
    monkeypatch.setenv("MATRYCA_READ_ONLY", "true")
    monkeypatch.setenv("MATRYCA_CACHE_PATH", str(graph / "invalid-cache"))

    with pytest.raises(GraphReadOnlyError, match="cache_path_inside_graph"):
        configure_loguru(stderr=False)
    with pytest.raises(GraphReadOnlyError, match="cache_path_inside_graph"):
        prepare_matryca_runtime()
    assert list(graph.iterdir()) == []
