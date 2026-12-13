"""Tests for running one test file on the head commit and on the base."""

import shlex
import sys
from pathlib import Path

import pytest

from ai_code_review.review_records import RECORDS_VARIABLE
from ai_code_review.test_runs import (
    MODEL_KEY_NAMES,
    TEST_LAUNCHER_VARIABLE,
    TIME_LIMIT_SECONDS,
    TIME_LIMIT_VARIABLE,
    CannotRunTests,
    RefusedTestRun,
    RunResult,
    run_test_on_head_and_base,
)
from tests.temporary_git_repo import commit_files, git, start_repo

# The test file is run as a plain Python script, so no test needs pytest inside pytest.
PYTHON = shlex.quote(sys.executable)
CHECK_ADD = "import app\nassert app.add(1, 2) == 3, 'add is wrong'\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path / "checkout")


@pytest.fixture(autouse=True)
def _make_folder(tmp_path: Path) -> None:
    (tmp_path / "checkout").mkdir(exist_ok=True)


def _run(
    repo: Path, base: str, head: str, test_text: str, test_path: str = "check_it.py"
) -> tuple[RunResult, RunResult]:
    return run_test_on_head_and_base(
        repo, base, head, test_path, test_text, PYTHON, (PYTHON,)
    )


def _two_commits(repo: Path) -> tuple[str, str]:
    """Commit code that adds correctly, then a change that breaks it."""
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    return base, head


def test_a_defect_the_change_introduces_fails_on_head_and_passes_on_base(
    repo: Path,
) -> None:
    base, head = _two_commits(repo)
    on_head, on_base = _run(repo, base, head, CHECK_ADD)
    assert not on_head.passed
    assert "add is wrong" in on_head.output
    assert on_base.passed


def test_a_run_leaves_the_checkout_as_it_was(repo: Path) -> None:
    base, head = _two_commits(repo)
    _run(repo, base, head, CHECK_ADD)
    assert git(repo, "status", "--porcelain") == ""
    assert not (repo / "check_it.py").exists()


def test_a_run_sees_only_committed_files_and_no_model_keys(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, head = _two_commits(repo)
    (repo / ".env").write_text("A_KEY=made-up\n")
    left_out = (*MODEL_KEY_NAMES, RECORDS_VARIABLE)
    for name in left_out:
        monkeypatch.setenv(name, "made-up")
    monkeypatch.setenv("KEPT_FOR_THE_RUN", "yes")
    script = (
        "import os\n"
        f"assert not any(name in os.environ for name in {left_out!r})\n"
        "assert os.environ['KEPT_FOR_THE_RUN'] == 'yes'\n"
        "assert not os.path.exists('.env')\n"
    )
    on_head, on_base = _run(repo, base, head, script)
    assert on_head.passed, on_head.output
    assert on_base.passed


def test_a_command_that_is_not_allowed_is_refused_before_anything_runs(
    repo: Path, tmp_path: Path
) -> None:
    base, head = _two_commits(repo)
    marker = tmp_path / "ran"
    command = f"touch {shlex.quote(str(marker))}"
    with pytest.raises(RefusedTestRun, match="not an allowed test command"):
        run_test_on_head_and_base(
            repo, base, head, "check_it.py", "", command, ("uv run pytest",)
        )
    assert not marker.exists()


@pytest.mark.parametrize(
    "test_path",
    [
        "../outside.py",
        "/tmp/outside.py",
        "--rootdir=/",
        "a/../../b.py",
        "",
        "./app.py",
        "pkg//app.py",
        "a\0b.py",
    ],
)
def test_a_test_path_outside_the_code_or_read_as_an_option_is_refused(
    repo: Path, test_path: str
) -> None:
    base, head = _two_commits(repo)
    with pytest.raises(RefusedTestRun, match="not a plain path inside the code"):
        _run(repo, base, head, CHECK_ADD, test_path)


def test_a_test_path_through_a_committed_link_out_of_the_code_is_refused(
    repo: Path, tmp_path: Path
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    (repo / "elsewhere").symlink_to(tmp_path)
    head = commit_files(repo, {"app.py": "b\n"})
    with pytest.raises(RefusedTestRun, match="not a plain path inside the code"):
        _run(repo, base, head, CHECK_ADD, "elsewhere/check_it.py")
    assert not (tmp_path / "check_it.py").exists()


def test_a_test_file_cannot_replace_a_file_of_the_code(repo: Path) -> None:
    base, head = _two_commits(repo)
    with pytest.raises(RefusedTestRun, match="already exists"):
        _run(repo, base, head, "def add(a, b):\n    return 0\n", "app.py")


def test_a_run_over_the_time_limit_is_stopped_and_is_not_a_pass(repo: Path) -> None:
    base, head = _two_commits(repo)
    on_head, on_base = run_test_on_head_and_base(
        repo,
        base,
        head,
        "check_it.py",
        "import time\ntime.sleep(60)\n",
        PYTHON,
        (PYTHON,),
        time_limit_seconds=0.5,
    )
    assert on_head.timed_out
    assert not on_head.passed
    assert not on_base.passed


def test_a_command_that_cannot_start_is_an_error_and_is_not_a_failed_test(
    repo: Path,
) -> None:
    base, head = _two_commits(repo)
    command = "no-such-test-runner-on-this-machine"
    with pytest.raises(CannotRunTests, match="could not be started"):
        run_test_on_head_and_base(
            repo, base, head, "check_it.py", CHECK_ADD, command, (command,)
        )


def test_a_test_file_cannot_be_written_into_the_checkouts_installed_packages(
    repo: Path,
) -> None:
    base, head = _two_commits(repo)
    (repo / "node_modules" / "left-pad").mkdir(parents=True)
    with pytest.raises(RefusedTestRun, match="not a plain path inside the code"):
        _run(repo, base, head, "print('planted')\n", "node_modules/left-pad/index.py")
    assert list((repo / "node_modules" / "left-pad").iterdir()) == []


def test_the_copy_holds_every_committed_file_whatever_the_commit_says_of_exports(
    repo: Path,
) -> None:
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    head = commit_files(
        repo,
        {
            "app.py": "def add(a, b):\n    return a - b\n",
            ".gitattributes": "app.py export-ignore\n",
        },
    )
    on_head, on_base = _run(repo, base, head, CHECK_ADD)
    assert "add is wrong" in on_head.output
    assert on_base.passed


def _launcher(tmp_path: Path, last_line: str) -> Path:
    """Write a launcher that notes how it was called, then does what the line says."""
    launcher = tmp_path / "launcher"
    noted = tmp_path / "noted"
    limit = f"${TIME_LIMIT_VARIABLE}"
    launcher.write_text(
        f'#!/bin/sh\necho "$1 {limit}" >> {shlex.quote(str(noted))}\nshift\n{last_line}\n'
    )
    launcher.chmod(0o755)
    return launcher


def test_with_a_launcher_each_run_is_started_through_it_with_its_side(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, head = _two_commits(repo)
    launcher = _launcher(tmp_path, 'exec "$@"')
    monkeypatch.setenv(TEST_LAUNCHER_VARIABLE, str(launcher))
    on_head, on_base = _run(repo, base, head, CHECK_ADD)
    assert (on_head.passed, on_base.passed) == (False, True)
    noted = (tmp_path / "noted").read_text().splitlines()
    assert noted == [f"head {TIME_LIMIT_SECONDS}", f"base {TIME_LIMIT_SECONDS}"]


def test_a_launcher_that_could_not_run_the_test_is_an_error_and_not_a_failed_test(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, head = _two_commits(repo)
    monkeypatch.setenv(TEST_LAUNCHER_VARIABLE, str(_launcher(tmp_path, "exit 125")))
    with pytest.raises(CannotRunTests, match="launcher"):
        _run(repo, base, head, CHECK_ADD)
