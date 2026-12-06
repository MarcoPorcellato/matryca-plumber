"""False-positive controls for the strengthened Phase A profile."""

import errno
import os
from pathlib import Path

import pytest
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
"""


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
        _LINT.replace("**Issues:** 1", "**Issues:** 0"),
        _LINT.replace("**unresolved**", "**invalid_uuid**"),
    ],
)
def test_linter_rejects_domain_error_as_mcp_success(envelope: str) -> None:
    probe.require_lint(_LINT)
    with pytest.raises(ValueError, match="lint_contract"):
        probe.require_lint(envelope)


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
