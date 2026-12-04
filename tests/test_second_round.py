"""Tests for settling earlier criticals and for the lines a new critical may be on."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ai_code_review.findings import Candidate, Finding, FindingsFile, Reproduction
from ai_code_review.second_round import (
    carry_earlier_criticals,
    keep_criticals_to_changed_lines,
    lines_changed_since,
)
from ai_code_review.settings import Settings
from ai_code_review.test_runs import CannotRunTests, RefusedTestRun, RunResult
from tests.temporary_git_repo import commit_files, start_repo

SETTINGS = Settings()
PASSED = RunResult(passed=True, exit_code=0, timed_out=False, output="")
CRITICAL = Finding(
    id="aaa111",
    kind="critical",
    path="app.py",
    line=2,
    anchor="return a - b",
    title="add subtracts",
    body="",
    raised_by=("model-a",),
    evidence="reproduction",
    reproduction=Reproduction(
        test_path="tests/test_add.py",
        test_text="def test_add():\n    assert add(1, 2) == 3\n",
        test_command=SETTINGS.test_commands[0],
        input_source="caller",
        input_reference="app.py:1",
        failed_on_head=True,
        failed_on_base=False,
    ),
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def _previous(*findings: Finding) -> FindingsFile:
    return FindingsFile(
        "base1", "head1", True, last_reviewed_commit="head1", findings=findings
    )


def test_a_reproduction_whose_path_the_author_took_is_rerun_beside_it(repo: Path) -> None:
    head = commit_files(repo, {"tests/test_add.py": "def test_add():\n    pass\n"})
    ran: list[Any] = []

    def run_test(*arguments: Any) -> RunResult:
        ran.append(arguments)
        return PASSED

    (carried,) = carry_earlier_criticals(
        repo, _previous(CRITICAL), head, (), SETTINGS, run_test
    )
    assert carried.settled_at == head
    assert ran[0][2] == "tests/test_rerun_add.py"


def test_a_reproduction_that_cannot_be_rerun_leaves_the_critical_open(repo: Path) -> None:
    head = commit_files(repo, {"app.py": "a\n"})

    def refuse(*arguments: Any) -> RunResult:
        raise RefusedTestRun("the command is no longer allowed")

    (carried,) = carry_earlier_criticals(
        repo, _previous(CRITICAL), head, (), SETTINGS, refuse
    )
    assert carried.settled_at == ""


def test_a_rerun_that_cannot_be_made_at_all_is_an_error(repo: Path) -> None:
    head = commit_files(repo, {"app.py": "a\n"})

    def cannot(*arguments: Any) -> RunResult:
        raise CannotRunTests("docker could not be started")

    with pytest.raises(CannotRunTests):
        carry_earlier_criticals(repo, _previous(CRITICAL), head, (), SETTINGS, cannot)


def test_only_criticals_are_carried_and_a_settled_one_keeps_when_it_was_settled(
    repo: Path,
) -> None:
    head = commit_files(repo, {"app.py": "a\n"})
    settled = replace(CRITICAL, id="bbb222", settled_at="head1")
    suggestion = replace(
        CRITICAL, id="ccc333", kind="suggestion", evidence="", reproduction=None
    )
    carried = carry_earlier_criticals(
        repo, _previous(settled, suggestion), head, (), SETTINGS, lambda *a: PASSED
    )
    assert carried == (settled,)


def test_a_settled_critical_whose_reproduction_fails_again_is_open_again(
    repo: Path,
) -> None:
    head = commit_files(repo, {"app.py": "a\n"})
    settled = replace(CRITICAL, settled_at="head1")
    failed = RunResult(passed=False, exit_code=1, timed_out=False, output="")
    (carried,) = carry_earlier_criticals(
        repo, _previous(settled), head, (), SETTINGS, lambda *a: failed
    )
    assert carried.settled_at == ""


def test_a_weakened_check_that_comes_back_is_open_again(repo: Path) -> None:
    head = commit_files(repo, {"app.py": "a\n"})
    weakened = replace(
        CRITICAL, evidence="weakened_check", reproduction=None, settled_at="head1"
    )
    (back,) = carry_earlier_criticals(
        repo, _previous(weakened), head, {weakened.id}, SETTINGS
    )
    assert back.settled_at == ""
    (gone,) = carry_earlier_criticals(repo, _previous(weakened), head, (), SETTINGS)
    assert gone.settled_at == "head1"


def test_the_lines_changed_since_a_commit_are_those_added_or_beside_a_removal(
    repo: Path,
) -> None:
    last = commit_files(repo, {"app.py": "one\ntwo\nthree\nfour\nfive\n", "b.py": "x\n"})
    head = commit_files(
        repo, {"app.py": "one\ntwo\nfour\nfive\nsix\n", "new.py": "x\n", "b.py": "x\n"}
    )
    assert lines_changed_since(repo, last, head) == {"app.py": {2, 3, 5}, "new.py": {1}}


def test_nothing_is_limited_without_an_earlier_reviewed_commit_to_compare_with(
    repo: Path,
) -> None:
    head = commit_files(repo, {"app.py": "one\n"})
    assert lines_changed_since(repo, "", head) is None
    assert lines_changed_since(repo, "a-commit-that-was-rewritten", head) is None
    assert lines_changed_since(repo, head, head) is None


def test_a_critical_candidate_on_an_unchanged_line_becomes_a_suggestion() -> None:
    on_changed = Candidate(("m",), True, "app.py", 2, "x", "changed line", "")
    on_unchanged = replace(on_changed, line=7, title="old line")
    other_file = replace(on_changed, path="b.py", title="unchanged file")
    suggestion = replace(on_changed, claims_critical=False, line=9)
    kept = keep_criticals_to_changed_lines(
        (on_changed, on_unchanged, other_file, suggestion), {"app.py": {2}}
    )
    assert [candidate.claims_critical for candidate in kept] == [
        True,
        False,
        False,
        False,
    ]
    assert "changed since the last reviewed commit" in kept[1].body
    assert kept[3] == suggestion
