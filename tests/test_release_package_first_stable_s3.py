"""Offline regressions for the public RC installation qualification."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from argparse import Namespace
from copy import deepcopy
from errno import ENOENT
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml


@pytest.mark.parametrize(
    ("target", "case", "builder", "historic"),
    [
        ("unknown-platform", "clean-wheel", False, False),
        ("linux-x86_64", "clean-wheel", True, False),
        ("linux-x86_64", "clean-sdist", False, False),
        ("linux-x86_64", "clean-wheel", True, False),
        ("linux-x86_64", "from-stable", False, False),
        ("linux-x86_64", "from-alpha", False, False),
        ("linux-aarch64", "clean-sdist", True, False),
        ("linux-x86_64", "clean-sdist", True, True),
    ],
)
def test_case_rejects_unadmitted_work(
    target: str, case: str, builder: bool, historic: bool
) -> None:
    from scripts.release_qualification.first_stable_s3 import select_case

    with pytest.raises(ValueError):
        select_case(
            target,
            case,
            Path("/builder") if builder else None,
            Path("/historic") if historic else None,
        )


@pytest.mark.parametrize(
    ("target", "case", "builder", "historic", "expected"),
    [
        ("linux-x86_64", "clean-wheel", False, False, ("wheel", None)),
        ("linux-x86_64", "clean-sdist", True, False, ("sdist", None)),
        ("macos-arm64", "clean-sdist", True, False, ("sdist", None)),
        ("macos-arm64", "clean-wheel", False, False, ("wheel", None)),
        ("macos-arm64", "from-stable", False, True, ("wheel", "2.0.0")),
        ("macos-arm64", "from-alpha", False, True, ("wheel", "2.1.0a4")),
        ("linux-x86_64", "from-stable", False, True, ("wheel", "2.0.0")),
        ("linux-x86_64", "from-alpha", False, True, ("wheel", "2.1.0a4")),
    ],
)
def test_case_catalog(
    target: str, case: str, builder: bool, historic: bool, expected: tuple[str, str | None]
) -> None:
    from scripts.release_qualification.first_stable_s3 import select_case

    assert (
        select_case(
            target,
            case,
            Path("/builder") if builder else None,
            Path("/historic") if historic else None,
        )
        == expected
    )


def test_historical_lock_projects_only_native_hashed_closure() -> None:
    from scripts.release_qualification.first_stable_s3 import historical_dependencies

    signed_hash = "sha256:" + "c" * 64
    export = (
        f'Example_Name==1.2; sys_platform == "linux" --hash={signed_hash}\n'
        f'Example_Name==1.1; sys_platform == "darwin" --hash={signed_hash}\n'
    )
    assert historical_dependencies(export, "linux-x86_64") == {"example-name": "1.2"}


def test_sdist_case_records_exact_wheel_install_operations() -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _case_operations,
    )

    operations = _case_operations(None)
    assert operations[3:5] == ["install-locked-closure", "install-exact-wheel"]


@pytest.mark.parametrize(
    "lines",
    [
        ["other>=1 --hash=HASH"],
        ["other @ https://example.invalid/a --hash=HASH"],
        ["other==1"],
        ["other==1 --hash=HASH", "Other==1 --hash=HASH"],
        ['other==1; platform_release == "custom" --hash=HASH'],
        ["matryca-plumber==1 --hash=HASH"],
        ['other==1; sys_platform == "win32" --hash=HASH'],
    ],
)
def test_historical_lock_rejects_unbound_missing_or_duplicate_entries(lines: list[str]) -> None:
    from scripts.release_qualification.first_stable_s3 import historical_dependencies

    with pytest.raises(ValueError):
        historical_dependencies(
            "\n".join(lines).replace("HASH", "sha256:" + "c" * 64), "linux-x86_64"
        )


def test_rollback_requires_exact_plumber_and_parser_record_restoration() -> None:
    from scripts.release_qualification.first_stable_s3 import require_restored_records

    before = ("a" * 64, "b" * 64)
    require_restored_records(before, before)
    for different in (("e" * 64, before[1]), (before[0], "e" * 64)):
        with pytest.raises(ValueError, match="RECORD"):
            require_restored_records(before, different)


def test_host_admission_requires_protected_rc2_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.release_qualification import first_stable_s3 as s3
    from scripts.release_qualification.first_stable_host import PINS

    runtime = tmp_path / "a" / "b" / "c" / "bin" / "python"
    runtime.parent.mkdir(parents=True)
    runtime.write_bytes(b"native python fixture")
    startup = runtime.parents[3] / "startup.json"
    startup.write_text(
        json.dumps(
            {
                "archive_sha256": PINS["linux-x86_64", "3.12.16"].sha256,
                "implementation": "CPython",
                "platform": "linux-x86_64",
                "version": "3.12.16",
                "executable_sha256": "a" * 64,
                "cleanup": "verified",
            }
        ),
        encoding="ascii",
    )
    monkeypatch.setattr(s3, "_hash", lambda _path: "a" * 64)
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("platform.machine", lambda: "x86_64")
    env = {
        "RUNNER_ENVIRONMENT": "github-hosted",
        "GITHUB_REPOSITORY": "MarcoPorcellato/matryca-plumber",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/qualification/s3-public-rc2",
        "GITHUB_REF_PROTECTED": "true",
        "GITHUB_WORKFLOW_SHA": "b" * 40,
        "GITHUB_SHA": "b" * 40,
        "SELECTED_VERIFIER": "b" * 40,
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_RUN_ID": "10",
    }
    monkeypatch.setattr("os.environ", env)

    assert s3._admit_host("linux-x86_64", runtime)["platform"] == "linux-x86_64"

    env["GITHUB_REF"] = "refs/heads/main"
    with pytest.raises(ValueError, match="selected native hosted first attempt"):
        s3._admit_host("linux-x86_64", runtime)
    env["GITHUB_REF"] = "refs/heads/qualification/s3-public-rc2"
    env["GITHUB_REF_PROTECTED"] = "false"
    with pytest.raises(ValueError, match="selected native hosted first attempt"):
        s3._admit_host("linux-x86_64", runtime)
    env["GITHUB_REF_PROTECTED"] = "true"
    env.pop("SELECTED_VERIFIER")
    with pytest.raises(ValueError, match="selected native hosted first attempt"):
        s3._admit_host("linux-x86_64", runtime)
    env["SELECTED_VERIFIER"] = "c" * 40
    with pytest.raises(ValueError, match="selected native hosted first attempt"):
        s3._admit_host("linux-x86_64", runtime)


@pytest.mark.parametrize("invalid_report", [False, True])
def test_macos_report_admission_uses_four_case_order(tmp_path: Path, invalid_report: bool) -> None:
    from scripts.release_qualification.first_stable_host import PINS
    from scripts.release_qualification.first_stable_s3 import _S3_TOOLCHAIN_PINS, verify_reports

    executable_sha256, uv_sha256 = _S3_TOOLCHAIN_PINS["macos-arm64"]

    reports = tmp_path / "reports"
    reports.mkdir()
    case = "clean-sdist" if invalid_report else "clean-wheel"
    report = {
        "schema_version": 1,
        "producer_commit": "313b0ae42152830f211ee01738b7a4c2fdb5c704",
        "producer_tree": "bae2271ef2c080df83b57b0bac0d9612fc586bc0",
        "producer_tag": "v2.1.0-rc.2",
        "producer_tag_object": "a65cb89bbf07bf2fe1792c223bb260b205477975",
        "producer_publication_run": 49119276322,
        "target": "macos-arm64",
        "case": case,
        "kind": "sdist" if case == "clean-sdist" else "wheel",
        "verifier_commit": "a" * 40,
        "run_id": 10,
        "run_attempt": 1,
        "runtime": {
            "archive_sha256": PINS["macos-arm64", "3.12.16"].sha256,
            "implementation": "CPython",
            "platform": "macos-arm64",
            "version": "3.12.16",
            "executable_sha256": executable_sha256,
            "cleanup": "verified",
        },
        "uv_sha256": uv_sha256,
        "result": "FAIL",
        "stage": "installer-version",
        "failure_class": "ValueError",
        "operations": [
            {
                "name": "installer-version",
                "exit": 1,
                "cleanup": "verified",
                "stdout_sha256": hashlib.sha256(b"synthetic installer probe failure\n").hexdigest(),
            }
        ],
        "stages": {},
    }
    (reports / f"{case}.json").write_text(json.dumps(report), encoding="ascii")

    if invalid_report:
        with pytest.raises(ValueError, match="partial run order"):
            verify_reports(reports, "macos-arm64", "failure", "a" * 40, 10)
    else:
        verify_reports(reports, "macos-arm64", "failure", "a" * 40, 10)


@pytest.mark.parametrize("selected", [None, "b" * 40])
def test_reports_reject_missing_or_mismatched_selected_verifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, selected: str | None
) -> None:
    from scripts.release_qualification import first_stable_s3 as s3

    env = {"GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "10"}
    if selected is not None:
        env["SELECTED_VERIFIER"] = selected
    monkeypatch.setattr("os.environ", env)
    called = False

    def should_not_verify(*_args: object, **_kwargs: object) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(s3, "verify_reports", should_not_verify)
    assert (
        s3._reports_main(
            [
                "--target",
                "macos-arm64",
                "--reports",
                str(tmp_path / "absent"),
                "--outcome",
                "failure",
            ]
        )
        == 1
    )
    assert not called


def test_hosted_workflow_cannot_run_automatically_or_publish() -> None:
    definition = Path(__file__).resolve().parents[1] / ".github/workflows/s3-public-rc1.yml"
    workflow = yaml.load(definition.read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert {key: job["runs-on"] for key, job in jobs.items()} == {
        "linux": "ubuntu-24.04",
        "macos": "macos-15",
    }
    for job in jobs.values():
        assert job["permissions"] == {"contents": "read"}
        assert "environment" not in job
        for step in job["steps"]:
            action = step.get("uses")
            if action is not None:
                name, pin = action.split("@")
                assert name in {
                    "actions/checkout",
                    "actions/setup-python",
                    "actions/upload-artifact",
                }
                assert len(pin) == 40 and all(digit in "0123456789abcdef" for digit in pin)
            if action and action.startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] == "false"


@pytest.mark.parametrize("target", ["linux-x86_64", "macos-arm64"])
@pytest.mark.parametrize(
    "failure",
    [
        "safe-child",
        "unsafe-child",
        "os-error",
        "valid-signal",
        "invalid-signal",
        "wrong-failure-class",
    ],
)
def test_case_persists_filtered_public_fetch_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, failure: str
) -> None:
    from scripts.release_qualification import first_stable_s3 as s3
    from scripts.release_qualification import sdist_build
    from scripts.release_qualification.first_stable_host import PINS

    root = tmp_path.resolve()
    uv_sha256 = s3._S3_TOOLCHAIN_PINS[target][1]
    uv = root / "uv"
    uv.write_bytes(b"installer")
    monkeypatch.setattr(
        os,
        "environ",
        {
            "RUNNER_TEMP": str(root),
            "GITHUB_SHA": "a" * 40,
            "GITHUB_RUN_ID": "10",
            "GITHUB_RUN_ATTEMPT": "1",
            "S3_UV_SHA256": uv_sha256,
        },
    )
    monkeypatch.setattr(s3, "_hash", lambda _path: uv_sha256)
    monkeypatch.setattr(os, "umask", lambda _mode: 0)
    monkeypatch.setattr(s3, "_disk", lambda _root: None)
    monkeypatch.setattr(
        s3,
        "_admit_host",
        lambda target, _runtime: {
            "archive_sha256": PINS[target, "3.12.16"].sha256,
            "implementation": "CPython",
            "platform": target,
            "version": "3.12.16",
            "executable_sha256": s3._S3_TOOLCHAIN_PINS[target][0],
            "cleanup": "verified",
        },
    )
    monkeypatch.setattr(s3, "require_source", lambda *_args: None)
    calls = []

    def stopped(command: list[str], **_options: object) -> SimpleNamespace:
        if command == [str(uv), "--version"]:
            return SimpleNamespace(returncode=0, stdout=b"uv 0.12.19")
        calls.append(command)
        assert "alpha-public-fetch" in command
        if failure == "os-error":
            raise FileNotFoundError(ENOENT, "token=do-not-keep", "/private/host-path")
        child = _fetch_failure()
        if failure == "unsafe-child":
            child["message"] = "token=do-not-keep"
        return SimpleNamespace(returncode=1, stdout=json.dumps(child).encode())

    monkeypatch.setattr(sdist_build, "_run_bounded", stopped)
    reports = root / "reports"
    reports.mkdir()
    output = reports / "clean-wheel.json"
    with pytest.raises((ValueError, OSError)):
        s3.qualify(
            Namespace(
                target=target,
                case="clean-wheel",
                source=root / "producer",
                builder=None,
                baseline_source=None,
                uv=uv,
                runtime=root / "python",
                work=root / "work",
                output=output,
            )
        )
    row = json.loads(output.read_bytes())
    assert len(calls) == 1
    assert row["result"] == "FAIL"
    assert row["stage"] == "public-acquisition"
    expected_failure = (
        _fetch_failure()
        if failure in {"safe-child", "valid-signal", "invalid-signal", "wrong-failure-class"}
        else {
            **_fetch_failure(),
            "cause_type": None,
            "http_status": None,
            "message": "Error details redacted.",
        }
    )
    if failure == "os-error":
        expected_failure.update(error_type="FileNotFoundError", errno=ENOENT)
    assert row["acquisition_diagnostic"] == {
        "step": "github-fetch",
        "asset": "binding.json",
        "returncode": None if failure == "os-error" else 1,
        "failure": expected_failure,
    }
    assert row["stages"] == {}
    assert b"do-not-keep" not in output.read_bytes()
    assert b"/private/host-path" not in output.read_bytes()
    if failure in {"valid-signal", "invalid-signal"}:
        lower_bound = -64 if target == "linux-x86_64" else -31
        row["acquisition_diagnostic"]["returncode"] = (
            lower_bound if failure == "valid-signal" else lower_bound - 1
        )
    if failure == "wrong-failure-class":
        row["failure_class"] = "OSError"
    if failure in {"invalid-signal", "wrong-failure-class"}:
        output.write_text(json.dumps(row), encoding="ascii")
        with pytest.raises(ValueError):
            s3.verify_reports(reports, target, "failure", "a" * 40, 10)
    else:
        s3.verify_reports(reports, target, "failure", "a" * 40, 10)


def _fetch_failure() -> dict[str, object]:
    return {
        "schema_version": 1,
        "error_type": "ValueError",
        "cause_type": "HTTPError",
        "message": "Public redirect limit or HTTP failure.",
        "http_status": 403,
        "errno": None,
    }


@pytest.mark.skipif(os.name == "nt", reason="Hosted S3 report shell runs only on POSIX")
@pytest.mark.parametrize(
    ("outcome", "mutation", "allowed"),
    [
        ("success", None, True),
        ("success", "wrong-run", False),
        ("success", "unsafe-link", False),
        ("success", "case-failed", False),
        ("failure", "case-failed", True),
        ("failure", "incomplete-final-failure", False),
        ("failure", "incomplete-rollback-evidence", False),
        ("failure", "restored-record-mismatch", False),
        ("failure", "rollback-record-mismatch", True),
        ("failure", "early-binding", False),
        ("failure", "early-sdist-build", False),
        ("failure", "early-installed-receipt", False),
        ("failure", "impossible-stage", False),
        ("failure", "untrusted-failure-class", False),
        ("failure", "arbitrary-fail-evidence", False),
        ("success", "missing", False),
        ("success", "incomplete-evidence", False),
        ("success", "wrong-producer", False),
        ("success", "wrong-cleanup", False),
        ("success", "no-sdist-builder", False),
        ("success", "incomplete-builder-descriptor", False),
        ("success", "wrong-builder-python", False),
        ("success", "sensitive-field", False),
        ("success", "installed-schema-bool", False),
        ("success", "installed-generator", False),
        ("success", "nested-inventory-value", False),
        ("success", "missing-captured-digest", False),
        ("failure", "acquisition-diagnostic", True),
        ("failure", "git-source-status-error", False),
        ("failure", "ignored-nested-source", False),
        ("failure", "acquisition-unsafe-message", False),
        ("failure", "acquisition-wrong-asset", False),
        ("failure", "acquisition-wrong-stage", False),
        ("failure", "acquisition-wrong-code", False),
        ("success", "acquisition-spoofed-success", False),
    ],
)
def test_workflow_checks_real_report_before_upload(
    tmp_path: Path, outcome: str, mutation: str | None, allowed: bool
) -> None:
    definition = Path(__file__).resolve().parents[1] / ".github/workflows/s3-public-rc1.yml"
    workflow = yaml.load(definition.read_text(), Loader=yaml.BaseLoader)
    script = next(
        step["run"] for step in workflow["jobs"]["macos"]["steps"] if step.get("id") == "reports"
    )
    reports = tmp_path / "s3-reports"
    reports.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(checkout),
            "-c",
            "user.name=S3 test",
            "-c",
            "user.email=s3-test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "synthetic verifier",
        ],
        check=True,
    )
    sha = subprocess.check_output(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True
    ).strip()
    real_git = shutil.which("git")
    assert real_git is not None
    from scripts.release_qualification.first_stable_s3_inputs import BASELINES, RC_COMMIT, RC_TREE

    source_refs = {
        "s3-producer": {"HEAD": RC_COMMIT, "HEAD^{tree}": RC_TREE},
        "s3-stable-source": {
            "HEAD": BASELINES["2.0.0"].commit,
            "HEAD^{tree}": BASELINES["2.0.0"].tree,
        },
        "s3-alpha-source": {
            "HEAD": BASELINES["2.1.0a4"].commit,
            "HEAD^{tree}": BASELINES["2.1.0a4"].tree,
        },
    }
    fake_bin = tmp_path / "fixture-bin"
    fake_bin.mkdir()
    git_shim = fake_bin / "git"
    git_shim.write_text(
        "#!"
        + sys.executable
        + "\n"
        + "import os, subprocess, sys\n"
        + f"REAL_GIT = {real_git!r}\n"
        + f"SOURCE_REFS = {source_refs!r}\n"
        + "args = sys.argv[1:]\n"
        + "if len(args) >= 3 and args[0] == '-C' and args[1] in SOURCE_REFS:\n"
        + "    source, command = args[1], args[2]\n"
        + "    if command == 'rev-parse' and len(args) == 4 and args[3] in SOURCE_REFS[source]:\n"
        + "        print(SOURCE_REFS[source][args[3]])\n"
        + "        raise SystemExit(0)\n"
        + "    if command == 'status':\n"
        + "        required = {'--porcelain', '--ignored=matching', '--untracked-files=all'}\n"
        + "        if not required.issubset(args):\n"
        + "            raise SystemExit(125)\n"
        + "        if os.environ.get('S3_TEST_SOURCE_STATUS_ERROR') == source:\n"
        + "            raise SystemExit(17)\n"
        + "        if os.environ.get('S3_TEST_SOURCE_STATUS_DIRTY') == source:\n"
        + "            print('!! nested/ignored/.fixture')\n"
        + "        raise SystemExit(0)\n"
        + "raise SystemExit(subprocess.call([REAL_GIT, *args]))\n",
        encoding="utf-8",
    )
    git_shim.chmod(0o755)
    from scripts.release_qualification.first_stable_s3 import _EXPORT, _FIXTURE_SHA
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    binding = json.loads(_RC_BINDING.to_json())
    rows = {
        case: _example_case_report(case, sha, binding, _EXPORT, _FIXTURE_SHA)
        for case in ("clean-wheel", "clean-sdist", "from-stable", "from-alpha")
    }
    for case, row in rows.items():
        if case == "from-alpha" and mutation == "missing":
            continue
        if case == "from-alpha" and mutation == "unsafe-link":
            outside = tmp_path / "outside.json"
            outside.write_text("{}", encoding="ascii")
            (reports / f"{case}.json").symlink_to(outside)
            continue
        (reports / f"{case}.json").write_text(json.dumps(row), encoding="ascii")
    row = (
        rows["clean-sdist"]
        if mutation
        in {
            "no-sdist-builder",
            "incomplete-builder-descriptor",
            "wrong-builder-python",
            "sensitive-field",
        }
        else rows["clean-wheel"]
        if mutation and mutation.startswith("acquisition-")
        else rows["from-alpha"]
    )
    if mutation != "missing" and mutation != "unsafe-link":
        report = reports / ("clean-sdist.json" if row is rows["clean-sdist"] else "from-alpha.json")
        if mutation == "case-failed":
            row["result"] = "FAIL"
            row["stage"] = "rc2-dependency-check"
            row["failure_class"] = "ValueError"
            failed_operation = next(
                index
                for index, event in enumerate(row["operations"])
                if event["name"] == row["stage"]
            )
            row["operations"] = row["operations"][: failed_operation + 1]
            row["operations"][-1]["exit"] = 1
            row["stages"].pop("rc2", None)
            row["stages"].pop("rollback", None)
            del row["installed_rc2"]
            row.pop("baseline_restored", None)
        if mutation == "incomplete-final-failure":
            row["result"] = "FAIL"
            row["stage"] = "final-integrity"
            row["failure_class"] = "ValueError"
        if mutation == "incomplete-rollback-evidence":
            row["result"] = "FAIL"
            row["stage"] = "rollback-nested-read"
            row["failure_class"] = "ValueError"
            row["stages"] = {}
            for name in (
                "binding",
                "locked_export_sha256",
                "profile_sha256",
                "baseline",
                "baseline_restored",
                "installed_rc2",
            ):
                row.pop(name, None)
        if mutation == "restored-record-mismatch":
            row["result"] = "FAIL"
            row["stage"] = "rollback-nested-read"
            row["failure_class"] = "ValueError"
            row["stages"]["rollback"]["parser_record_sha256"] = "a" * 64
            _bind_probe_digests(row)
        if mutation == "rollback-record-mismatch":
            row["result"] = "FAIL"
            row["stage"] = "rollback-nested-read"
            row["failure_class"] = "ValueError"
            row["stages"]["rollback"]["parser_record_sha256"] = "a" * 64
            row.pop("baseline_restored")
            _bind_probe_digests(row)
        if mutation == "early-binding":
            row["result"] = "FAIL"
            row["stage"] = "installer-version"
            row["failure_class"] = "ValueError"
            row["operations"] = []
        if mutation == "early-sdist-build":
            row = rows["clean-sdist"]
            report = reports / "clean-sdist.json"
            row["result"] = "FAIL"
            row["stage"] = "new-venv"
            row["failure_class"] = "ValueError"
            row["operations"] = row["operations"][:2]
        if mutation == "early-installed-receipt":
            row["result"] = "FAIL"
            row["stage"] = "rc2-nested-read"
            row["failure_class"] = "ValueError"
            nested_index = next(
                index
                for index, event in enumerate(row["operations"])
                if event["name"] == row["stage"]
            )
            row["operations"] = row["operations"][: nested_index + 1]
            row["operations"][-1]["exit"] = 1
            row["stages"].pop("rc2", None)
            row["stages"].pop("rollback", None)
            row.pop("baseline_restored", None)
        if mutation == "impossible-stage":
            row["result"] = "FAIL"
            row["stage"] = "admission"
            row["failure_class"] = "ValueError"
        if mutation == "untrusted-failure-class":
            row["result"] = "FAIL"
            row["stage"] = "final-integrity"
            row["failure_class"] = "KeyboardInterrupt"
        if mutation == "arbitrary-fail-evidence":
            row["result"] = "FAIL"
            row["stage"] = "final-integrity"
            row["failure_class"] = "ValueError"
            row["binding"]["source_tree"] = "d" * 40
        if mutation == "wrong-run":
            row["run_id"] = 11
        if mutation == "incomplete-evidence":
            del row["installed_rc2"]
        if mutation == "wrong-producer":
            row["producer_commit"] = "c" * 40
        if mutation == "wrong-cleanup":
            row["runtime"]["cleanup"] = "uncertain"
        if mutation == "no-sdist-builder":
            del row["sdist_build"]
        if mutation == "incomplete-builder-descriptor":
            del row["sdist_build"]["descriptor"]["python_executable_sha256"]
        if mutation == "wrong-builder-python":
            row["sdist_build"]["provisioning"]["environment"]["python_executable_sha256"] = "a" * 64
        if mutation == "sensitive-field":
            row["stages"]["rc2"]["stderr"] = "/Users/fixture/secret"
        if mutation == "installed-schema-bool":
            row["installed_rc2"]["installed"]["schema_version"] = True
        if mutation == "installed-generator":
            row["installed_rc2"]["installed"]["build_generator"] = {
                "name": "untrusted-generator",
                "version": "84.1.0",
            }
        if mutation == "nested-inventory-value":
            row["stages"]["rollback"]["inventory"]["unexpected-package"] = {"version": "1.0"}
        if mutation == "missing-captured-digest":
            row["operations"][0]["stdout_sha256"] = None
        if mutation and mutation.startswith("acquisition-"):
            for name in tuple(row):
                if name not in {
                    "schema_version",
                    "producer_commit",
                    "producer_tree",
                    "producer_tag",
                    "producer_tag_object",
                    "producer_publication_run",
                    "target",
                    "case",
                    "kind",
                    "verifier_commit",
                    "run_id",
                    "run_attempt",
                    "runtime",
                    "uv_sha256",
                    "stage",
                    "operations",
                    "stages",
                }:
                    del row[name]
            row["result"] = "FAIL"
            row["stage"] = "public-acquisition"
            row["failure_class"] = "ValueError"
            row["operations"] = [
                {
                    "name": "installer-version",
                    "exit": 0,
                    "cleanup": "verified",
                    "stdout_sha256": "e" * 64,
                }
            ]
            row["stages"] = {}
            row["acquisition_diagnostic"] = {
                "step": "github-fetch",
                "asset": "binding.json",
                "returncode": 1,
                "failure": _fetch_failure(),
            }
            if mutation == "acquisition-unsafe-message":
                row["acquisition_diagnostic"]["failure"]["message"] = "token=do-not-keep"
            if mutation == "acquisition-wrong-asset":
                row["acquisition_diagnostic"]["asset"] = "arbitrary.txt"
            if mutation == "acquisition-wrong-stage":
                row["stage"] = "rc-export"
            if mutation == "acquisition-wrong-code":
                row["acquisition_diagnostic"]["returncode"] = True
            if mutation == "acquisition-spoofed-success":
                row["result"] = "PASS"
                row["stage"] = "final-integrity"
                del row["failure_class"]
            report = reports / "clean-wheel.json"
            for later in ("clean-sdist", "from-stable", "from-alpha"):
                (reports / f"{later}.json").unlink(missing_ok=True)
        report.write_text(json.dumps(row), encoding="ascii")
    completed = subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-c", script],
        cwd=checkout,
        env={
            "PATH": str(fake_bin) + os.pathsep + os.defpath,
            "S3_TOOLS": sys.executable,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "S3_ROOT": str(tmp_path),
            "TARGET": "macos-arm64",
            "GITHUB_SHA": sha,
            "SELECTED_VERIFIER": sha,
            "GITHUB_RUN_ID": "10",
            "CASES_OUTCOME": outcome,
            "S3_TEST_SOURCE_STATUS_ERROR": (
                "s3-producer" if mutation == "git-source-status-error" else ""
            ),
            "S3_TEST_SOURCE_STATUS_DIRTY": (
                "s3-producer" if mutation == "ignored-nested-source" else ""
            ),
        },
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert (completed.returncode == 0) is allowed, completed.stderr


def _operation_event(name: str, *, exit_code: int = 0) -> dict[str, Any]:
    captured = name == "installer-version" or name.endswith(("-inventory", "-nested-read"))
    return {
        "name": name,
        "exit": exit_code,
        "cleanup": "verified",
        "stdout_sha256": "e" * 64 if captured else None,
    }


def _bind_probe_digests(row: dict[str, Any]) -> None:
    from scripts.release_qualification.first_stable_s3 import _probe_stdout_sha256

    for event in row["operations"]:
        if not event["name"].endswith("-nested-read"):
            continue
        stage_name = event["name"][: -len("-nested-read")]
        stage = row["stages"].get(stage_name)
        if stage is not None:
            event["stdout_sha256"] = _probe_stdout_sha256(stage)


def _baseline_inventory(baseline: str, current_packages: list[dict[str, str]]) -> dict[str, str]:
    from scripts.release_qualification.first_stable_s3 import _BASELINE_INVENTORY_PINS

    dependencies = {item["name"]: item["version"] for item in current_packages}
    if baseline == "2.0.0":
        dependencies.update(
            {
                "aiohttp": "3.14.3",
                "anyio": "4.13.0",
                "certifi": "2026.5.20",
                "gitpython": "3.1.58",
                "instructor": "1.12.0",
                "logseq-matryca-parser": "1.7.1",
                "mcp": "1.28.1",
                "multidict": "6.7.1",
                "openai": "1.109.1",
                "pyjwt": "2.13.0",
                "urllib3": "2.7.0",
                "yarl": "1.24.2",
            }
        )
        dependencies.update(
            {
                "cfgv": "3.5.0",
                "diskcache": "5.6.3",
                "distlib": "0.4.0",
                "filelock": "3.29.0",
                "identify": "2.6.19",
                "nodeenv": "1.10.0",
                "platformdirs": "4.9.6",
                "pre-commit": "4.6.0",
                "python-discovery": "1.3.1",
                "virtualenv": "21.3.3",
            }
        )
    else:
        dependencies["logseq-matryca-parser"] = "1.9.0"
    pairs = sorted(dependencies.items())
    for count, expected_sha256 in _BASELINE_INVENTORY_PINS[baseline].values():
        observed_sha256 = hashlib.sha256(
            json.dumps(pairs, separators=(",", ":")).encode()
        ).hexdigest()
        assert len(pairs) == count
        assert observed_sha256 == expected_sha256
    return {"matryca-plumber": baseline, **dict(pairs)}


def _example_sdist_report(
    sha: str, binding: dict[str, Any], export: str, fixture: str
) -> dict[str, Any]:
    """Real schema-shaped synthetic input to the workflow's shell validator."""
    from scripts.release_qualification.alpha1_matrix import digest
    from scripts.release_qualification.first_stable_host import PINS
    from scripts.release_qualification.first_stable_s3 import (
        _BUILDER_LOCK,
        _BUILDER_PACKAGES,
        _BUILDER_RECIPE,
        _BUILDER_SETUPTOOLS_VERSION,
        _CURRENT_DEPENDENCY_SHA256,
        _CURRENT_PROFILE_SHA256,
        _S3_TOOLCHAIN_PINS,
    )

    executable_sha256, uv_sha256 = _S3_TOOLCHAIN_PINS["macos-arm64"]

    packages = [
        {"name": name, "version": version}
        for name, version in (
            ("aiohappyeyeballs", "2.6.2"),
            ("aiohttp", "3.14.4"),
            ("aiosignal", "1.4.0"),
            ("annotated-doc", "0.0.4"),
            ("annotated-types", "0.7.0"),
            ("anyio", "4.14.2"),
            ("attrs", "26.1.0"),
            ("certifi", "2026.10.19"),
            ("cffi", "2.0.0"),
            ("charset-normalizer", "3.4.7"),
            ("click", "8.4.1"),
            ("cryptography", "50.0.0"),
            ("distro", "1.9.0"),
            ("docstring-parser", "0.18.0"),
            ("edn-format", "0.7.5"),
            ("fastapi", "0.136.3"),
            ("frozenlist", "1.8.0"),
            ("gitdb", "4.0.12"),
            ("gitpython", "3.2.1"),
            ("h11", "0.16.0"),
            ("httpcore", "1.0.9"),
            ("httpx", "0.28.1"),
            ("httpx-sse", "0.4.3"),
            ("idna", "3.18"),
            ("ijson", "3.5.0"),
            ("instructor", "1.15.0"),
            ("jinja2", "3.1.6"),
            ("jiter", "0.10.0"),
            ("jsonschema", "4.26.0"),
            ("jsonschema-specifications", "2025.9.1"),
            ("logseq-matryca-parser", "1.11.4"),
            ("loguru", "0.7.3"),
            ("markdown-it-py", "4.2.0"),
            ("markupsafe", "3.0.3"),
            ("mcp", "1.30.0"),
            ("mdurl", "0.1.2"),
            ("multidict", "6.9.1"),
            ("openai", "2.54.0"),
            ("packaging", "25.0"),
            ("ply", "3.11"),
            ("propcache", "0.5.2"),
            ("pycparser", "3.0"),
            ("pydantic", "2.13.4"),
            ("pydantic-core", "2.46.4"),
            ("pydantic-settings", "2.14.2"),
            ("pygments", "2.20.0"),
            ("pyjwt", "2.15.0"),
            ("pyrfc3339", "2.1.0"),
            ("python-dotenv", "1.2.2"),
            ("python-multipart", "0.0.32"),
            ("pytz", "2026.2"),
            ("pyyaml", "6.0.3"),
            ("referencing", "0.37.0"),
            ("requests", "2.34.2"),
            ("rich", "13.9.4"),
            ("rpds-py", "0.30.0"),
            ("shellingham", "1.5.4"),
            ("smmap", "5.0.3"),
            ("sniffio", "1.3.1"),
            ("sse-starlette", "3.4.4"),
            ("starlette", "1.3.1"),
            ("tenacity", "9.1.4"),
            ("tqdm", "4.67.3"),
            ("typer", "0.25.1"),
            ("typing-extensions", "4.15.0"),
            ("typing-inspection", "0.4.2"),
            ("urllib3", "2.8.0"),
            ("uvicorn", "0.47.0"),
            ("watchdog", "6.0.0"),
            ("yarl", "1.25.1"),
        )
    ]
    dependency_sha256 = hashlib.sha256(
        json.dumps(
            [(item["name"], item["version"]) for item in packages], separators=(",", ":")
        ).encode()
    ).hexdigest()
    assert dependency_sha256 == _CURRENT_DEPENDENCY_SHA256
    record = "b" * 64
    native = {
        "build_lock_sha256": _BUILDER_LOCK,
        "python_implementation": "CPython",
        "python_version": "3.12.16",
        "python_executable_sha256": executable_sha256,
        "uv_version": "0.12.19",
        "uv_sha256": uv_sha256,
        "target_os": "macos",
        "target_architecture": "arm64",
    }
    original = {
        "source_commit": binding["source_commit"],
        "source_tree": binding["source_tree"],
        "binding_sha256": digest(binding),
        "sdist_name": binding["sdist_name"],
        "sdist_size": binding["sdist_size"],
        "sdist_sha256": binding["sdist_sha256"],
        "provisioning_recipe_sha256": _BUILDER_RECIPE,
    }
    provisioning = {
        "instance": "current-macos-arm64-cpython-3.12.16-sdist",
        "run_id": "10",
        "run_attempt": 1,
        "operation": "uv-sync-locked-no-install-project",
        "environment": {**native, "packages": _BUILDER_PACKAGES},
    }
    descriptor = {
        **original,
        **native,
        "schema_version": 1,
        "packages": _BUILDER_PACKAGES,
        "packages_sha256": digest(_BUILDER_PACKAGES),
        "provisioning_evidence_sha256": digest(provisioning),
    }
    row = {
        "schema_version": 1,
        "producer_commit": binding["source_commit"],
        "producer_tree": binding["source_tree"],
        "producer_tag": "v2.1.0-rc.2",
        "producer_tag_object": "a65cb89bbf07bf2fe1792c223bb260b205477975",
        "producer_publication_run": 49119276322,
        "target": "macos-arm64",
        "case": "clean-sdist",
        "kind": "sdist",
        "result": "PASS",
        "stage": "final-integrity",
        "verifier_commit": sha,
        "run_id": 10,
        "run_attempt": 1,
        "runtime": {
            "archive_sha256": PINS["macos-arm64", "3.12.16"].sha256,
            "implementation": "CPython",
            "platform": "macos-arm64",
            "version": "3.12.16",
            "executable_sha256": executable_sha256,
            "cleanup": "verified",
        },
        "uv_sha256": uv_sha256,
        "operations": [
            _operation_event(name)
            for name in (
                "installer-version",
                "rc-export",
                "new-venv",
                "install-locked-closure",
                "install-exact-wheel",
                "rc2-dependency-check",
                "rc2-inventory",
                "rc2-nested-read",
            )
        ],
        "stages": {
            "rc2": {
                "version": "2.1.0rc2",
                "inventory": {
                    "matryca-plumber": "2.1.0rc2",
                    **{item["name"]: item["version"] for item in packages},
                },
                "fixture_sha256": fixture,
                "plumber_record_sha256": record,
                "parser_record_sha256": "c" * 64,
            }
        },
        "binding": binding,
        "locked_export_sha256": export,
        "profile_sha256": _CURRENT_PROFILE_SHA256,
        "sdist_build": {
            "provisioning": provisioning,
            "descriptor": descriptor,
            "receipt": {
                **original,
                **native,
                "schema_version": 2,
                "wheel_name": binding["wheel_name"],
                "wheel_sha256": "e" * 64,
                "wheel_size": 1,
                "backend": "setuptools.build_meta",
                "backend_version": _BUILDER_SETUPTOOLS_VERSION,
                "static_requirement_records": [
                    {
                        "expression": "setuptools>=61",
                        "marker_applicable": True,
                        "satisfier": {
                            "name": "setuptools",
                            "version": _BUILDER_SETUPTOOLS_VERSION,
                        },
                    },
                    {
                        "expression": "wheel",
                        "marker_applicable": True,
                        "satisfier": {"name": "wheel", "version": "0.48.0"},
                    },
                ],
                "dynamic_requirement_records": [],
                "provisioned_packages": _BUILDER_PACKAGES,
                "before_hooks_packages": _BUILDER_PACKAGES,
                "after_hooks_packages": _BUILDER_PACKAGES,
                "after_build_packages": _BUILDER_PACKAGES,
                "environment_descriptor_sha256": digest(descriptor),
                "provisioning_evidence_sha256": digest(provisioning),
            },
        },
        "installed_rc2": {
            "schema_version": 1,
            "row_key": "current-macos-arm64-cpython-3.12.16-sdist",
            "candidate_tag": "v2.1.0-rc.2",
            "source_commit": binding["source_commit"],
            "source_tree": binding["source_tree"],
            "original_artifact": {
                "name": binding["sdist_name"],
                "size": binding["sdist_size"],
                "sha256": binding["sdist_sha256"],
            },
            "installed": {
                "kind": "sdist",
                "operating_system": "darwin",
                "architecture": "arm64",
                "version": "2.1.0rc2",
                "python_version": "3.12.16",
                "location_class": "isolated-venv-site-packages",
                "dependencies": packages,
                "build_generator": {
                    "name": "setuptools",
                    "version": _BUILDER_SETUPTOOLS_VERSION,
                },
                "dependency_sha256": dependency_sha256,
                "record_sha256": record,
                "resource_sha256": "d" * 64,
                "tck_outcomes": ["PASS"] * 3,
                "schema_version": 2,
                "windows_launcher": None,
            },
        },
    }
    _bind_probe_digests(row)
    return row


def _example_case_report(
    case: str, sha: str, binding: dict[str, Any], export: str, fixture: str
) -> dict[str, Any]:
    """Build one valid macOS PASS row for each workflow case."""
    from scripts.release_qualification.first_stable_s3 import (
        _BASELINE_EXPORT_SHA256,
        _case_operations,
    )
    from scripts.release_qualification.first_stable_s3_inputs import BASELINES

    row = _example_sdist_report(sha, binding, export, fixture)
    row.update(case=case, kind="sdist" if case == "clean-sdist" else "wheel")
    if case != "clean-sdist":
        row.pop("sdist_build")
        receipt = row["installed_rc2"]
        receipt["row_key"] = f"current-macos-arm64-cpython-3.12.16-{row['kind']}"
        receipt["original_artifact"] = {
            "name": binding["wheel_name"],
            "size": binding["wheel_size"],
            "sha256": binding["wheel_sha256"],
        }
        receipt["installed"]["kind"] = "wheel"
    baseline = {"from-stable": "2.0.0", "from-alpha": "2.1.0a4"}.get(case)
    if baseline is not None:
        pin = BASELINES[baseline]
        stage = {
            "version": baseline,
            "inventory": _baseline_inventory(
                baseline, row["installed_rc2"]["installed"]["dependencies"]
            ),
            "fixture_sha256": fixture,
            "plumber_record_sha256": "d" * 64,
            "parser_record_sha256": "e" * 64,
        }
        row["stages"].update(baseline=stage, rollback=deepcopy(stage))
        row["baseline"] = {
            "source_commit": pin.commit,
            "source_tree": pin.tree,
            "wheel_name": pin.wheel_name,
            "wheel_sha256": pin.wheel_sha256,
            "export_sha256": _BASELINE_EXPORT_SHA256[baseline],
        }
        row["baseline_restored"] = True
    row["operations"] = [_operation_event(name) for name in _case_operations(baseline)]
    _bind_probe_digests(row)
    return row


def _retarget_wheel_report(row: dict[str, Any], target: str) -> None:
    from scripts.release_qualification.first_stable_host import HOSTS, PINS
    from scripts.release_qualification.first_stable_s3 import _S3_TOOLCHAIN_PINS

    observed_os, architecture = HOSTS[target]
    executable_sha256, uv_sha256 = _S3_TOOLCHAIN_PINS[target]
    row["target"] = target
    row["runtime"].update(
        archive_sha256=PINS[target, "3.12.16"].sha256,
        platform=target,
        executable_sha256=executable_sha256,
    )
    row["uv_sha256"] = uv_sha256
    row["installed_rc2"]["row_key"] = f"current-{target}-cpython-3.12.16-wheel"
    row["installed_rc2"]["installed"].update(
        operating_system=observed_os.lower(), architecture=architecture
    )


def _mark_contract_verification_failure(row: dict[str, Any]) -> None:
    endpoint = next(
        index + 1
        for index, event in enumerate(row["operations"])
        if event["name"] == "rc2-nested-read"
    )
    row.update(
        result="FAIL",
        stage="installed-contract-verification",
        failure_class="ValueError",
    )
    row["operations"] = row["operations"][:endpoint]
    row["stages"].pop("rollback", None)
    row.pop("baseline_restored", None)


def _mark_install_failure(row: dict[str, Any], exit_code: int = 1) -> None:
    index = next(
        index
        for index, event in enumerate(row["operations"])
        if event["name"] == "install-exact-wheel"
    )
    row.update(result="FAIL", stage="install-exact-wheel", failure_class="ValueError")
    row["operations"] = row["operations"][: index + 1]
    row["operations"][-1]["exit"] = exit_code
    row["stages"].pop("rc2", None)
    row.pop("installed_rc2", None)


def _write_example_report_set(
    reports: Path, outcome: str, mutation: tuple[str, str] | None = None
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _CASES,
        _EXPORT,
        _FIXTURE_SHA,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    for index, case in enumerate(_CASES):
        row = _example_case_report(
            case, sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
        )
        if outcome == "failure" and index == len(_CASES) - 1:
            _mark_contract_verification_failure(row)
        if mutation is not None and case == mutation[0]:
            field = mutation[1]
            if field == "uv_sha256":
                row[field] = "f" * 64
            else:
                row["runtime"]["executable_sha256"] = "f" * 64
        (reports / f"{case}.json").write_text(json.dumps(row), encoding="ascii")


@pytest.mark.parametrize(
    "mutation",
    [
        None,
        "missing",
        "record",
        "inventory",
        "empty-export-digest",
        "arbitrary-export-digest",
        "matching-inventory-drift",
    ],
)
def test_transition_report_requires_actual_rollback(mutation: str | None) -> None:
    from scripts.release_qualification.first_stable_host import PINS
    from scripts.release_qualification.first_stable_s3 import (
        _BASELINE_EXPORT_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _S3_TOOLCHAIN_PINS,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING, BASELINES

    binding = json.loads(_RC_BINDING.to_json())
    sha = "a" * 40
    row = _example_sdist_report(sha, binding, _EXPORT, _FIXTURE_SHA)
    del row["sdist_build"]
    pin = BASELINES["2.0.0"]
    row.update(
        kind="wheel",
        case="from-stable",
        target="linux-x86_64",
        baseline_restored=True,
        baseline={
            "source_commit": pin.commit,
            "source_tree": pin.tree,
            "wheel_name": pin.wheel_name,
            "wheel_sha256": pin.wheel_sha256,
            "export_sha256": _BASELINE_EXPORT_SHA256["2.0.0"],
        },
    )
    executable_sha256, uv_sha256 = _S3_TOOLCHAIN_PINS["linux-x86_64"]
    row["runtime"].update(
        platform="linux-x86_64",
        archive_sha256=PINS["linux-x86_64", "3.12.16"].sha256,
        executable_sha256=executable_sha256,
    )
    row["uv_sha256"] = uv_sha256
    receipt = row["installed_rc2"]
    receipt["row_key"] = "current-linux-x86_64-cpython-3.12.16-wheel"
    receipt["original_artifact"] = {
        "name": binding["wheel_name"],
        "size": binding["wheel_size"],
        "sha256": binding["wheel_sha256"],
    }
    receipt["installed"].update(kind="wheel", operating_system="linux", architecture="x86_64")
    stage = {
        "version": "2.0.0",
        "inventory": _baseline_inventory(
            "2.0.0", row["installed_rc2"]["installed"]["dependencies"]
        ),
        "fixture_sha256": _FIXTURE_SHA,
        "plumber_record_sha256": "b" * 64,
        "parser_record_sha256": "c" * 64,
    }
    row["stages"].update(baseline=stage, rollback=deepcopy(stage))
    row["operations"] = [
        _operation_event(name)
        for name in (
            "installer-version",
            "rc-export",
            "new-venv",
            "historical-export",
            "baseline-sync",
            "baseline-dependency-check",
            "baseline-inventory",
            "baseline-nested-read",
            "upgrade-sync",
            "rc2-dependency-check",
            "rc2-inventory",
            "rc2-nested-read",
            "rollback-sync",
            "rollback-dependency-check",
            "rollback-inventory",
            "rollback-nested-read",
        )
    ]
    _bind_probe_digests(row)
    if mutation is None:
        _check_report(row, "from-stable", "linux-x86_64", sha, 10, fail_allowed=False)
        return
    if mutation == "missing":
        del row["stages"]["rollback"]
    elif mutation == "record":
        row["stages"]["rollback"]["parser_record_sha256"] = "d" * 64
    elif mutation == "inventory":
        row["stages"]["rollback"]["inventory"]["unused"] = "1.0"
    elif mutation == "empty-export-digest":
        row["baseline"]["export_sha256"] = hashlib.sha256(b"").hexdigest()
    elif mutation == "arbitrary-export-digest":
        row["baseline"]["export_sha256"] = "f" * 64
    else:
        for stage_name in ("baseline", "rollback"):
            row["stages"][stage_name]["inventory"]["review-extra"] = "1.0"
    with pytest.raises(ValueError):
        _check_report(row, "from-stable", "linux-x86_64", sha, 10, fail_allowed=False)


@pytest.mark.parametrize("mutation", [None, "empty-export-digest", "matching-inventory-drift"])
def test_failed_transition_pins_baseline_export_and_inventory(mutation: str | None) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _BASELINE_EXPORT_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "from-stable", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    row.update(result="FAIL", stage="rollback-nested-read", failure_class="ValueError")
    row.pop("baseline_restored")
    row["stages"]["rollback"]["parser_record_sha256"] = "f" * 64
    _bind_probe_digests(row)
    if mutation == "empty-export-digest":
        row["baseline"]["export_sha256"] = hashlib.sha256(b"").hexdigest()
    elif mutation == "matching-inventory-drift":
        for stage_name in ("baseline", "rollback"):
            row["stages"][stage_name]["inventory"]["review-extra"] = "1.0"
    if mutation is None:
        assert row["baseline"]["export_sha256"] == _BASELINE_EXPORT_SHA256["2.0.0"]
        _check_report(row, "from-stable", "macos-arm64", sha, 10, fail_allowed=True)
        return
    with pytest.raises(ValueError):
        _check_report(row, "from-stable", "macos-arm64", sha, 10, fail_allowed=True)


@pytest.mark.parametrize(
    "mutation", [None, "missing-dependency", "wrong-version", "extra-dependency"]
)
def test_failed_rc2_stage_without_installed_receipt_requires_pinned_closure(
    mutation: str | None,
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    row.update(result="FAIL", stage="installed-contract-verification", failure_class="ValueError")
    endpoint = next(
        index + 1
        for index, event in enumerate(row["operations"])
        if event["name"] == "rc2-nested-read"
    )
    row["operations"] = row["operations"][:endpoint]
    row.pop("installed_rc2")
    inventory = row["stages"]["rc2"]["inventory"]
    if mutation == "missing-dependency":
        inventory.pop("aiohttp")
    elif mutation == "wrong-version":
        inventory["aiohttp"] = "3.14.3"
    elif mutation == "extra-dependency":
        inventory["review-extra"] = "1.0"
    _bind_probe_digests(row)
    if mutation is None:
        _check_report(row, "clean-wheel", "macos-arm64", sha, 10, fail_allowed=True)
        return
    with pytest.raises(ValueError):
        _check_report(row, "clean-wheel", "macos-arm64", sha, 10, fail_allowed=True)


def test_s3_probe_output_requires_sorted_json_and_newline() -> None:
    from scripts.release_qualification.first_stable_s3 import _parse_canonical_probe

    expected = {"a": "first", "status": "PASS"}
    canonical = (json.dumps(expected, sort_keys=True) + "\n").encode("ascii")
    assert _parse_canonical_probe(canonical) == expected
    with pytest.raises(ValueError):
        _parse_canonical_probe(b'{"status": "PASS", "a": "first"}\n')
    with pytest.raises(ValueError):
        _parse_canonical_probe(canonical.rstrip(b"\n"))


@pytest.mark.parametrize("digest", [hashlib.sha256(b"").hexdigest(), "e" * 64])
def test_s3_pass_binds_probe_digest_to_canonical_stage(digest: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    event = next(event for event in row["operations"] if event["name"] == "rc2-nested-read")
    event["stdout_sha256"] = digest
    with pytest.raises(ValueError):
        _check_report(row, "clean-wheel", "macos-arm64", sha, 10, fail_allowed=False)


@pytest.mark.parametrize(
    "mutation", ["profile", "dependency-closure", "build-generator", "sdist-setuptools"]
)
def test_s3_report_pins_independent_profile_closure_and_setuptools(mutation: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    case = "clean-sdist" if mutation == "sdist-setuptools" else "clean-wheel"
    row = _example_case_report(case, sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA)
    installed = row["installed_rc2"]["installed"]
    if mutation == "profile":
        row["profile_sha256"] = "f" * 64
    elif mutation == "dependency-closure":
        installed["dependencies"].append({"name": "review-extra", "version": "1.0"})
        installed["dependencies"].sort(key=lambda item: item["name"])
        normalized = [(item["name"], item["version"]) for item in installed["dependencies"]]
        installed["dependency_sha256"] = hashlib.sha256(
            json.dumps(normalized, separators=(",", ":")).encode()
        ).hexdigest()
        row["stages"]["rc2"]["inventory"]["review-extra"] = "1.0"
    elif mutation == "build-generator":
        installed["build_generator"]["version"] = "84.1.1"
    else:
        row["sdist_build"]["receipt"]["backend_version"] = "84.1.1"
    with pytest.raises(ValueError):
        _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=False)


@pytest.mark.parametrize(
    ("mode", "failure_class", "allowed"),
    [
        ("child-failed", "ValueError", True),
        ("child-failed", "OSError", False),
        ("record-mismatch", "ValueError", True),
        ("record-mismatch", "OSError", False),
        ("incomplete-probe", "ValueError", False),
        ("launch-failed", "OSError", False),
        ("launch-failed", "ValueError", False),
    ],
)
def test_rollback_nested_read_failure_classification(
    mode: str, failure_class: str, allowed: bool
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "from-stable", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    row.update(result="FAIL", stage="rollback-nested-read", failure_class=failure_class)
    row.pop("baseline_restored")
    event = row["operations"][-1]
    if mode == "child-failed":
        event["exit"] = 1
        event["stdout_sha256"] = _EMPTY_SHA256
        row["stages"].pop("rollback")
    elif mode == "record-mismatch":
        row["stages"]["rollback"]["parser_record_sha256"] = "f" * 64
        _bind_probe_digests(row)
    elif mode == "incomplete-probe":
        row["stages"].pop("rollback")
    else:
        row["operations"].pop()
        row["stages"].pop("rollback")
    try:
        _check_report(row, "from-stable", "macos-arm64", sha, 10, fail_allowed=True)
    except ValueError:
        assert not allowed
    else:
        assert allowed


@pytest.mark.parametrize(
    ("stage", "failure_class"),
    [
        ("installer-version", "OSError"),
        ("installer-version", "ValueError"),
        ("install-exact-wheel", "OSError"),
        ("install-exact-wheel", "ValueError"),
        ("baseline-nested-read", "OSError"),
        ("baseline-nested-read", "ValueError"),
        ("rc2-nested-read", "OSError"),
        ("rc2-nested-read", "ValueError"),
        ("rollback-nested-read", "OSError"),
        ("rollback-nested-read", "ValueError"),
    ],
)
def test_operation_failure_without_child_event_is_incomplete(
    stage: str, failure_class: str
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    case = "clean-wheel" if stage in {"installer-version", "install-exact-wheel"} else "from-stable"
    row = _example_case_report(case, sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA)
    operation_names = [event["name"] for event in row["operations"]]
    failed_index = operation_names.index(stage)
    row.update(result="FAIL", stage=stage, failure_class=failure_class)
    row.pop("baseline_restored", None)
    row["operations"] = row["operations"][:failed_index]
    for observation in ("baseline", "rc2", "rollback"):
        event_name = f"{observation}-nested-read"
        if event_name in operation_names and operation_names.index(event_name) >= failed_index:
            row["stages"].pop(observation, None)
    if "rc2" not in row["stages"]:
        row.pop("installed_rc2", None)
    if stage == "installer-version":
        for field in (
            "binding",
            "locked_export_sha256",
            "profile_sha256",
            "baseline",
            "sdist_build",
            "installed_rc2",
        ):
            row.pop(field, None)
        row["stages"].clear()

    with pytest.raises(ValueError):
        _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=True)


@pytest.mark.parametrize(
    ("target", "field", "expected_executable", "expected_uv"),
    [
        (
            "linux-x86_64",
            "uv_sha256",
            "138937d12d15e660ae7e687a6e2f3c2a06780ceef6400209d45018630dc1667d",
            "242e462a63f5a3c0421d68557006193ecbfb61321cba0fe8542213ac62d92563",
        ),
        (
            "linux-x86_64",
            "runtime.executable_sha256",
            "138937d12d15e660ae7e687a6e2f3c2a06780ceef6400209d45018630dc1667d",
            "242e462a63f5a3c0421d68557006193ecbfb61321cba0fe8542213ac62d92563",
        ),
        (
            "macos-arm64",
            "uv_sha256",
            "54788b15120aa4f534da3f59b59f46658a9bfdc3d3d9c8b3af1459002e307c90",
            "1bd368f1bdd1fc4067a9f9d5d7394363e83490e47c86b26056760abe1c4155fb",
        ),
        (
            "macos-arm64",
            "runtime.executable_sha256",
            "54788b15120aa4f534da3f59b59f46658a9bfdc3d3d9c8b3af1459002e307c90",
            "1bd368f1bdd1fc4067a9f9d5d7394363e83490e47c86b26056760abe1c4155fb",
        ),
    ],
)
def test_s3_reports_pin_target_specific_runtime_and_uv(
    target: str, field: str, expected_executable: str, expected_uv: str
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _S3_TOOLCHAIN_PINS,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    assert _S3_TOOLCHAIN_PINS[target] == (expected_executable, expected_uv)
    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    _retarget_wheel_report(row, target)
    _check_report(row, "clean-wheel", target, sha, 10, fail_allowed=False)
    if field == "uv_sha256":
        row[field] = "f" * 64
    else:
        row["runtime"]["executable_sha256"] = "f" * 64
    with pytest.raises(ValueError):
        _check_report(row, "clean-wheel", target, sha, 10, fail_allowed=False)


@pytest.mark.parametrize("target", ["linux-x86_64", "macos-arm64"])
@pytest.mark.parametrize("field", ["uv_sha256", "runtime.executable_sha256"])
@pytest.mark.parametrize("outcome", ["PASS", "FAIL"])
def test_s3_report_rejects_empty_job_identity_digest(target: str, field: str, outcome: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    _retarget_wheel_report(row, target)
    if outcome == "FAIL":
        _mark_install_failure(row)
    if field == "uv_sha256":
        row[field] = _EMPTY_SHA256
    else:
        row["runtime"]["executable_sha256"] = _EMPTY_SHA256
    with pytest.raises(ValueError):
        _check_report(row, "clean-wheel", target, sha, 10, fail_allowed=outcome == "FAIL")


@pytest.mark.parametrize(
    ("target", "lower_bound"),
    [("linux-x86_64", -64), ("macos-arm64", -31)],
)
@pytest.mark.parametrize(
    ("exit_kind", "allowed"),
    [
        ("minimum", True),
        ("maximum", True),
        ("below-minimum", False),
        ("large-negative", False),
        ("above-maximum", False),
        ("large-positive", False),
        ("boolean", False),
    ],
)
def test_s3_subprocess_exit_codes_match_posix_target_bounds(
    target: str, lower_bound: int, exit_kind: str, allowed: bool
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    _retarget_wheel_report(row, target)
    exit_code = {
        "minimum": lower_bound,
        "maximum": 255,
        "below-minimum": lower_bound - 1,
        "large-negative": -9_999_999,
        "above-maximum": 256,
        "large-positive": 9_999_999,
        "boolean": 1,
    }[exit_kind]
    _mark_install_failure(row, exit_code)
    if exit_kind == "boolean":
        row["operations"][-1]["exit"] = True

    if allowed:
        _check_report(row, "clean-wheel", target, sha, 10, fail_allowed=True)
    else:
        with pytest.raises(ValueError):
            _check_report(row, "clean-wheel", target, sha, 10, fail_allowed=True)


@pytest.mark.parametrize(
    ("outcome", "mutation", "allowed"),
    [
        ("success", None, True),
        ("failure", None, True),
        ("success", ("clean-sdist", "uv_sha256"), False),
        ("failure", ("clean-wheel", "runtime.executable_sha256"), False),
    ],
)
def test_verify_reports_accepts_complete_or_mixed_prefix_with_exact_identity(
    tmp_path: Path,
    outcome: str,
    mutation: tuple[str, str] | None,
    allowed: bool,
) -> None:
    from scripts.release_qualification.first_stable_s3 import verify_reports

    reports = tmp_path / "reports"
    reports.mkdir()
    _write_example_report_set(reports, outcome, mutation)
    if allowed:
        verify_reports(reports, "macos-arm64", outcome, "a" * 40, 10)
    else:
        with pytest.raises(ValueError):
            verify_reports(reports, "macos-arm64", outcome, "a" * 40, 10)


@pytest.mark.parametrize("field", ["record_sha256", "resource_sha256"])
def test_pass_installed_receipt_rejects_empty_record_and_resource_digest(field: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-wheel", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    _check_report(row, "clean-wheel", "macos-arm64", sha, 10, fail_allowed=False)
    row["installed_rc2"]["installed"][field] = _EMPTY_SHA256
    with pytest.raises(ValueError):
        _check_report(row, "clean-wheel", "macos-arm64", sha, 10, fail_allowed=False)


@pytest.mark.parametrize("field", ["record_sha256", "resource_sha256"])
def test_transition_fail_retains_valid_receipt_before_rollback_and_rejects_empty_digest(
    field: str,
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "from-stable", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    _mark_contract_verification_failure(row)
    _check_report(row, "from-stable", "macos-arm64", sha, 10, fail_allowed=True)
    row["installed_rc2"]["installed"][field] = _EMPTY_SHA256
    with pytest.raises(ValueError):
        _check_report(row, "from-stable", "macos-arm64", sha, 10, fail_allowed=True)


@pytest.mark.parametrize("case", ["clean-wheel", "clean-sdist"])
def test_clean_contract_failure_cannot_retain_installed_receipt(case: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(case, sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA)
    _mark_contract_verification_failure(row)
    with pytest.raises(ValueError, match="clean contract failure precedes installed receipt"):
        _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=True)


@pytest.mark.parametrize("record_field", ["plumber_record_sha256", "parser_record_sha256"])
@pytest.mark.parametrize("outcome", ["PASS", "rollback-mismatch"])
def test_s3_probe_rejects_empty_record_digest_with_recomputed_probe(
    record_field: str, outcome: str
) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    case = "clean-wheel" if outcome == "PASS" else "from-stable"
    row = _example_case_report(case, sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA)
    if outcome == "PASS":
        _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=False)
        row["stages"]["rc2"][record_field] = _EMPTY_SHA256
        _bind_probe_digests(row)
        with pytest.raises(ValueError):
            _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=False)
        return

    row.update(result="FAIL", stage="rollback-nested-read", failure_class="ValueError")
    row.pop("baseline_restored")
    row["stages"]["rollback"][record_field] = "f" * 64
    _bind_probe_digests(row)
    _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=True)
    row["stages"]["rollback"][record_field] = _EMPTY_SHA256
    _bind_probe_digests(row)
    with pytest.raises(ValueError):
        _check_report(row, case, "macos-arm64", sha, 10, fail_allowed=True)


@pytest.mark.parametrize("outcome", ["PASS", "retained-builder-failure"])
def test_sdist_rejects_empty_rebuilt_wheel_digest(outcome: str) -> None:
    from scripts.release_qualification.first_stable_s3 import (
        _EMPTY_SHA256,
        _EXPORT,
        _FIXTURE_SHA,
        _check_report,
    )
    from scripts.release_qualification.first_stable_s3_inputs import _RC_BINDING

    sha = "a" * 40
    row = _example_case_report(
        "clean-sdist", sha, json.loads(_RC_BINDING.to_json()), _EXPORT, _FIXTURE_SHA
    )
    if outcome == "PASS":
        _check_report(row, "clean-sdist", "macos-arm64", sha, 10, fail_allowed=False)
    else:
        _mark_contract_verification_failure(row)
        row.pop("installed_rc2")
        _check_report(row, "clean-sdist", "macos-arm64", sha, 10, fail_allowed=True)
    row["sdist_build"]["receipt"]["wheel_sha256"] = _EMPTY_SHA256
    with pytest.raises(ValueError):
        _check_report(row, "clean-sdist", "macos-arm64", sha, 10, fail_allowed=outcome != "PASS")
