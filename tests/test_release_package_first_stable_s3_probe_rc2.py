"""Exercise the installed-state probe's real CLI version choices offline."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_PROBE = (
    Path(__file__).resolve().parents[1] / "scripts/release_qualification/first_stable_s3_probe.py"
)


@pytest.mark.parametrize("version", ["2.0.0", "2.1.0a4", "2.1.0rc2"])
def test_real_probe_parser_accepts_rc2_and_baselines(tmp_path: Path, version: str) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(_PROBE),
            "--expected-version",
            version,
            "--prefix",
            str(tmp_path / "missing-prefix"),
            "--fixture",
            str(tmp_path / "missing-fixture.md"),
        ],
        cwd=tmp_path,
        env={"PATH": os.defpath},
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0
    assert b"invalid choice" not in completed.stderr


def test_real_probe_parser_rejects_superseded_rc1_before_probe(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(_PROBE),
            "--expected-version",
            "2.1.0rc1",
            "--prefix",
            str(tmp_path / "missing-prefix"),
            "--fixture",
            str(tmp_path / "missing-fixture.md"),
        ],
        cwd=tmp_path,
        env={"PATH": os.defpath},
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode == 2
    assert b"invalid choice: '2.1.0rc1'" in completed.stderr
