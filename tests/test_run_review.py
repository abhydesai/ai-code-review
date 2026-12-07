"""Tests for one whole review and for the second round, with made-up models."""

import json
import shlex
import sys
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ai_code_review.findings import FindingsFile, check_findings_file
from ai_code_review.gate import decide_gate
from ai_code_review.models import ModelError
from ai_code_review.run_review import run_review
from ai_code_review.scope import ScopeError
from ai_code_review.settings import read_settings
from ai_code_review.test_runs import TEST_LAUNCHER_VARIABLE
from tests.made_up_models import MadeUpModels, findings_answer
from tests.temporary_git_repo import commit_files, start_repo

PYTHON = shlex.quote(sys.executable)
VERIFIER = "claude-opus-5-5"
RIGHT = "def add(a, b):\n    return a + b\n"
WRONG = "def add(a, b):\n    return a - b\n"
NO_RUNNER = 'reviewers = ["model-a"]\ntest_commands = ["no-such-runner"]\n'
TWICE = "def twice(a):\n    return a * 2\n"
WRONG_SIGN = {
    "path": "app.py",
    "line": 2,
    "kind": "critical",
    "title": "add subtracts",
    "body": "It returns a - b.",
}
REPRODUCTION = {
    "test_path": "check_add.py",
    "test_text": "import app\nassert app.add(1, 2) == 3\n",
    "test_command": PYTHON,
    "input_source": "caller",
    "input_reference": "app.py:1",
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def _base(repo: Path, more_settings: str = "") -> str:
    """Commit correct code and settings that run a test file as a Python script."""
    settings = f'reviewers = ["model-a"]\ntest_commands = [{json.dumps(PYTHON)}]\n'
    files = {
        "app.py": RIGHT,
        "other.py": TWICE,
        ".ai-code-review.toml": settings + more_settings,
    }
    return commit_files(repo, dict(files))


def _first_round(repo: Path) -> tuple[str, FindingsFile]:
    """Review a change that breaks `add`, and return the base and the findings file."""
    base = _base(repo)
    head = commit_files(repo, {"app.py": WRONG})
    models = MadeUpModels(
        {"model-a": [findings_answer(WRONG_SIGN)], VERIFIER: [REPRODUCTION]}
    )
    return base, run_review(repo, base, head, ask=models)


def _passes(repo: Path, file: FindingsFile) -> bool:
    return decide_gate(file, read_settings(repo, file.base_commit)).passed


def test_a_defect_shown_by_a_reproduction_is_an_open_critical_and_fails_the_gate(
    repo: Path,
) -> None:
    base, file = _first_round(repo)
    check_findings_file(file)
    (finding,) = file.findings
    assert (finding.kind, finding.evidence, finding.settled_at) == (
        "critical",
        "reproduction",
        "",
    )
    assert (file.completed, file.rounds, file.base_commit) == (True, 1, base)
    assert file.cost_usd == pytest.approx(0.2)
    assert file.cost_by_model_usd == pytest.approx({"model-a": 0.1, VERIFIER: 0.1})
    assert file.seconds_by_model == pytest.approx({"model-a": 2.0, VERIFIER: 2.0})
    assert file.seconds > 0
    assert not _passes(repo, file)


def test_a_findings_file_records_the_version_set_in_pyproject(repo: Path) -> None:
    _, file = _first_round(repo)
    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    project = tomllib.loads(pyproject.read_text())["project"]
    assert file.core_version == project["version"]


def test_the_next_review_settles_a_critical_when_its_reproduction_passes(
    repo: Path,
) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    models = MadeUpModels({"model-a": [findings_answer()]})
    second = run_review(repo, base, head, previous=first, ask=models)
    (finding,) = second.findings
    assert (finding.kind, finding.settled_at) == ("critical", head)
    assert (second.rounds, second.last_reviewed_commit) == (1, head)
    assert second.pull_request_cost_usd == pytest.approx(0.3)
    assert _passes(repo, second)


def test_a_critical_stays_open_when_the_models_stop_mentioning_it(repo: Path) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"notes.md": "Still broken.\n"})
    models = MadeUpModels({"model-a": [findings_answer()]})
    second = run_review(repo, base, head, previous=first, ask=models)
    (finding,) = second.findings
    assert (finding.kind, finding.settled_at) == ("critical", "")
    assert second.rounds == 2
    assert not _passes(repo, second)


def test_from_the_second_review_a_new_critical_needs_a_line_changed_since_the_last(
    repo: Path,
) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"other.py": "def twice(a):\n    return a\n"})
    on_an_old_line = {**WRONG_SIGN, "line": 1, "title": "add has a bad name"}
    on_a_new_line = {**WRONG_SIGN, "path": "other.py", "title": "twice does not double"}
    again = {**WRONG_SIGN, "title": "the same defect in other words"}
    new_reproduction = {
        **REPRODUCTION,
        "test_path": "check_twice.py",
        "test_text": "import other\nassert other.twice(2) == 4\n",
        "input_reference": "other.py:1",
    }
    models = MadeUpModels(
        {
            "model-a": [findings_answer(on_an_old_line, on_a_new_line, again)],
            VERIFIER: [new_reproduction],
        }
    )
    second = run_review(repo, base, head, previous=first, ask=models)
    kinds = {finding.title: finding.kind for finding in second.findings}
    assert kinds == {
        "add subtracts": "critical",
        "add has a bad name": "suggestion",
        "twice does not double": "critical",
    }
    assert models.verifier_calls() == 1
    assert "twice does not double" in models.prompts[-1]
    assert second.rounds == 2


def test_a_review_whose_reviewer_fails_is_not_completed_and_keeps_its_cost(
    repo: Path,
) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    models = MadeUpModels({"model-a": [ModelError("the server was busy")]})
    second = run_review(repo, base, head, previous=first, ask=models)
    assert not second.completed
    assert "model-a did not answer" in second.not_completed_reason
    assert second.last_reviewed_commit == first.head_commit
    assert second.pull_request_cost_usd == pytest.approx(0.3)
    assert not _passes(repo, second)


def test_a_model_key_in_a_not_completed_reason_is_replaced_in_the_findings_file(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "made-up-openrouter-key")
    base = _base(repo)
    head = commit_files(repo, {"app.py": WRONG})
    failure = ModelError("Invalid header value b'Bearer made-up-openrouter-key'")
    file = run_review(repo, base, head, ask=MadeUpModels({"model-a": [failure]}))
    assert "model-a did not answer" in file.not_completed_reason
    assert "made-up-openrouter-key" not in file.not_completed_reason


def test_a_verifier_that_fails_leaves_the_review_not_completed(repo: Path) -> None:
    base = _base(repo)
    head = commit_files(repo, {"app.py": WRONG})
    models = MadeUpModels(
        {"model-a": [findings_answer(WRONG_SIGN)], VERIFIER: [ModelError("refusal")]}
    )
    file = run_review(repo, base, head, ask=models)
    assert "the verifier did not answer" in file.not_completed_reason
    assert file.findings == ()


def test_no_model_is_called_once_the_pull_request_has_spent_its_cap(repo: Path) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    spent = replace(first, pull_request_cost_usd=10.0)
    models = MadeUpModels({"model-a": [findings_answer()]})
    second = run_review(repo, base, head, previous=spent, ask=models)
    assert models.asked == []
    assert "spending cap" in second.not_completed_reason


def test_a_review_stops_as_not_completed_when_it_reaches_its_own_cap(repo: Path) -> None:
    base = _base(repo, "spending_cap_per_review_usd = 0.05\n")
    head = commit_files(repo, {"app.py": WRONG})
    models = MadeUpModels(
        {"model-a": [findings_answer(WRONG_SIGN)], VERIFIER: [REPRODUCTION]}
    )
    file = run_review(repo, base, head, ask=models)
    assert not file.completed
    assert "spending cap" in file.not_completed_reason
    assert models.verifier_calls() == 0


def test_suggestions_past_the_limit_are_left_out_and_counted(repo: Path) -> None:
    base = _base(repo, "max_suggestions_per_round = 1\n")
    head = commit_files(repo, {"app.py": "def add(a, b):\n    c = a\n    return c + b\n"})
    suggestions: list[dict[str, Any]] = [
        {"path": "app.py", "line": line, "kind": "suggestion", "title": f"about {line}"}
        for line in (1, 2, 3)
    ]
    models = MadeUpModels({"model-a": [findings_answer(*suggestions)]})
    file = run_review(repo, base, head, ask=models)
    assert [finding.title for finding in file.findings] == ["about 1"]
    assert (file.suggestions_left_out, file.pre_existing_left_out) == (2, 0)


def test_a_weakened_check_fails_the_gate_until_the_change_no_longer_weakens_it(
    repo: Path,
) -> None:
    base = _base(repo)
    head = commit_files(repo, {"app.py": RIGHT + "import os  # noqa: F401\n"})
    models = MadeUpModels({"model-a": [findings_answer()] * 3})
    first = run_review(repo, base, head, ask=models)
    (finding,) = first.findings
    assert (finding.kind, finding.evidence, finding.line) == (
        "critical",
        "weakened_check",
        3,
    )
    still = commit_files(repo, {"notes.md": "Still there.\n"})
    second = run_review(repo, base, still, previous=first, ask=models)
    assert [f.settled_at for f in second.findings] == [""]
    fixed = commit_files(repo, {"app.py": RIGHT})
    third = run_review(repo, base, fixed, previous=second, ask=models)
    assert [f.settled_at for f in third.findings] == [fixed]
    assert _passes(repo, third)


PYTEST_SETTINGS = '[tool.pytest.ini_options]\naddopts = "--cov-fail-under=80"\n'


def test_a_changed_check_setting_is_reported_and_does_not_fail_the_gate(
    repo: Path,
) -> None:
    _base(repo)
    base = commit_files(repo, {"pyproject.toml": PYTEST_SETTINGS})
    changed = PYTEST_SETTINGS + 'asyncio_mode = "auto"\n'
    head = commit_files(repo, {"pyproject.toml": changed})
    models = MadeUpModels({"model-a": [findings_answer()]})
    file = run_review(repo, base, head, ask=models)
    (finding,) = file.findings
    assert (finding.kind, finding.path) == ("suggestion", "pyproject.toml")
    assert _passes(repo, file)


def test_a_critical_an_earlier_version_raised_for_a_changed_setting_is_settled(
    repo: Path,
) -> None:
    _base(repo)
    base = commit_files(repo, {"pyproject.toml": PYTEST_SETTINGS})
    changed = PYTEST_SETTINGS + 'asyncio_mode = "auto"\n'
    head = commit_files(repo, {"pyproject.toml": changed})
    models = MadeUpModels({"model-a": [findings_answer()] * 2})
    first = run_review(repo, base, head, ask=models)
    (suggestion,) = first.findings
    as_before = replace(suggestion, kind="critical", evidence="weakened_check")
    earlier = replace(first, findings=(as_before,), rounds=1)
    still = commit_files(repo, {"notes.md": "The setting is still changed.\n"})
    second = run_review(repo, base, still, previous=earlier, ask=models)
    assert [f.settled_at for f in second.findings] == [still]
    assert _passes(repo, second)


def test_a_deleted_test_file_is_reported_and_does_not_fail_the_gate(repo: Path) -> None:
    _base(repo)
    base = commit_files(repo, {"tests/test_app.py": "def test_adds():\n    pass\n"})
    head = commit_files(repo, {"tests/test_app.py": None})
    models = MadeUpModels({"model-a": [findings_answer()]})
    file = run_review(repo, base, head, ask=models)
    (finding,) = file.findings
    assert (finding.kind, finding.path) == ("suggestion", "tests/test_app.py")
    assert _passes(repo, file)


def test_a_change_with_no_diff_completes_without_a_model_call(repo: Path) -> None:
    base = _base(repo)
    models = MadeUpModels({})
    file = run_review(repo, base, base, ask=models)
    assert (file.completed, file.findings, models.asked) == (True, (), [])


def test_a_name_that_is_not_a_commit_is_refused(repo: Path) -> None:
    base = _base(repo)
    with pytest.raises(ScopeError):
        run_review(repo, base, "no-such-commit", ask=MadeUpModels({}))


def test_a_settled_critical_is_open_again_when_the_defect_comes_back(repo: Path) -> None:
    base, first = _first_round(repo)
    fixed = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    models = MadeUpModels({"model-a": [findings_answer()] * 2})
    second = run_review(repo, base, fixed, previous=first, ask=models)
    assert _passes(repo, second)
    back = commit_files(repo, {"app.py": WRONG})
    third = run_review(repo, base, back, previous=second, ask=models)
    (finding,) = third.findings
    assert (finding.kind, finding.settled_at) == ("critical", "")
    assert not _passes(repo, third)


def test_a_change_to_a_file_whose_name_git_quotes_is_still_reviewed(repo: Path) -> None:
    base = _base(repo)
    head = commit_files(repo, {'ev"il.py': "import os  # noqa: F401\n"})
    models = MadeUpModels({"model-a": [findings_answer()]})
    file = run_review(repo, base, head, ask=models)
    assert len(models.asked) == 1
    (finding,) = file.findings
    assert (finding.path, finding.kind) == ('ev"il.py', "critical")


def test_a_reproduction_that_cannot_be_run_at_all_leaves_the_review_not_completed(
    repo: Path,
) -> None:
    base = _base(repo)
    commit_files(
        repo,
        {".ai-code-review.toml": NO_RUNNER},
    )
    base = commit_files(repo, {"notes.md": "A base whose test command cannot start.\n"})
    head = commit_files(repo, {"app.py": WRONG})
    reproduction = {**REPRODUCTION, "test_command": "no-such-runner"}
    models = MadeUpModels(
        {"model-a": [findings_answer(WRONG_SIGN)], VERIFIER: [reproduction]}
    )
    file = run_review(repo, base, head, ask=models)
    assert not file.completed
    assert "could not be run" in file.not_completed_reason


def test_an_earlier_critical_that_cannot_be_run_again_stops_the_review_and_stays_settled(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, first = _first_round(repo)
    fixed = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    earlier = MadeUpModels({"model-a": [findings_answer()]})
    second = run_review(repo, base, fixed, previous=first, ask=earlier)
    assert second.findings[0].settled_at == fixed
    head = commit_files(repo, {"notes.md": "More.\n"})
    monkeypatch.setenv(TEST_LAUNCHER_VARIABLE, str(repo / "no-such-launcher"))
    models = MadeUpModels({"model-a": [findings_answer()]})
    third = run_review(repo, base, head, previous=second, ask=models)
    assert not third.completed
    assert "could not be run again" in third.not_completed_reason
    assert models.asked == []
    assert third.findings[0].settled_at == fixed


def test_a_review_reports_each_step_as_it_ends(repo: Path) -> None:
    base, first = _first_round(repo)
    head = commit_files(repo, {"app.py": RIGHT, "notes.md": "Fixed.\n"})
    models = MadeUpModels({"model-a": [findings_answer()]})
    lines: list[str] = []
    run_review(repo, base, head, previous=first, ask=models, report=lines.append)
    assert lines == [
        "1 file changed, 0 weakened checks found",
        "1 earlier critical checked again, 0 still open",
        "model-a answered: 0 findings; $0.10 spent so far",
    ]


def test_a_review_replaces_the_answers_an_earlier_review_saved(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    folder.mkdir()
    (folder / "model-of-an-earlier-review.txt").write_text("{}")
    base = _base(repo)
    head = commit_files(repo, {"app.py": WRONG})
    models = MadeUpModels({"model-a": [findings_answer()]})
    file = run_review(repo, base, head, ask=models, answers_folder=folder)
    assert file.completed
    assert [saved.name for saved in folder.iterdir()] == ["model-a.txt"]


def test_a_review_that_asks_no_reviewer_keeps_the_answers_saved_earlier(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    folder.mkdir()
    (folder / "model-a.txt").write_text("{}")
    base = _base(repo)
    run_review(repo, base, base, ask=MadeUpModels({}), answers_folder=folder)
    assert [saved.name for saved in folder.iterdir()] == ["model-a.txt"]


def test_a_reviewer_whose_first_answer_cannot_be_read_is_asked_again_and_both_are_saved(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    base = _base(repo)
    head = commit_files(repo, {"notes.md": "A note.\n"})
    models = MadeUpModels({"model-a": ["I found nothing.", findings_answer()]})
    lines: list[str] = []
    file = run_review(
        repo, base, head, ask=models, report=lines.append, answers_folder=folder
    )
    assert file.completed
    assert any("model-a was asked again" in line for line in lines)
    assert (folder / "model-a.first-answer.txt").read_text() == "I found nothing."
    assert json.loads((folder / "model-a.txt").read_text()) == {"findings": []}


def test_a_reviewer_whose_second_answer_cannot_be_read_leaves_the_review_not_completed(
    repo: Path,
) -> None:
    base = _base(repo)
    head = commit_files(repo, {"notes.md": "A note.\n"})
    models = MadeUpModels({"model-a": ["", "Still no JSON."]})
    file = run_review(repo, base, head, ask=models)
    assert not file.completed
    assert "not the JSON object asked for" in file.not_completed_reason
    assert models.answers["model-a"] == []


def test_a_reviewer_with_an_empty_answer_is_reported_as_such(repo: Path) -> None:
    base = _base(repo)
    head = commit_files(repo, {"notes.md": "A note.\n"})
    file = run_review(repo, base, head, ask=MadeUpModels({"model-a": [""]}))
    assert "model-a did not answer: its answer was empty" in file.not_completed_reason


def test_a_model_key_in_a_reviewers_answer_is_replaced_in_the_saved_answer(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("out") / "findings.answers"
    base = _base(repo)
    head = commit_files(repo, {"notes.md": "A note.\n"})
    answer = json.dumps({"findings": [], "note": "made-up-openrouter-key"})
    run_review(
        repo, base, head, ask=MadeUpModels({"model-a": [answer]}), answers_folder=folder
    )
    saved = (folder / "model-a.txt").read_text()
    assert "made-up-openrouter-key" not in saved
    assert "[OPENROUTER_API_KEY]" in saved
