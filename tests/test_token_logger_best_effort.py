"""The ops journal is best-effort: persistence failures never break LLM operations."""

from __future__ import annotations

import errno
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import instructor
import pytest
from src.agent import daemon_llm_client
from src.agent.daemon_semantic_write import SemanticIndexResult
from src.agent.llm_client import InstructorLLMClient as BaseClient
from src.graph.safety.write_policy import GraphReadOnlyError
from src.utils import token_logger as token_logger_module
from src.utils.token_logger import TokenLogger


@pytest.fixture(autouse=True)
def fresh_warning_claims(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(token_logger_module, "_persistence_warning_claims", {})
    yield


def _unwritable_logger(tmp_path: Path) -> TokenLogger:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    return TokenLogger(log_path=blocker / "logs" / "ops.log")


def _log(logger: TokenLogger, *, prompt: int = 7, completion: int = 3) -> Any:
    return logger.log_turn(
        target_file="Page",
        operation="Concept Indexing",
        prompt_tokens=prompt,
        completion_tokens=completion,
        prompt="p",
        response="r",
        latency_seconds=0.1,
    )


def test_unwritable_journal_keeps_entry_and_counts_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logger = _unwritable_logger(tmp_path)
    first = _log(logger)
    second = _log(logger)
    assert first.prompt_tokens == 7
    assert second.completion_tokens == 3
    assert logger.session_prompt_tokens == 14
    assert logger.session_completion_tokens == 6
    assert logger.persistence_failures == 2
    assert logger.last_persistence_errno is not None
    err = capsys.readouterr().err
    assert err.count("ops journal unavailable") == 1
    assert str(tmp_path) not in err


def test_permission_error_is_swallowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")

    def deny() -> None:
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(logger, "_prepare_log_append", deny)
    _log(logger)
    assert logger.persistence_failures == 1
    assert logger.last_persistence_errno == errno.EACCES
    assert "errno 13" in capsys.readouterr().err


def test_graph_policy_error_propagates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")

    def refuse() -> None:
        raise GraphReadOnlyError("append_log", reason="injected_policy_violation")

    monkeypatch.setattr(logger, "_prepare_log_append", refuse)
    with pytest.raises(GraphReadOnlyError):
        _log(logger)
    assert logger.persistence_failures == 0


def test_oserror_without_errno_propagates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")

    def odd() -> None:
        raise OSError("no errno")

    monkeypatch.setattr(logger, "_prepare_log_append", odd)
    with pytest.raises(OSError, match="no errno"):
        _log(logger)
    assert logger.persistence_failures == 0


def test_non_oserror_propagates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")

    def boom() -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(logger, "_prepare_log_append", boom)
    with pytest.raises(RuntimeError, match="boom"):
        _log(logger)


def test_index_page_succeeds_with_unwritable_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = _unwritable_logger(tmp_path)
    client = daemon_llm_client.InstructorLLMClient(
        base_url="http://127.0.0.1:9",
        api_key="test",
        model="test",
        token_logger=logger,
    )
    expected = SemanticIndexResult(summary="ok")
    completion = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=11, completion_tokens=5))
    calls: list[bool] = []

    def fake_completion(*args: Any, **kwargs: Any) -> tuple[SemanticIndexResult, object]:
        calls.append(True)
        return expected, completion

    monkeypatch.setattr(client, "_completion_with_structured_output", fake_completion)
    result, usage = client.index_page("Demo Page", "- bullet\n")
    assert result.summary == "ok"
    assert usage == {"prompt_tokens": 11, "completion_tokens": 5}
    assert len(calls) == 1
    assert logger.session_prompt_tokens == 11
    assert logger.session_completion_tokens == 5
    assert logger.persistence_failures == 1


def test_log_completion_turn_survives_unwritable_journal(tmp_path: Path) -> None:
    logger = _unwritable_logger(tmp_path)
    client = BaseClient(
        base_url="http://127.0.0.1:9", api_key="test", model="test", token_logger=logger
    )
    completion = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=4, completion_tokens=2))
    usage = client._log_completion_turn(
        completion=completion,
        target_file="Page",
        operation="Concept Indexing",
        prompt="p",
        response="r",
        latency_seconds=0.1,
    )
    assert usage == {"prompt_tokens": 4, "completion_tokens": 2}
    assert logger.session_prompt_tokens == 4
    assert logger.persistence_failures == 1


_JOURNAL_WRITERS = {
    "compression_event": lambda lg: lg.log_compression_event(
        initial_tokens=10,
        post_tokens=5,
        latency_seconds=0.1,
        compression_ratio=0.5,
        messages_before=4,
        messages_after=2,
    ),
    "compression_warning": lambda lg: lg.log_compression_warning("fallback"),
    "daemon_shutdown": lambda lg: lg.log_daemon_shutdown(15),
    "structural_lint_warning": lambda lg: lg.log_structural_lint_warning(
        target_file="Page", message="bad ref"
    ),
}


@pytest.mark.parametrize("writer", sorted(_JOURNAL_WRITERS))
def test_other_journal_writers_are_best_effort(
    writer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logger = _unwritable_logger(tmp_path)
    _JOURNAL_WRITERS[writer](logger)
    _JOURNAL_WRITERS[writer](logger)
    assert logger.persistence_failures == 2
    assert logger.session_prompt_tokens == 0
    assert capsys.readouterr().err.count("ops journal unavailable") == 1


@pytest.mark.parametrize("writer", sorted(_JOURNAL_WRITERS))
def test_other_journal_writers_propagate_graph_policy_error(
    writer: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")

    def refuse() -> None:
        raise GraphReadOnlyError("append_log", reason="injected_policy_violation")

    monkeypatch.setattr(logger, "_prepare_log_append", refuse)
    with pytest.raises(GraphReadOnlyError):
        _JOURNAL_WRITERS[writer](logger)


class _ClosedStream:
    def write(self, _text: str) -> int:
        raise ValueError("I/O operation on closed file.")

    def flush(self) -> None:
        raise ValueError("I/O operation on closed file.")


class _BrokenPipeStream:
    def __init__(self, exc: OSError) -> None:
        self._exc = exc

    def write(self, _text: str) -> int:
        raise self._exc

    def flush(self) -> None:
        raise self._exc


_STDERR_FAULTS: dict[str, Any] = {
    "none": lambda: None,
    "closed": _ClosedStream,
    "broken_pipe": lambda: _BrokenPipeStream(BrokenPipeError(errno.EPIPE, "pipe")),
    "epipe_oserror": lambda: _BrokenPipeStream(OSError(errno.EPIPE, "pipe")),
}


@pytest.mark.parametrize("fault", sorted(_STDERR_FAULTS))
def test_warning_failure_never_escapes(fault: str, tmp_path: Path) -> None:
    import sys

    logger = _unwritable_logger(tmp_path)
    original = sys.stderr
    sys.stderr = _STDERR_FAULTS[fault]()
    try:
        entry = _log(logger)
        _JOURNAL_WRITERS["compression_warning"](logger)
        _log(logger)
    finally:
        sys.stderr = original
    assert entry.prompt_tokens == 7
    assert logger.session_prompt_tokens == 14
    assert logger.session_completion_tokens == 6
    assert logger.persistence_failures == 3


def _post_success_journal_refusal(
    monkeypatch: pytest.MonkeyPatch, logger: TokenLogger
) -> GraphReadOnlyError:
    original = GraphReadOnlyError("append_log", reason="injected_policy_violation")

    def refuse() -> None:
        raise original

    monkeypatch.setattr(logger, "_prepare_log_append", refuse)
    return original


def test_index_page_journal_policy_error_is_not_masked_or_double_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")
    original = _post_success_journal_refusal(monkeypatch, logger)
    client = daemon_llm_client.InstructorLLMClient(
        base_url="http://127.0.0.1:9", api_key="test", model="test", token_logger=logger
    )
    completion = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=11, completion_tokens=5))
    calls: list[bool] = []

    def fake_completion(*args: Any, **kwargs: Any) -> tuple[SemanticIndexResult, object]:
        calls.append(True)
        return SemanticIndexResult(summary="ok"), completion

    monkeypatch.setattr(client, "_completion_with_structured_output", fake_completion)
    with pytest.raises(GraphReadOnlyError) as info:
        client.index_page("Demo Page", "- bullet\n")
    assert info.value is original
    assert len(calls) == 1
    assert logger.session_prompt_tokens == 11
    assert logger.session_completion_tokens == 5


def _path_b_client(
    logger: TokenLogger, monkeypatch: pytest.MonkeyPatch
) -> tuple[BaseClient, list[str]]:
    from src.agent import llm_client as llm_module

    client = BaseClient(
        base_url="http://127.0.0.1:9", api_key="test", model="test", token_logger=logger
    )
    calls: list[str] = []
    completion = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=11, completion_tokens=5))
    parsed = SemanticIndexResult(summary="ok")

    class _Completions:
        def create_with_completion(self, **_kw: Any) -> tuple[SemanticIndexResult, object]:
            calls.append("instructor")
            return parsed, completion

    fake_instructor = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))
    monkeypatch.setattr(instructor, "from_openai", lambda *a, **k: fake_instructor)

    def raw(*_a: Any, **_k: Any) -> tuple[str, object]:
        calls.append("raw")
        return parsed.model_dump_json(), completion

    monkeypatch.setattr(client._structured_engine._client, "_raw_json_completion", raw)
    profile = SimpleNamespace(grammar_capability=llm_module.GrammarCapability.INSTRUCTOR_TOOLS)
    monkeypatch.setattr(client._structured_engine, "probe_backend", lambda: profile)
    return client, calls


def test_path_b_journal_policy_error_is_not_retried_or_double_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")
    original = _post_success_journal_refusal(monkeypatch, logger)
    client, calls = _path_b_client(logger, monkeypatch)
    with pytest.raises(GraphReadOnlyError) as info:
        client._completion_with_structured_output(
            prompt="p",
            response_model=SemanticIndexResult,
            system_prompt="s",
            stateless=True,
            telemetry_target="Page",
            telemetry_operation="Concept Indexing",
        )
    assert info.value is original
    assert calls == ["instructor"]
    assert logger.session_prompt_tokens == 11


def _post_success_journal_oserror(monkeypatch: pytest.MonkeyPatch, logger: TokenLogger) -> OSError:
    original = OSError("journal broken")
    assert original.errno is None

    def broken() -> None:
        raise original

    monkeypatch.setattr(logger, "_prepare_log_append", broken)
    return original


def test_path_b_errnoless_journal_oserror_is_not_retried_or_double_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")
    original = _post_success_journal_oserror(monkeypatch, logger)
    client, calls = _path_b_client(logger, monkeypatch)
    with pytest.raises(OSError) as info:
        client._completion_with_structured_output(
            prompt="p",
            response_model=SemanticIndexResult,
            system_prompt="s",
            stateless=True,
            telemetry_target="Page",
            telemetry_operation="Concept Indexing",
        )
    assert info.value is original
    assert calls == ["instructor"]
    assert logger.session_prompt_tokens == 11
    assert logger.session_completion_tokens == 5


def test_index_page_errnoless_journal_oserror_is_not_masked_or_double_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = TokenLogger(log_path=tmp_path / "ops.log")
    original = _post_success_journal_oserror(monkeypatch, logger)
    client = daemon_llm_client.InstructorLLMClient(
        base_url="http://127.0.0.1:9", api_key="test", model="test", token_logger=logger
    )
    completion = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=11, completion_tokens=5))
    calls: list[bool] = []

    def fake_completion(*args: Any, **kwargs: Any) -> tuple[SemanticIndexResult, object]:
        calls.append(True)
        return SemanticIndexResult(summary="ok"), completion

    monkeypatch.setattr(client, "_completion_with_structured_output", fake_completion)
    with pytest.raises(OSError) as info:
        client.index_page("Demo Page", "- bullet\n")
    assert info.value is original
    assert len(calls) == 1
    assert logger.session_prompt_tokens == 11
    assert logger.session_completion_tokens == 5
