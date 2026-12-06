"""Tests for running the reviewers at the same time and collecting their candidates."""

import threading
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from ai_code_review.models import OPENROUTER, ModelError, Spending, Tool
from ai_code_review.review import describe_change, review_change
from ai_code_review.scope import Scope, read_scope
from ai_code_review.settings import Settings
from ai_code_review.test_runs import CannotRunTests
from tests.made_up_models import MadeUpModels, findings_answer
from tests.temporary_git_repo import commit_files, start_repo

SETTINGS = replace(Settings(), reviewers=("model-a", "model-b", "model-c"))
WRONG_SIGN = {
    "path": "app.py",
    "line": 2,
    "kind": "critical",
    "title": "add subtracts",
    "body": "It returns a - b.",
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def _change(repo: Path) -> Scope:
    base = commit_files(
        repo, {"app.py": "def add(a, b):\n    return a + b\n", "docs/SPEC.md": "Adds.\n"}
    )
    head = commit_files(repo, {"app.py": "def add(a, b):\n    return a - b\n"})
    return read_scope(repo, base, head)


def test_each_reviewer_is_asked_and_a_candidate_is_tied_to_its_line_at_head(
    repo: Path,
) -> None:
    scope = _change(repo)
    models = MadeUpModels(
        {
            "model-a": [findings_answer(WRONG_SIGN)],
            "model-b": [findings_answer()],
            "model-c": [
                findings_answer({**WRONG_SIGN, "kind": "suggestion", "line": 99})
            ],
        }
    )
    result = review_change(repo, scope, SETTINGS, Spending(5), models)
    assert result.not_completed_reason == ""
    assert sorted(models.asked) == [(OPENROUTER, m) for m in SETTINGS.reviewers]
    first, second = result.candidates
    assert (first.raised_by, first.claims_critical) == (("model-a",), True)
    assert (first.line, first.anchor) == (2, "    return a - b")
    assert (second.line, second.anchor, second.claims_critical) == (
        0,
        "add subtracts",
        False,
    )


def test_the_reviewers_run_at_the_same_time(repo: Path) -> None:
    scope = _change(repo)
    all_started = threading.Barrier(3, timeout=5)

    def wait_for_the_others(tools: Sequence[Tool]) -> str:
        all_started.wait()
        return '{"findings": []}'

    models = MadeUpModels({model: [wait_for_the_others] for model in SETTINGS.reviewers})
    result = review_change(repo, scope, SETTINGS, Spending(5), models)
    assert result.not_completed_reason == ""


@pytest.mark.parametrize(
    "answer",
    [
        ModelError("the server was busy"),
        "I found nothing.",
        '{"findings": 3}',
        '{"findings": [{"line": 2}]}',
        '{"findings": ["not an object"]}',
        '{"findings": [{"path": "a\\u0000b", "title": "a path git cannot take"}]}',
    ],
)
def test_the_review_does_not_complete_when_one_reviewer_gives_no_usable_answer(
    repo: Path, answer: str | Exception
) -> None:
    scope = _change(repo)
    models = MadeUpModels(
        {
            "model-a": [findings_answer(WRONG_SIGN)],
            "model-b": [answer],
            "model-c": [findings_answer()],
        }
    )
    result = review_change(repo, scope, SETTINGS, Spending(5), models)
    assert "model-b did not answer" in result.not_completed_reason
    assert result.candidates == ()


def test_a_claim_that_something_does_not_exist_is_dropped(repo: Path) -> None:
    scope = _change(repo)
    claim = {
        **WRONG_SIGN,
        "claims_something_does_not_exist": True,
        "title": "no such package",
    }
    models = MadeUpModels({"model-a": [findings_answer(claim, WRONG_SIGN)]})
    one_reviewer = replace(SETTINGS, reviewers=("model-a",))
    result = review_change(repo, scope, one_reviewer, Spending(5), models)
    assert [candidate.title for candidate in result.candidates] == ["add subtracts"]


def test_a_line_that_is_not_a_number_of_the_file_is_taken_as_no_line(repo: Path) -> None:
    scope = _change(repo)
    answers = findings_answer({**WRONG_SIGN, "line": True}, {**WRONG_SIGN, "line": "2"})
    models = MadeUpModels({"model-a": [answers]})
    one_reviewer = replace(SETTINGS, reviewers=("model-a",))
    result = review_change(repo, scope, one_reviewer, Spending(5), models)
    assert [candidate.line for candidate in result.candidates] == [0, 0]


def test_a_reviewer_sees_the_base_rules_then_the_diff(repo: Path) -> None:
    text = describe_change(_change(repo))
    assert text.index("docs/SPEC.md, as it was before the change") < text.index(
        "The diff"
    )
    assert "-    return a + b" in text


def test_a_reviewer_that_answers_or_fails_is_reported_with_the_spending(
    repo: Path,
) -> None:
    scope = _change(repo)
    models = MadeUpModels(
        {
            "model-a": [findings_answer(WRONG_SIGN)],
            "model-b": [ModelError("the server was busy")],
            "model-c": [findings_answer()],
        }
    )
    lines: list[str] = []
    review_change(repo, scope, SETTINGS, Spending(5), models, lines.append)
    said = sorted(line.split(";")[0] for line in lines)
    assert said == [
        "model-a answered: 1 finding",
        "model-b did not answer",
        "model-c answered: 0 findings",
    ]


def test_a_test_run_a_reviewer_asked_for_that_cannot_be_made_stops_the_review(
    repo: Path,
) -> None:
    def ask(
        provider: str,
        model: str,
        system: str,
        prompt: str,
        tools: Sequence[Tool],
        spending: Spending,
        problem_with: object = None,
    ) -> str:
        if model == "model-a":
            raise CannotRunTests("no-such-runner could not be started")
        return '{"findings": []}'

    result = review_change(repo, _change(repo), SETTINGS, Spending(5.0), ask)
    assert "model-a asked for could not be made" in result.not_completed_reason


def test_each_answer_is_saved_as_returned_also_when_the_review_does_not_complete(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    scope = _change(repo)
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    reviewers = ("lab/model-a", "model-b", "model-c")
    models = MadeUpModels(
        {
            "lab/model-a": ['{"findings": []}'],
            "model-b": [ModelError("the server was busy")],
            "model-c": ["I found nothing."],
        }
    )
    result = review_change(
        repo,
        scope,
        replace(SETTINGS, reviewers=reviewers),
        Spending(5),
        models,
        answers_folder=folder,
    )
    assert result.not_completed_reason
    saved = {file.name: file.read_text() for file in folder.iterdir()}
    assert saved == {
        "lab_model-a.txt": '{"findings": []}',
        "model-c.first-answer.txt": "I found nothing.",
        "model-c.txt": "I found nothing.",
    }


def test_a_first_answer_with_no_second_is_saved_once_as_the_first_answer(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    scope = _change(repo)
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    models = MadeUpModels(
        {"model-a": ["I found nothing.", ModelError("the server was busy")]}
    )
    result = review_change(
        repo,
        scope,
        replace(SETTINGS, reviewers=("model-a",)),
        Spending(5),
        models,
        answers_folder=folder,
    )
    assert "the server was busy" in result.not_completed_reason
    saved = {file.name: file.read_text() for file in folder.iterdir()}
    assert saved == {"model-a.first-answer.txt": "I found nothing."}


def test_an_answer_that_breaks_the_core_is_saved(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    scope = _change(repo)
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    answer = '{"findings": [{"path": "a\\u0000b", "title": "t"}]}'
    result = review_change(
        repo,
        scope,
        replace(SETTINGS, reviewers=("model-a",)),
        Spending(5),
        MadeUpModels({"model-a": [answer]}),
        answers_folder=folder,
    )
    assert "its answer broke the core" in result.not_completed_reason
    saved = {file.name: file.read_text() for file in folder.iterdir()}
    assert saved == {"model-a.txt": answer}


def test_an_answer_that_cannot_be_saved_does_not_stop_the_review(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    scope = _change(repo)
    not_a_folder = tmp_path_factory.mktemp("out") / "findings.answers"
    not_a_folder.write_text("a file where the folder should be")
    models = MadeUpModels({"model-a": [findings_answer(WRONG_SIGN)]})
    lines: list[str] = []
    result = review_change(
        repo,
        scope,
        replace(SETTINGS, reviewers=("model-a",)),
        Spending(5),
        models,
        lines.append,
        answers_folder=not_a_folder,
    )
    assert result.not_completed_reason == ""
    assert [candidate.title for candidate in result.candidates] == ["add subtracts"]
    assert any("could not be saved" in line for line in lines)
