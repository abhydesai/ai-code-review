"""Runs one test file on the head commit and on the base, each in its own copy."""

import os
import shlex
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from ai_code_review.review_records import RECORDS_VARIABLE
from ai_code_review.run_git import run_git

MODEL_KEY_NAMES = ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY")
TIME_LIMIT_SECONDS = 300
OUTPUT_CHARACTERS_KEPT = 4000
# Names an executable that starts each test run in place of the core, for example in a
# container. It is called as `<launcher> <side> <test command...>` in the copy's folder.
TEST_LAUNCHER_VARIABLE = "AI_CODE_REVIEW_TEST_LAUNCHER"
# Tells the launcher the time limit, so it can stop what it started.
TIME_LIMIT_VARIABLE = "AI_CODE_REVIEW_TEST_TIME_LIMIT_SECONDS"
# What `docker run` and a shell leave with when they could not run the command at all.
LAUNCHER_COULD_NOT_RUN = (125, 126, 127)

Side = Literal["head", "base"]


class RefusedTestRun(ValueError):
    """A test run the core will not start because of what was asked, with the reason."""


class CannotRunTests(Exception):
    """A test run the core could not make at all, whatever was asked."""


@dataclass(frozen=True)
class RunResult:
    """How one run of the test file went."""

    passed: bool
    exit_code: int
    timed_out: bool
    output: str


def run_test_on_head_and_base(
    checkout: Path,
    base_commit: str,
    head_commit: str,
    test_path: str,
    test_text: str,
    test_command: str,
    allowed_commands: tuple[str, ...],
    time_limit_seconds: float = TIME_LIMIT_SECONDS,
) -> tuple[RunResult, RunResult]:
    """Run the test file on a copy of the head commit, then of the base; return both."""
    for commit in (head_commit, base_commit):
        _refuse_unless_safe(checkout, commit, test_path, test_command, allowed_commands)
    command = [*shlex.split(test_command), test_path]
    head, base = (
        _run_on_copy(
            checkout, commit, side, test_path, test_text, command, time_limit_seconds
        )
        for commit, side in ((head_commit, "head"), (base_commit, "base"))
    )
    return head, base


def run_test_on_commit(
    checkout: Path,
    commit: str,
    test_path: str,
    test_text: str,
    test_command: str,
    allowed_commands: tuple[str, ...],
    time_limit_seconds: float = TIME_LIMIT_SECONDS,
) -> RunResult:
    """Run the test file on a copy of one commit, the head of the change."""
    _refuse_unless_safe(checkout, commit, test_path, test_command, allowed_commands)
    command = [*shlex.split(test_command), test_path]
    return _run_on_copy(
        checkout, commit, "head", test_path, test_text, command, time_limit_seconds
    )


def file_exists_at(checkout: Path, commit: str, path: str) -> bool:
    """Say whether the commit has something at the path."""
    return not run_git(checkout, "cat-file", "-e", f"{commit}:{path}")[0]


def _refuse_unless_safe(
    checkout: Path,
    commit: str,
    test_path: str,
    test_command: str,
    allowed_commands: tuple[str, ...],
) -> None:
    """Refuse a command that is not allowed, and a path that is unsafe or taken."""
    if test_command not in allowed_commands:
        raise RefusedTestRun(f"{test_command!r} is not an allowed test command")
    path = PurePosixPath(test_path)
    plain = str(path) == test_path and ".." not in path.parts and "\0" not in test_path
    if not test_path or path.is_absolute() or not plain or test_path[0] == "-":
        raise RefusedTestRun(f"{test_path!r} is not a plain path inside the code")
    if file_exists_at(checkout, commit, test_path):
        raise RefusedTestRun(f"{test_path} already exists at {commit}")


def _run_on_copy(
    checkout: Path,
    commit: str,
    side: Side,
    test_path: str,
    test_text: str,
    command: list[str],
    time_limit_seconds: float,
) -> RunResult:
    """Copy the commit's files to a temporary folder, add the test file and run it."""
    with tempfile.TemporaryDirectory(prefix="ai-code-review-") as folder:
        copy = Path(folder) / "code"
        copy.mkdir()
        copy_commit(checkout, commit, copy, Path(folder) / "index")
        # Installed JavaScript packages are not in a commit, so the copy borrows them.
        packages = checkout / "node_modules"
        if packages.is_dir() and not (copy / "node_modules").exists():
            (copy / "node_modules").symlink_to(packages.resolve())
        test_file = copy / test_path
        # Checked on the copy itself: a link in the code, or the borrowed packages,
        # could lead out of it, and a file system may ignore the case of a name.
        if not test_file.resolve().is_relative_to(copy.resolve()):
            raise RefusedTestRun(f"{test_path!r} is not a plain path inside the code")
        if test_file.exists() or test_file.is_symlink():
            raise RefusedTestRun(f"{test_path} already exists at {commit}")
        try:
            test_file.parent.mkdir(parents=True, exist_ok=True)
            test_file.write_text(test_text, encoding="utf-8")
        except (OSError, ValueError) as error:
            raise RefusedTestRun(f"{test_path} could not be written: {error}") from error
        return _run(command, copy, side, time_limit_seconds)


def copy_commit(checkout: Path, commit: str, copy: Path, index: Path) -> None:
    """Write the commit's files into the folder, through an index of its own.

    The checkout's own index and files are left alone, and nothing the commit says
    about exports can leave a file out.
    """
    own_index = {**os.environ, "GIT_INDEX_FILE": str(index)}
    read = run_git(checkout, "read-tree", commit, environment=own_index)[0]
    written = run_git(
        checkout, "checkout-index", "--all", f"--prefix={copy}/", environment=own_index
    )[0]
    if read or written:
        raise CannotRunTests(f"git could not copy the code at {commit}")


def _run(
    command: list[str], folder: Path, side: Side, time_limit_seconds: float
) -> RunResult:
    """Run the command without the model keys and stop it at the time limit."""
    # Without the records folder too: a test a model writes for this repo could run a
    # made-up review, and its copy would land among the person's real records.
    left_out = (*MODEL_KEY_NAMES, RECORDS_VARIABLE)
    environment = {
        name: value for name, value in os.environ.items() if name not in left_out
    }
    launcher = environment.get(TEST_LAUNCHER_VARIABLE, "")
    if launcher:
        command = [launcher, side, *command]
        environment[TIME_LIMIT_VARIABLE] = str(time_limit_seconds)
    try:
        process = subprocess.Popen(
            command,
            cwd=folder,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        raise CannotRunTests(f"{command[0]} could not be started: {error}") from error
    timed_out = False
    try:
        output, _ = process.communicate(timeout=time_limit_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        # The command runs in its own session, so this stops what it started too.
        os.killpg(process.pid, signal.SIGKILL)
        output, _ = process.communicate()
    if launcher and process.returncode in LAUNCHER_COULD_NOT_RUN:
        raise CannotRunTests(
            f"the test launcher could not run the test: exit code {process.returncode}"
        )
    return RunResult(
        passed=process.returncode == 0 and not timed_out,
        exit_code=process.returncode,
        timed_out=timed_out,
        output=output[-OUTPUT_CHARACTERS_KEPT:],
    )
