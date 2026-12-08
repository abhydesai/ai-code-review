"""Tests for the `run` and `gate` commands: what they write and how they exit."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ai_code_review import cli
from ai_code_review.findings import (
    Finding,
    FindingsFile,
    read_findings_file,
    write_findings_file,
)
from tests.temporary_git_repo import commit_files, start_repo

WEAKENED = Finding(
    id="aaa111",
    kind="critical",
    path="app.py",
    line=3,
    anchor="import os  # noqa",
    title="The change weakens a check",
    body="Found without a model.",
    raised_by=("ai-code-review",),
    evidence="weakened_check",
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    folder.mkdir()
    return start_repo(folder)


def _file(base: str, *findings: Finding, completed: bool = True) -> FindingsFile:
    """A findings file for a review of the commit that is also the base."""
    return FindingsFile(
        base_commit=base,
        head_commit=base,
        completed=completed,
        not_completed_reason="" if completed else "model-a did not answer",
        last_reviewed_commit=base if completed else "",
        rounds=1 if findings else 0,
        findings=findings,
    )


def test_run_writes_the_findings_file_and_prints_the_open_findings(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    out = tmp_path / "findings.json"
    seen: list[Any] = []
    answers_folders: list[Path] = []

    def run_review(
        checkout: Path,
        base: str,
        head: str,
        previous: Any,
        report: Any,
        answers_folder: Path,
        settings: Any,
    ) -> FindingsFile:
        seen.append((checkout, base, head, previous))
        answers_folders.append(answers_folder)
        report("model-a answered: 1 finding; $0.10 spent so far")
        return _file(base, WEAKENED)

    monkeypatch.setattr(cli, "run_review", run_review)
    arguments = ["run", "--base", base, "--checkout", str(repo), "--out", str(out)]
    assert cli.main(arguments) == 0
    assert read_findings_file(out) == _file(base, WEAKENED)
    assert seen[0] == (repo, base, "HEAD", None)
    assert answers_folders[0] == tmp_path / "findings.answers"
    printed = capsys.readouterr()
    assert "critical  app.py:3  The change weakens a check" in printed.out
    assert "Rounds that ended with an open critical: 1." in printed.out
    assert "model-a answered" in printed.err
    assert "model-a answered" not in printed.out
    assert cli.main(arguments) == 0
    assert seen[1][3] == _file(base, WEAKENED)


def test_run_exits_with_an_error_when_the_review_did_not_complete(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    monkeypatch.setattr(cli, "run_review", lambda *a, **k: _file(base, completed=False))
    out = tmp_path / "findings.json"
    assert cli.main(["run", "--base", base, "--out", str(out)]) == 1
    assert "did not complete: model-a did not answer" in capsys.readouterr().out


def test_gate_passes_a_clean_review_and_fails_one_with_an_open_critical(
    repo: Path, tmp_path: Path, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    path = tmp_path / "findings.json"
    arguments = ["gate", "--findings", str(path), "--checkout", str(repo)]
    write_findings_file(_file(base), path)
    assert cli.main(arguments) == 0
    assert capsys.readouterr().out.startswith("PASS")
    assert "Round" not in cli.describe_review(_file(base))
    write_findings_file(_file(base, WEAKENED), path)
    assert cli.main(arguments) == 1
    assert "- 1 open critical finding\n" in capsys.readouterr().out
    write_findings_file(_file(base, replace(WEAKENED, settled_at="head1")), path)
    assert cli.main(arguments) == 0


def test_gate_fails_without_a_usable_findings_file(
    repo: Path, tmp_path: Path, capsys: Any
) -> None:
    commit_files(repo, {"app.py": "a\n"})
    path = tmp_path / "findings.json"
    arguments = ["gate", "--findings", str(path), "--checkout", str(repo)]
    assert cli.main(arguments) == 1
    path.write_text('{"format": 1, "completed": true}')
    assert cli.main(arguments) == 1
    printed = capsys.readouterr().out.splitlines()
    assert [line[:5] for line in printed] == ["FAIL:", "FAIL:"]


def test_gate_fails_a_findings_file_that_is_a_review_of_another_commit(
    repo: Path, tmp_path: Path, capsys: Any
) -> None:
    reviewed = commit_files(repo, {"app.py": "a\n"})
    path = tmp_path / "findings.json"
    write_findings_file(_file(reviewed), path)
    commit_files(repo, {"app.py": "b\n"})
    arguments = ["gate", "--findings", str(path), "--checkout", str(repo)]
    assert cli.main(arguments) == 1
    assert "is not a review of HEAD" in capsys.readouterr().out
    assert cli.main([*arguments, "--head", reviewed]) == 0


def test_run_does_not_take_up_a_findings_file_left_by_another_change(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    out = tmp_path / "findings.json"
    left_behind = replace(
        _file(base), head_commit="f" * 40, last_reviewed_commit="f" * 40
    )
    write_findings_file(left_behind, out)
    seen: list[Any] = []

    def run_review(
        checkout: Path, base: str, head: str, previous: Any, **more: Any
    ) -> FindingsFile:
        seen.append(previous)
        return _file(base)

    monkeypatch.setattr(cli, "run_review", run_review)
    assert (
        cli.main(["run", "--base", base, "--checkout", str(repo), "--out", str(out)]) == 0
    )
    assert seen == [None]
    assert "is from another change" in capsys.readouterr().out
    write_findings_file(left_behind, tmp_path / "given.json")
    given = ["--previous", str(tmp_path / "given.json")]
    cli.main(["run", "--base", base, "--checkout", str(repo), "--out", str(out), *given])
    assert seen[1] == left_behind


def test_run_reads_the_settings_on_disk_and_a_named_file_in_their_place(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    base = commit_files(repo, {".ai-code-review.toml": "reviewers = ['a/committed']\n"})
    (repo / ".ai-code-review.toml").write_text("reviewers = ['a/on-disk']\n")
    named = tmp_path / "named.toml"
    named.write_text("reviewers = ['a/named']\n")
    seen: list[Any] = []

    def run_review(*given: Any, settings: Any, **more: Any) -> FindingsFile:
        seen.append(settings.reviewers)
        return _file(base)

    monkeypatch.setattr(cli, "run_review", run_review)
    arguments = ["run", "--base", base, "--checkout", str(repo)]
    out = ["--out", str(tmp_path / "findings.json")]
    assert cli.main([*arguments, *out]) == 0
    assert cli.main([*arguments, *out, "--settings", str(named)]) == 0
    assert seen == [("a/on-disk",), ("a/named",)]
    missing = ["--settings", str(tmp_path / "missing.toml")]
    assert cli.main([*arguments, *out, *missing]) == 1
    assert "missing.toml is not a file" in capsys.readouterr().out


def test_gate_reads_the_settings_on_disk_as_run_does(
    repo: Path, tmp_path: Path, capsys: Any
) -> None:
    base = commit_files(repo, {".ai-code-review.toml": "round_cap = 6\n"})
    path = tmp_path / "findings.json"
    write_findings_file(replace(_file(base, WEAKENED), rounds=2), path)
    arguments = ["gate", "--findings", str(path), "--checkout", str(repo)]
    cli.main(arguments)
    assert "the cap is" not in capsys.readouterr().out
    (repo / ".ai-code-review.toml").write_text("round_cap = 2\nround_warning = 1\n")
    assert cli.main(arguments) == 1
    assert "2 rounds, and the cap is 2" in capsys.readouterr().out
