"""Tests for setting each finding's kind from a reproduction's two results."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ai_code_review.findings import Candidate, FindingsFile, check_findings_file
from ai_code_review.models import ModelError, Spending
from ai_code_review.scope import Scope, read_scope
from ai_code_review.settings import Settings
from ai_code_review.test_runs import CannotRunTests, RefusedTestRun, RunResult
from ai_code_review.verify import verify_candidates
from ai_code_review.weakened_checks import WeakenedCheck
from tests.made_up_models import MadeUpModels
from tests.temporary_git_repo import commit_files, start_repo

SETTINGS = Settings()
PASSED = RunResult(passed=True, exit_code=0, timed_out=False, output="")
FAILED = RunResult(passed=False, exit_code=1, timed_out=False, output="assert 3 == -1")
NOT_COLLECTED = RunResult(
    passed=False, exit_code=2, timed_out=False, output="ImportError"
)
TIMED_OUT = RunResult(passed=False, exit_code=-9, timed_out=True, output="")
REPRODUCTION = {
    "test_path": "tests/test_add.py",
    "test_text": "def test_add():\n    assert add(1, 2) == 3\n",
    "test_command": SETTINGS.test_commands[0],
    "input_source": "caller",
    "input_reference": "app.py:1",
}
CRITICAL = Candidate(
    raised_by=("model-a", "model-b"),
    claims_critical=True,
    raised_as_critical_by=("model-a",),
    path="app.py",
    line=2,
    anchor="    return a - b",
    title="add subtracts",
    body="It returns a - b.",
)
SUGGESTION = replace(CRITICAL, claims_critical=False, line=1, anchor="def add(a, b):")


@pytest.fixture
def scope(tmp_path: Path) -> Scope:
    repo = start_repo(tmp_path)
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    return read_scope(repo, base, head)


def _verify(
    scope: Scope,
    tmp_path: Path,
    answer: Any = REPRODUCTION,
    head: RunResult = FAILED,
    base: RunResult = PASSED,
    settings: Settings = SETTINGS,
    candidates: tuple[Candidate, ...] = (CRITICAL,),
    weakened: tuple[WeakenedCheck, ...] = (),
) -> tuple[Any, MadeUpModels, list[tuple[Any, ...]]]:
    """Verify with a made-up verifier and made-up test results; return the findings."""
    models = MadeUpModels({settings.verifier: [answer] * len(candidates)})
    runs: list[tuple[Any, ...]] = []

    def run_test(*arguments: Any) -> tuple[RunResult, RunResult]:
        runs.append(arguments)
        return head, base

    findings = verify_candidates(
        tmp_path, scope, settings, candidates, weakened, Spending(5), models, run_test
    )
    return findings, models, runs


def test_a_reproduction_that_fails_on_head_and_passes_on_base_makes_a_critical(
    scope: Scope, tmp_path: Path
) -> None:
    (finding,), _, runs = _verify(scope, tmp_path)
    assert (finding.kind, finding.evidence) == ("critical", "reproduction")
    assert finding.raised_by == ("model-a", "model-b")
    assert finding.raised_as_critical_by == ("model-a",)
    assert finding.reproduction.test_text == REPRODUCTION["test_text"]
    assert runs[0][1:3] == (scope.merge_base, scope.head_commit)
    assert runs[0][6] == SETTINGS.test_commands
    file = FindingsFile("b", "h", True, last_reviewed_commit="h", findings=(finding,))
    check_findings_file(file)


def test_a_reproduction_that_also_fails_on_base_makes_the_finding_pre_existing(
    scope: Scope, tmp_path: Path
) -> None:
    (finding,), _, _ = _verify(scope, tmp_path, base=FAILED)
    assert finding.kind == "pre_existing"
    assert finding.reproduction.failed_on_base


@pytest.mark.parametrize(
    ("head", "base"),
    [
        (PASSED, PASSED),
        (NOT_COLLECTED, PASSED),
        (TIMED_OUT, PASSED),
        (NOT_COLLECTED, NOT_COLLECTED),
        (TIMED_OUT, TIMED_OUT),
        (FAILED, NOT_COLLECTED),
        (FAILED, TIMED_OUT),
    ],
)
def test_a_run_that_shows_no_failed_test_or_a_broken_base_makes_a_suggestion(
    scope: Scope, tmp_path: Path, head: RunResult, base: RunResult
) -> None:
    (finding,), _, _ = _verify(scope, tmp_path, head=head, base=base)
    assert (finding.kind, finding.evidence, finding.reproduction) == (
        "suggestion",
        "",
        None,
    )
    assert "Raised as critical" in finding.body


@pytest.mark.parametrize(
    "answer",
    [
        {"no_reproduction": "the caller always passes a list"},
        {**REPRODUCTION, "input_source": "i_made_it_up"},
        {**REPRODUCTION, "input_reference": "no/such/file.py:3"},
        {**REPRODUCTION, "input_reference": ":41"},
        {**REPRODUCTION, "test_text": ""},
        "I could not write one.",
    ],
)
def test_an_answer_that_is_not_a_reproduction_with_a_real_input_makes_a_suggestion(
    scope: Scope, tmp_path: Path, answer: Any
) -> None:
    (finding,), _, runs = _verify(scope, tmp_path, answer=answer)
    assert finding.kind == "suggestion"
    assert runs == []


def test_a_reproduction_may_take_its_input_from_a_work_file_the_change_deleted(
    tmp_path: Path,
) -> None:
    repo = start_repo(tmp_path)
    base = commit_files(repo, {"app.py": "def add(a, b):\n    return a + b\n"})
    commit_files(repo, {"docs/work/fix-add.md": "add(1, 2) is 3\n"})
    (repo / "docs/work/fix-add.md").unlink()
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    scope = read_scope(repo, base, head)
    answer = {
        **REPRODUCTION,
        "input_source": "spec",
        "input_reference": "docs/work/fix-add.md:1",
    }
    (finding,), _, _ = _verify(scope, tmp_path, answer=answer)
    assert finding.kind == "critical"


def test_a_refused_reproduction_makes_a_suggestion(scope: Scope, tmp_path: Path) -> None:
    models = MadeUpModels({SETTINGS.verifier: [REPRODUCTION]})

    def refuse(*arguments: Any) -> tuple[RunResult, RunResult]:
        raise RefusedTestRun("tests/test_add.py already exists")

    (finding,) = verify_candidates(
        tmp_path, scope, SETTINGS, (CRITICAL,), (), Spending(5), models, refuse
    )
    assert finding.kind == "suggestion"
    assert "already exists" in finding.body


def test_the_verifier_is_asked_only_about_candidates_that_claim_a_critical(
    scope: Scope, tmp_path: Path
) -> None:
    findings, models, _ = _verify(scope, tmp_path, candidates=(SUGGESTION, CRITICAL))
    assert [finding.kind for finding in findings] == ["suggestion", "critical"]
    assert models.verifier_calls() == 1
    assert "add subtracts" in models.prompts[0]


def test_a_weakened_check_is_a_critical_without_any_model_call(
    scope: Scope, tmp_path: Path
) -> None:
    check = WeakenedCheck("app.py", 2, "    return a - b", "adds `# noqa`")
    findings, models, _ = _verify(scope, tmp_path, weakened=(check,))
    (finding,) = findings
    assert (finding.kind, finding.evidence) == ("critical", "weakened_check")
    assert models.asked == []


def test_a_check_that_does_not_block_is_a_suggestion_that_says_it_was_not_judged(
    scope: Scope, tmp_path: Path
) -> None:
    check = WeakenedCheck(
        "pyproject.toml", 0, "tool.pytest", "changes the settings", blocks=False
    )
    findings, models, _ = _verify(scope, tmp_path, candidates=(), weakened=(check,))
    (finding,) = findings
    assert (finding.kind, finding.evidence) == ("suggestion", "")
    assert "touches a check" in finding.title
    assert "does not judge" in finding.body
    assert models.asked == []


def test_evidence_a_project_turned_off_makes_no_critical(
    scope: Scope, tmp_path: Path
) -> None:
    check = WeakenedCheck("ruff.toml", 0, "ruff.toml", "changes the settings file")
    no_evidence = replace(SETTINGS, critical_evidence=())
    findings, models, _ = _verify(
        scope, tmp_path, settings=no_evidence, weakened=(check,)
    )
    assert [finding.kind for finding in findings] == ["suggestion", "suggestion"]
    assert models.asked == []


def test_a_verifier_that_does_not_answer_stops_the_verification(
    scope: Scope, tmp_path: Path
) -> None:
    with pytest.raises(ModelError):
        _verify(scope, tmp_path, answer=ModelError("refusal"))


def test_a_reproduction_that_cannot_be_run_at_all_stops_the_verification(
    scope: Scope, tmp_path: Path
) -> None:
    models = MadeUpModels({SETTINGS.verifier: [REPRODUCTION]})

    def cannot_run(*arguments: Any) -> tuple[RunResult, RunResult]:
        raise CannotRunTests("git could not copy the code")

    with pytest.raises(CannotRunTests):
        verify_candidates(
            tmp_path, scope, SETTINGS, (CRITICAL,), (), Spending(5), models, cannot_run
        )
