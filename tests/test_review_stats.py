"""Tests for `taken` and `stats`: what is counted for each model, and what is refused."""

from pathlib import Path
from typing import Any

import pytest

from ai_code_review import cli
from ai_code_review.findings import Finding, FindingsFile, write_findings_file
from ai_code_review.review_records import (
    RECORDS_VARIABLE,
    RecordsError,
    read_records,
)
from ai_code_review.review_stats import NOT_COMPLETED, count_by_model
from ai_code_review.taken_findings import TAKEN_FILE, read_taken, record_taken


def _finding(finding_id: str, kind: str, *raised_by: str, body: str = "") -> Finding:
    return Finding(
        id=finding_id,
        kind=kind,
        path="app.py",
        line=1,
        anchor="a",
        title="A finding",
        body=body,
        raised_by=raised_by,
        evidence="weakened_check" if kind == "critical" else "",
    )


def _record(
    records: Path, name: str, commit: str, *findings: Finding, completed: bool = True
) -> None:
    """Write a recorded review at `<project>/<change>/<file name>` under the folder."""
    file = FindingsFile(
        base_commit="base",
        head_commit=commit,
        completed=completed,
        not_completed_reason="" if completed else "model-b did not answer",
        last_reviewed_commit=commit if completed else "",
        cost_by_model_usd={"model-a": 0.5, "model-b": 0.25},
        seconds_by_model={"model-a": 30.0},
        findings=findings,
    )
    path = records / name
    path.parent.mkdir(parents=True, exist_ok=True)
    write_findings_file(file, path)


def _counts(rows: list[Any]) -> dict[tuple[str, str], tuple[int, int, int, int, int]]:
    return {
        (row.round, row.model): (
            row.criticals_raised,
            row.criticals_confirmed,
            row.suggestions,
            row.suggestions_taken,
            row.shared,
        )
        for row in rows
    }


def test_each_model_is_counted_for_what_it_raised_in_the_review_that_first_had_it(
    tmp_path: Path,
) -> None:
    confirmed = _finding("c1", "critical", "model-a")
    not_confirmed = _finding(
        "s1", "suggestion", "model-a", "model-b", body="Raised as critical. No proof."
    )
    plain = _finding("s2", "suggestion", "model-b")
    later = _finding("s3", "suggestion", "model-b")
    change = "project/feature"
    _record(tmp_path, f"{change}/20261213T090000Z-aaa111-pr4.json", "aaa111", confirmed)
    _record(tmp_path, f"{change}/20261213T093000Z-bbb222-pr4.json", "bbb222")
    _record(tmp_path, f"{change}/20261213T091500Z-aaa111-2.json", "x", completed=False)
    _record(
        tmp_path,
        f"{change}/20261213T100000Z-bbb222-2-pr4.json",
        "bbb222",
        confirmed,
        not_confirmed,
        plain,
    )
    _record(tmp_path, "project/other/20261213T080000Z-ccc333.json", "ccc333", later)
    records, unread = read_records(tmp_path)
    taken = {("project", "feature"): {"s1", "s3"}}

    rows = count_by_model(records, taken)

    assert unread == []
    feature = _counts([row for row in rows if row.change == "feature"])
    assert feature == {
        ("1", "model-a"): (1, 1, 0, 0, 0),
        ("1", "model-b"): (0, 0, 0, 0, 0),
        (NOT_COMPLETED, "model-a"): (0, 0, 0, 0, 0),
        (NOT_COMPLETED, "model-b"): (0, 0, 0, 0, 0),
        # Two completed reviews of one commit are one round. The second first had s1
        # and s2; c1 was counted in round 1.
        ("2", "model-a"): (1, 0, 1, 1, 1),
        ("2", "model-b"): (1, 0, 2, 1, 1),
    }
    other = [row for row in rows if row.change == "other"]
    # s3 is taken in another change only, so it is not taken here.
    assert _counts(other)[("1", "model-b")] == (0, 0, 1, 0, 0)
    first = next(row for row in rows if (row.round, row.model) == ("1", "model-a"))
    assert (first.pull_request, first.cost_usd, first.seconds) == (4, 0.5, 30.0)


def test_a_file_that_is_not_a_findings_file_is_listed_and_left_out(
    tmp_path: Path,
) -> None:
    _record(tmp_path, "project/main/20261213T090000Z-aaa111.json", "aaa111")
    broken = tmp_path / "project" / "main" / "20261213T100000Z-bbb222.json"
    broken.write_text("{}")
    (tmp_path / "project" / "main" / TAKEN_FILE).write_text("[]")

    records, unread = read_records(tmp_path, "project")

    assert [record.review.head_commit for record in records] == ["aaa111"]
    assert unread == [broken]
    assert read_records(tmp_path, "another") == ([], [])


def test_taken_adds_ids_to_the_change_that_holds_them_and_refuses_the_rest(
    tmp_path: Path,
) -> None:
    shared = _finding("s1", "suggestion", "model-a")
    only_here = _finding("s2", "suggestion", "model-a")
    _record(tmp_path, "project/one/20261213T090000Z-aaa111.json", "aaa111", shared)
    _record(
        tmp_path, "project/two/20261213T100000Z-bbb222.json", "bbb222", shared, only_here
    )
    found, _ = read_records(tmp_path, "project")

    assert record_taken(tmp_path, "project", found, ["s2"]) == {"two": ["s2"]}
    with pytest.raises(RecordsError, match="is in 2 changes of project: one, two"):
        record_taken(tmp_path, "project", found, ["s1"])
    with pytest.raises(RecordsError, match="holds finding zzz"):
        record_taken(tmp_path, "project", found, ["zzz"])
    record_taken(tmp_path, "project", found, ["s1"], change="two")

    assert read_taken(tmp_path / "project" / "two" / TAKEN_FILE) == {"s1", "s2"}
    assert read_taken(tmp_path / "project" / "one" / TAKEN_FILE) == set()


def test_the_commands_count_a_taken_suggestion_and_need_the_records_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    checkout = tmp_path / "project"
    checkout.mkdir()
    records = tmp_path / "records"
    assert cli.main(["stats"]) == 1
    assert f"{RECORDS_VARIABLE} is not set" in capsys.readouterr().out
    monkeypatch.setenv(RECORDS_VARIABLE, str(records))
    suggestion = _finding("s1", "suggestion", "model-a")
    _record(records, "project/main/20261213T090000Z-aaa111.json", "aaa111", suggestion)

    assert cli.main(["taken", "--checkout", str(checkout), "s1"]) == 0
    assert cli.main(["taken", "--checkout", str(checkout), "zzz"]) == 1
    capsys.readouterr()
    assert cli.main(["stats", "--project", "project"]) == 0

    (row,) = [line for line in capsys.readouterr().out.splitlines() if "model-a" in line]
    assert row.split() == [
        "project",
        "main",
        "1",
        "model-a",
        "0",
        "0",
        "1",
        "1",
        "0",
        "$0.50",
        "30",
    ]
