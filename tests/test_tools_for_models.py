"""Tests for the tools a model gets: reading files at head and running a test file."""

import shlex
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from ai_code_review.models import Tool
from ai_code_review.settings import Settings
from ai_code_review.test_runs import CannotRunTests
from ai_code_review.tools_for_models import file_tools, run_test_tool
from tests.temporary_git_repo import commit_files, start_repo

PYTHON = shlex.quote(sys.executable)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def _tool(tools: tuple[Tool, ...], name: str) -> Tool:
    return next(tool for tool in tools if tool.name == name)


def test_files_are_read_as_committed_at_head_and_not_from_the_folder(repo: Path) -> None:
    commit_files(repo, {"app.py": "old\n"})
    head = commit_files(repo, {"app.py": "one\ntwo\n", "docs/notes.md": "a note\n"})
    (repo / "app.py").write_text("edited after the commit\n")
    (repo / ".env").write_text("A_KEY=made-up\n")
    tools = file_tools(repo, head)
    assert _tool(tools, "read_file").run({"path": "app.py"}) == "1: one\n2: two"
    assert "no file .env" in _tool(tools, "read_file").run({"path": ".env"})
    assert "no file" in _tool(tools, "read_file").run({"path": "../outside"})
    listed = _tool(tools, "list_files").run({})
    assert listed.splitlines() == ["app.py", "docs/notes.md"]
    assert _tool(tools, "list_files").run({"folder": "docs"}) == "docs/notes.md"
    assert _tool(tools, "search_files").run({"text": "two"}) == "app.py:2:two"
    assert "No line" in _tool(tools, "search_files").run({"text": "--help"})


def test_a_long_file_is_read_in_parts_and_says_how_long_it_is(repo: Path) -> None:
    head = commit_files(repo, {"big.txt": "".join(f"line {n}\n" for n in range(1, 901))})
    read = _tool(file_tools(repo, head), "read_file").run
    first = read({"path": "big.txt"})
    assert first.startswith("1: line 1\n")
    assert "900 lines; lines 1 to 400 are shown" in first
    assert read({"path": "big.txt", "first_line": 801}).startswith("801: line 801\n")


def test_a_model_gets_both_results_of_a_test_run_and_only_its_number_of_runs(
    repo: Path,
) -> None:
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    settings = replace(Settings(), test_commands=(PYTHON,), test_runs_per_model=2)
    tool = run_test_tool(repo, base, head, settings)
    arguments = {
        "test_path": "check_it.py",
        "test_text": "import app\nassert app.add(1, 2) == 3\n",
        "test_command": PYTHON,
    }
    said = tool.run(arguments)
    assert "On the head commit: failed with exit code 1" in said
    assert "On the base: passed" in said
    refused = tool.run({**arguments, "test_command": "rm -rf"})
    assert "refused" in refused
    assert "No test runs are left" in tool.run(arguments)
    another_models_tool = run_test_tool(repo, base, head, settings)
    assert "On the base: passed" in another_models_tool.run(arguments)


def test_a_test_run_that_cannot_be_made_at_all_is_an_error_and_not_a_refusal(
    repo: Path,
) -> None:
    base = commit_files(repo, {"app.py": "a = 1\n"})
    head = commit_files(repo, {"app.py": "a = 2\n"})
    settings = replace(Settings(), test_commands=("no-such-runner",))
    tool = run_test_tool(repo, base, head, settings)
    arguments = {
        "test_path": "check_it.py",
        "test_text": "import app\n",
        "test_command": "no-such-runner",
    }
    with pytest.raises(CannotRunTests):
        tool.run(arguments)
