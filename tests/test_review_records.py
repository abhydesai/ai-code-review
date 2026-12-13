"""Tests for the records folder: which folders are refused and what a review leaves."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ai_code_review import cli
from ai_code_review.findings import FindingsFile
from ai_code_review.review_records import (
    RECORDS_VARIABLE,
    RecordsError,
    check_records_folder,
    records_folder,
    save_record,
)
from tests.temporary_git_repo import commit_files, git, start_repo


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    return start_repo(folder)


def _stand_in_review(
    monkeypatch: pytest.MonkeyPatch, calls: list[str], completed: bool = True
) -> None:
    """Stand in for the review: note the call and return a review with no findings."""

    def run_review(checkout: Path, base: str, head: str, *rest: Any, **named: Any) -> Any:
        calls.append(head)
        named["answers_folder"].mkdir(parents=True, exist_ok=True)
        (named["answers_folder"] / "model-a.txt").write_text("an answer")
        return FindingsFile(
            base_commit=base,
            head_commit=base,
            completed=completed,
            not_completed_reason="" if completed else "model-b did not answer",
            last_reviewed_commit=base if completed else "",
        )

    monkeypatch.setattr(cli, "run_review", run_review)


def test_a_folder_inside_a_repo_is_refused_unless_git_ignores_it(repo: Path) -> None:
    commit_files(repo, {".gitignore": "ignored-records/\n"})
    (repo / "kept").mkdir()
    for tracked in (repo, repo / "kept", repo / "not" / "made" / "yet"):
        with pytest.raises(RecordsError, match="is not ignored there"):
            check_records_folder(tracked)
    check_records_folder(repo / "ignored-records")
    check_records_folder(repo / "ignored-records" / "deeper")


def test_a_folder_outside_any_repo_is_accepted_before_it_exists(tmp_path: Path) -> None:
    check_records_folder(tmp_path / "records" / "not-made-yet")


def test_the_folder_is_read_from_the_variable_and_is_none_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert records_folder() is None
    monkeypatch.setenv(RECORDS_VARIABLE, str(tmp_path / "records"))
    assert records_folder() == (tmp_path / "records").resolve()


def test_a_record_is_filed_under_the_project_and_the_branch_under_review(
    repo: Path, tmp_path: Path
) -> None:
    commit_files(repo, {"app.py": "a\n"})
    git(repo, "checkout", "-q", "-b", "feature/scores")
    head = commit_files(repo, {"app.py": "b\n"})
    findings = tmp_path / "findings.json"
    findings.write_text("{}")
    answers = tmp_path / "findings.answers"
    answers.mkdir()
    (answers / "model-a.txt").write_text("an answer")
    at = datetime(2026, 12, 13, 9, 30, 5, tzinfo=UTC)

    copy = save_record(tmp_path / "records", repo, head, findings, answers, 24, at)

    change = tmp_path / "records" / "project" / "feature_scores"
    assert copy == change / f"20261213T093005Z-{head[:12]}-pr24.json"
    assert copy.read_text() == "{}"
    assert (copy.with_suffix(".answers") / "model-a.txt").read_text() == "an answer"

    findings.write_text('{"second": true}')
    second = save_record(tmp_path / "records", repo, head, findings, answers, 24, at)
    assert second == change / f"20261213T093005Z-{head[:12]}-2-pr24.json"
    assert copy.read_text() == "{}"


def test_a_commit_no_branch_points_at_is_filed_under_the_commit(
    repo: Path, tmp_path: Path
) -> None:
    first = commit_files(repo, {"app.py": "a\n"})
    commit_files(repo, {"app.py": "b\n"})
    # A detached checkout at the commit is not a branch.
    git(repo, "checkout", "-q", "--detach", first)
    findings = tmp_path / "findings.json"
    findings.write_text("{}")

    copy = save_record(tmp_path / "records", repo, first, findings, tmp_path / "none")

    assert copy.parent == tmp_path / "records" / "project" / first[:12]
    assert not copy.with_suffix(".answers").exists()


def test_run_stops_before_the_review_when_git_would_track_the_records(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    calls: list[str] = []
    _stand_in_review(monkeypatch, calls)
    monkeypatch.setenv(RECORDS_VARIABLE, str(repo / "records"))
    out = tmp_path / "findings.json"

    code = cli.main(["run", "--base", base, "--checkout", str(repo), "--out", str(out)])

    assert code == 1
    assert calls == []
    assert not out.exists()
    assert "is not ignored there" in capsys.readouterr().out


def test_run_records_the_review_and_a_record_that_fails_leaves_its_result(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    _stand_in_review(monkeypatch, [])
    out = tmp_path / "findings.json"
    run = ["run", "--base", base, "--checkout", str(repo), "--out", str(out)]

    monkeypatch.setenv(RECORDS_VARIABLE, str(tmp_path / "records"))
    assert cli.main([*run, "--pull-request", "7"]) == 0
    (copy,) = (tmp_path / "records" / "project" / "main").glob("*-pr7.json")
    assert copy.name.split("-")[1] == base[:12]
    assert copy.read_text() == out.read_text()
    assert (copy.with_suffix(".answers") / "model-a.txt").is_file()

    not_a_folder = tmp_path / "a-file"
    not_a_folder.write_text("")
    monkeypatch.setenv(RECORDS_VARIABLE, str(not_a_folder))
    assert cli.main(run) == 0
    assert "The review was not recorded" in capsys.readouterr().err


def test_a_review_that_did_not_complete_is_recorded_too(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    _stand_in_review(monkeypatch, [], completed=False)
    monkeypatch.setenv(RECORDS_VARIABLE, str(tmp_path / "records"))
    out = tmp_path / "findings.json"

    code = cli.main(["run", "--base", base, "--checkout", str(repo), "--out", str(out)])

    assert code == 1
    (copy,) = (tmp_path / "records" / "project" / "main").glob("*.json")
    assert copy.read_text() == out.read_text()
    assert (copy.with_suffix(".answers") / "model-a.txt").is_file()
