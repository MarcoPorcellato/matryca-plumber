"""False-positive controls for the strengthened Phase A profile."""

import errno
import json
import os
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from mcp.server.fastmcp.utilities.func_metadata import func_metadata
from mcp.types import CallToolResult
from scripts import qualify_hermes_mcp_readonly as probe

_BLOCK = """# Block AST excerpt

- **Page:** [[Qualification Alpha]]
- **Block UUID:** `aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa`

```markdown
- phasexylophone north archive
  id:: aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa
```
"""

_LINT = """# Block reference lint (`((uuid))`)

- **Pages scanned:** 3
- **Distinct block nodes indexed:** 5
- **Block refs parsed:** 1
- **Issues:** 1

## Findings

- `pages/Qualification Alpha.md` — `((cccccccc-cccc-4ccc-8ccc-cccccccccccc))` — **unresolved**

_Note: structural lint via `LogseqGraph.get_broken_references()`; journals and non-indexed """
_LINT += "paths follow parser discovery rules._"

_REGEX = """# Regex search (pages/)

- **Graph:** `/qualification-graph`
- **Pattern:** `\\bphasexylophone\\b`
- **Hits (cap 50):** 1

- `pages/Qualification Alpha.md`:1 — - phasexylophone north archive

"""

_MCP_SUCCESS = {
    "content": [{"type": "text", "text": _REGEX}],
    "structuredContent": {"result": _REGEX},
    "isError": False,
}
_HERMES_SUCCESS = {"result": _REGEX, "structuredContent": {"result": _REGEX}}


def test_positive_mcp_contract_matches_fastmcp_conversion() -> None:
    # The pinned search and lint registrations use this return annotation.
    def report() -> str | dict[str, Any]:
        return _REGEX

    content, structured = func_metadata(report).convert_result(report())
    sent = CallToolResult(content=content, structuredContent=structured, isError=False)
    observed = CallToolResult.model_validate(sent.model_dump(by_alias=True, exclude_none=True))
    assert probe.require_mcp_text(observed) == _REGEX


@pytest.mark.parametrize(
    "false_block",
    [
        _BLOCK.replace(
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        ),
        _BLOCK.replace("[[Qualification Alpha]]", "[[Qualification Decoy]]"),
        _BLOCK.replace("\n```\n", "\n- Another sibling block\n```\n"),
        "- phasexylophone north archive\n- Another sibling block\n",
    ],
)
def test_block_oracle_rejects_wrong_identity_or_whole_page(false_block: str) -> None:
    probe.require_block(_BLOCK)
    with pytest.raises(ValueError, match="block_contract"):
        probe.require_block(false_block)


@pytest.mark.parametrize(
    "envelope",
    [
        '{"ok":false,"code":"graph_read_only"}',
        '{"ok":false,"code":"unexpected_error"}',
        "Error running block_refs",
        _LINT + "\nError running block_refs",
        _LINT + "\nExtra prose",
        _LINT.replace("**Pages scanned:** 3", "**Pages scanned:** 2"),
        _LINT.replace("**Distinct block nodes indexed:** 5", "**Distinct block nodes indexed:** 6"),
        _LINT.replace("**Issues:** 1", "**Issues:** 0"),
        _LINT.replace("**unresolved**", "**invalid_uuid**"),
    ],
)
def test_linter_rejects_domain_error_as_mcp_success(envelope: str) -> None:
    probe.require_lint(_LINT)
    with pytest.raises(ValueError, match="lint_contract"):
        probe.require_lint(envelope)


@pytest.mark.parametrize(
    "response",
    [
        json.dumps({"ok": False, "error": _REGEX}),
        _REGEX + "unexpected trailing text",
        _REGEX + "- `pages/Unrelated.md`:3 — additional hit\n",
        _REGEX.replace("cap 50):** 1", "cap 50):** 2"),
        _REGEX.replace("`/qualification-graph`", "`/wrong-source`"),
    ],
)
def test_regex_rejects_error_containing_expected_hit_and_extra_content(response: str) -> None:
    probe.require_regex(_REGEX)
    with pytest.raises(ValueError, match="regex_contract"):
        probe.require_regex(response)


@pytest.mark.parametrize(
    "additions",
    [
        {"isError": True},
        {"structuredContent": {"error": "contradiction"}},
        {"structuredContent": {"result": _REGEX, "error": None}},
        {"structuredContent": {"result": "different text"}},
        {"_meta": {"mcp/internal": "must not disappear"}},
        {"structuredContent": None},
        {"error": None},
        {"is_error": True},
        {"content": [{"type": "text", "text": _REGEX}, {"type": "text", "text": ""}]},
        {"content": [{"type": "text", "text": _REGEX, "error": "hidden"}]},
        {"content": [{"type": "text", "text": _REGEX, "annotations": None}]},
    ],
)
def test_mcp_sdk_envelope_rejects_additional_or_contradictory_content(
    additions: dict[str, object],
) -> None:
    assert probe.require_mcp_text(CallToolResult.model_validate(_MCP_SUCCESS)) == _REGEX
    with pytest.raises(ValueError, match="mcp_result_envelope"):
        probe.require_mcp_text(CallToolResult.model_validate({**_MCP_SUCCESS, **additions}))


@pytest.mark.parametrize(
    "response",
    [
        json.dumps({**_HERMES_SUCCESS, "error": None}),
        json.dumps({**_HERMES_SUCCESS, "ok": False}),
        json.dumps({**_HERMES_SUCCESS, "structuredContent": {"result": "conflict"}}),
        json.dumps({**_HERMES_SUCCESS, "_meta": {}}),
        json.dumps({**_HERMES_SUCCESS, "result": _REGEX + "ignored tail"}),
        '{"result": "hidden", ' + json.dumps(_HERMES_SUCCESS)[1:],
        json.dumps({"result": _REGEX}),
    ],
)
def test_hermes_rejects_additions_duplicate_and_normalization_change(response: str) -> None:
    assert probe.require_hermes_text(json.dumps(_HERMES_SUCCESS), _REGEX) == _REGEX
    with pytest.raises(ValueError, match="hermes_result_envelope"):
        probe.require_hermes_text(response, _REGEX)


@pytest.mark.parametrize("observations", [0, 1, 2])
def test_hermes_reply_requires_exactly_one_preserved_pre_renderer_result(observations: int) -> None:
    handlers = ModuleType("test_handlers")
    response = json.dumps(_HERMES_SUCCESS)
    handlers.__dict__["_render_call_tool_result"] = lambda *_args: response
    result = CallToolResult.model_validate(_MCP_SUCCESS)

    def dispatch() -> str:
        for _ in range(observations):
            handlers._render_call_tool_result(result, "plumber_phase_a", [])
        return response

    if observations == 1:
        assert probe._checked_hermes_reply(handlers, dispatch) == _REGEX
    else:
        with pytest.raises(ValueError, match="hermes_result_envelope"):
            probe._checked_hermes_reply(handlers, dispatch)


def test_write_sentinel_rejects_a_writable_directory(tmp_path: Path) -> None:
    path = tmp_path / "synthetic-sentinel"
    path.write_bytes(b"synthetic\n")
    with pytest.raises(ValueError, match="sentinel_writable"):
        probe.require_write_denied(path)
    assert path.read_bytes() == b"synthetic\n"


def test_access_denial_does_not_substitute_for_read_only_mount(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def deny(*_args: object) -> int:
        raise OSError(errno.EACCES, "synthetic")

    monkeypatch.setattr(os, "open", deny)
    with pytest.raises(ValueError, match="sentinel_not_erofs"):
        probe.require_write_denied(tmp_path / "synthetic-sentinel")
