"""The tools a model gets: reading the code at head, and running a test file."""

from pathlib import Path
from typing import Any

from ai_code_review.models import Tool
from ai_code_review.run_git import run_git
from ai_code_review.settings import Settings
from ai_code_review.test_runs import (
    CannotRunTests,
    RefusedTestRun,
    RunResult,
    run_test_on_head_and_base,
)

LINES_PER_READ = 400
LINES_PER_LISTING = 2000
LINES_PER_SEARCH = 200


def file_tools(checkout: Path, head_commit: str) -> tuple[Tool, ...]:
    """Return the tools that read committed files as they are at the head commit."""

    def read_file(arguments: dict[str, Any]) -> str:
        path, first = str(arguments.get("path", "")), arguments.get("first_line", 1)
        failed, text = run_git(checkout, "show", f"{head_commit}:{path}")
        if failed:
            return f"There is no file {path} at the head commit."
        lines = text.splitlines()
        first = first if isinstance(first, int) and first >= 1 else 1
        shown = lines[first - 1 : first - 1 + LINES_PER_READ]
        numbered = "\n".join(f"{first + i}: {line}" for i, line in enumerate(shown))
        last = first - 1 + len(shown)
        more = f"\nThe file has {len(lines)} lines; lines {first} to {last} are shown."
        return numbered + (more if len(shown) < len(lines) else "")

    def list_files(arguments: dict[str, Any]) -> str:
        folder = str(arguments.get("folder", "")) or "."
        listed = run_git(
            checkout, "ls-tree", "-r", "--name-only", head_commit, "--", folder
        )[1]
        return _capped(listed.splitlines(), LINES_PER_LISTING) or "No files there."

    def search_files(arguments: dict[str, Any]) -> str:
        text = str(arguments.get("text", ""))
        found = run_git(checkout, "grep", "-n", "-I", "-F", "-e", text, head_commit)[1]
        lines = [line.removeprefix(f"{head_commit}:") for line in found.splitlines()]
        return _capped(lines, LINES_PER_SEARCH) or "No line contains that text."

    return (
        Tool(
            "read_file",
            f"Read a file as it is at the head commit, {LINES_PER_READ} numbered lines "
            "at a time.",
            _object({"path": "string", "first_line": "integer"}, required=("path",)),
            read_file,
        ),
        Tool(
            "list_files",
            "List the files at the head commit, in the whole repo or under one folder.",
            _object({"folder": "string"}, required=()),
            list_files,
        ),
        Tool(
            "search_files",
            "Find the lines at the head commit that contain an exact text.",
            _object({"text": "string"}, required=("text",)),
            search_files,
        ),
    )


def run_test_tool(
    checkout: Path, merge_base: str, head_commit: str, settings: Settings
) -> Tool:
    """Return a tool that runs a test file on head and on base, a few times at most.

    Each model gets its own, so each has its own count of runs.
    """
    runs_left = [settings.test_runs_per_model]

    def run_test(arguments: dict[str, Any]) -> str:
        if runs_left[0] <= 0:
            return "No test runs are left in this review."
        runs_left[0] -= 1
        try:
            head, base = run_test_on_head_and_base(
                checkout,
                merge_base,
                head_commit,
                str(arguments.get("test_path", "")),
                str(arguments.get("test_text", "")),
                str(arguments.get("test_command", "")),
                settings.test_commands,
            )
        except (RefusedTestRun, CannotRunTests) as refused:
            return f"The run was refused: {refused}. Test runs left: {runs_left[0]}."
        return (
            f"On the head commit: {describe_run(head)}\n\n"
            f"On the base: {describe_run(base)}\n\nTest runs left: {runs_left[0]}."
        )

    commands = ", ".join(f"`{command}`" for command in settings.test_commands)
    return Tool(
        "run_test",
        "Write one new test file and run it on the head commit and on the base, each "
        "in its own copy of the code. test_path must not exist yet. test_command is "
        f"one of: {commands}. You have {settings.test_runs_per_model} runs.",
        _object(
            {"test_path": "string", "test_text": "string", "test_command": "string"},
            required=("test_path", "test_text", "test_command"),
        ),
        run_test,
    )


def describe_run(result: RunResult) -> str:
    """Say how a test run went, with the end of what it printed."""
    if result.timed_out:
        outcome = "stopped at the time limit"
    else:
        outcome = (
            "passed" if result.passed else f"failed with exit code {result.exit_code}"
        )
    return f"{outcome}.\n{result.output}"


def _capped(lines: list[str], most: int) -> str:
    """Join the lines, saying so when some are left out."""
    if len(lines) <= most:
        return "\n".join(lines)
    return "\n".join(lines[:most]) + f"\nOnly the first {most} of {len(lines)} are shown."


def _object(properties: dict[str, str], required: tuple[str, ...]) -> dict[str, Any]:
    """Build the JSON schema of a tool's arguments."""
    return {
        "type": "object",
        "properties": {name: {"type": kind} for name, kind in properties.items()},
        "required": list(required),
    }
