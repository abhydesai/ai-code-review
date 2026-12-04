"""Runs the install step and the test launcher with Docker itself, where there is one.

Unlike the other tests, this one uses the network: Docker pulls the images, and `uv`
downloads pytest. CI has Docker, so it runs there.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from ai_code_review.test_runs import TEST_LAUNCHER_VARIABLE, run_test_on_head_and_base
from github_wrapper.install_test_dependencies import install_test_dependencies
from github_wrapper.test_containers import DEPENDENCIES_VARIABLE
from tests.temporary_git_repo import commit_files, start_repo

pytestmark = pytest.mark.skipif(
    shutil.which("docker") is None, reason="needs Docker, which CI has"
)

PROJECT = """\
[project]
name = "made-up"
version = "1"
requires-python = ">=3.12"
dependencies = []

[dependency-groups]
dev = ["pytest"]

[tool.pytest.ini_options]
pythonpath = ["."]
"""
PYTEST = 'uv run pytest -o addopts=""'
ADD_IS_RIGHT = "import app\n\n\ndef test_add():\n    assert app.add(1, 2) == 3\n"
CUT_OFF = """\
import os
import socket

import pytest


def test_there_is_no_network_and_nothing_from_the_job():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 443), 5)
    assert "MADE_UP_SECRET" not in os.environ
"""


def test_a_defect_fails_on_head_and_passes_on_base_in_containers_cut_off_from_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "checkout").mkdir()
    repo = start_repo(tmp_path / "checkout")
    (repo / "pyproject.toml").write_text(PROJECT)
    subprocess.run(["uv", "lock", "--project", str(repo)], check=True)
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    installed = tmp_path / "installed"
    install_test_dependencies(repo, base, head, installed)
    launcher = shutil.which("ai-code-review-test-launcher")
    assert launcher
    monkeypatch.setenv(TEST_LAUNCHER_VARIABLE, launcher)
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(installed))
    monkeypatch.setenv("MADE_UP_SECRET", "made-up")

    on_head, on_base = run_test_on_head_and_base(
        repo, base, head, "test_add_is_right.py", ADD_IS_RIGHT, PYTEST, (PYTEST,)
    )
    assert (on_head.exit_code, on_base.passed) == (1, True), on_head.output
    on_head, on_base = run_test_on_head_and_base(
        repo, base, head, "test_cut_off.py", CUT_OFF, PYTEST, (PYTEST,)
    )
    assert (on_head.passed, on_base.passed) == (True, True), on_head.output
