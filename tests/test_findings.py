"""Tests for the findings file: its shape, reading, writing and checking it."""

import json
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import pytest

from ai_code_review.findings import (
    FORMAT,
    Candidate,
    Finding,
    FindingsError,
    FindingsFile,
    Reproduction,
    finding_id,
    fold_candidates,
    parse_findings_file,
    read_findings_file,
    write_findings_file,
)

REPRODUCTION = Reproduction(
    test_path="tests/test_total.py",
    test_text="def test_total():\n    assert total([1, 2]) == 3\n",
    test_command="uv run pytest",
    input_source="spec",
    input_reference="docs/SPEC.md:12",
    failed_on_head=True,
    failed_on_base=False,
)
SUGGESTION = Finding(
    id="aaa111",
    kind="suggestion",
    path="app/total.py",
    line=4,
    anchor="return sum(items)",
    title="The name says less than the function does",
    body="Rename it.",
    raised_by=("openai/gpt-6.2-sol",),
)
CRITICAL = replace(
    SUGGESTION,
    id="bbb222",
    kind="critical",
    evidence="reproduction",
    reproduction=REPRODUCTION,
)
COMPLETED = FindingsFile(
    base_commit="base1",
    head_commit="head1",
    completed=True,
    last_reviewed_commit="head1",
    rounds=1,
    cost_usd=0.4,
    pull_request_cost_usd=0.4,
    cost_by_model_usd={"openai/gpt-6.2-sol": 0.3, "claude-opus-5-6": 0.1},
    seconds=95.0,
    seconds_by_model={"openai/gpt-6.2-sol": 80.0, "claude-opus-5-6": 12.5},
    findings=(SUGGESTION, CRITICAL),
)


def _as_written(file: FindingsFile) -> dict[str, Any]:
    return json.loads(json.dumps({"format": FORMAT, **asdict(file)}))


def test_a_findings_file_reads_back_as_it_was_written(tmp_path: Path) -> None:
    path = tmp_path / "findings.json"
    write_findings_file(COMPLETED, path)
    assert read_findings_file(path) == COMPLETED


def test_a_critical_without_evidence_is_refused_when_written_and_when_read(
    tmp_path: Path,
) -> None:
    bare = replace(CRITICAL, evidence="", reproduction=None)
    file = replace(COMPLETED, findings=(bare,))
    with pytest.raises(FindingsError, match="without evidence"):
        write_findings_file(file, tmp_path / "findings.json")
    with pytest.raises(FindingsError, match="without evidence"):
        parse_findings_file(_as_written(file))


@pytest.mark.parametrize(
    "changed",
    [
        {"failed_on_head": False},
        {"failed_on_base": True},
        {"input_source": "the_model_made_it_up"},
        {"input_reference": ""},
    ],
)
def test_a_critical_whose_reproduction_does_not_show_the_defect_is_refused(
    changed: dict[str, Any],
) -> None:
    critical = replace(CRITICAL, reproduction=replace(REPRODUCTION, **changed))
    with pytest.raises(FindingsError):
        parse_findings_file(_as_written(replace(COMPLETED, findings=(critical,))))


def test_a_refused_write_leaves_the_earlier_file_as_it_was(tmp_path: Path) -> None:
    path = tmp_path / "findings.json"
    write_findings_file(COMPLETED, path)
    bare = replace(CRITICAL, evidence="", reproduction=None)
    with pytest.raises(FindingsError):
        write_findings_file(replace(COMPLETED, findings=(bare,)), path)
    assert read_findings_file(path) == COMPLETED
    assert [entry.name for entry in tmp_path.iterdir()] == ["findings.json"]


def test_a_review_that_did_not_complete_must_say_why() -> None:
    file = replace(COMPLETED, completed=False, findings=())
    with pytest.raises(FindingsError, match="says why"):
        parse_findings_file(_as_written(file))
    stopped = replace(file, not_completed_reason="the spending cap was reached")
    assert parse_findings_file(_as_written(stopped)) == stopped


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("completed"),
        lambda data: data.update(passed=True),
        lambda data: data.update(format=FORMAT + 1),
        lambda data: data.update(completed="yes"),
        lambda data: data.update(rounds=True),
        lambda data: data.update(rounds=-1),
        lambda data: data.update(findings={}),
        lambda data: data.update(cost_by_model_usd=[0.4]),
        lambda data: data.update(cost_by_model_usd={"a/model": "free"}),
        lambda data: data.update(cost_by_model_usd={"a/model": -1}),
        lambda data: data.update(seconds=-1),
        lambda data: data.update(seconds_by_model={"a/model": "slow"}),
        lambda data: data.update(seconds_by_model={"a/model": -1}),
        lambda data: data.update(last_reviewed_commit="another"),
        lambda data: data["findings"].append(data["findings"][0]),
        lambda data: data["findings"][0].update(kind="blocker"),
        lambda data: data["findings"][0].update(raised_by=[]),
        lambda data: data["findings"][0].update(raised_by="a model"),
        lambda data: data["findings"][0].update(line="4"),
        lambda data: data["findings"][0].pop("anchor"),
        lambda data: data["findings"][0].update(evidence="a_model_said_so"),
        lambda data: data["findings"][0].update(evidence="reproduction"),
        lambda data: data["findings"][1]["reproduction"].pop("test_text"),
        lambda data: data["findings"][1].update(reproduction="pytest"),
    ],
)
def test_a_findings_file_that_is_not_well_formed_is_refused(change: Any) -> None:
    data = _as_written(COMPLETED)
    change(data)
    with pytest.raises(FindingsError):
        parse_findings_file(data)


def test_a_findings_file_written_before_models_were_timed_reads_with_no_time() -> None:
    data = _as_written(COMPLETED)
    del data["seconds"], data["seconds_by_model"]
    older = replace(COMPLETED, seconds=0.0, seconds_by_model={})
    assert parse_findings_file(data) == older


def test_a_finding_says_who_called_it_critical_and_an_older_one_reads_as_not_known() -> (
    None
):
    called = replace(SUGGESTION, raised_as_critical_by=SUGGESTION.raised_by)
    file = replace(COMPLETED, findings=(called,))
    data = _as_written(file)
    assert parse_findings_file(data) == file
    del data["findings"][0]["raised_as_critical_by"]
    (older,) = parse_findings_file(data).findings
    assert older.raised_as_critical_by is None
    data["findings"][0]["raised_as_critical_by"] = ["another/model"]
    with pytest.raises(FindingsError, match="who did not raise it"):
        parse_findings_file(data)


@pytest.mark.parametrize("text", [None, "", "not json", "[]", '{"format": 1}'])
def test_a_file_that_is_missing_or_not_a_findings_file_is_refused(
    tmp_path: Path, text: str | None
) -> None:
    path = tmp_path / "findings.json"
    if text is not None:
        path.write_text(text)
    with pytest.raises(FindingsError):
        read_findings_file(path)


def test_a_finding_keeps_its_id_when_its_line_is_reindented_and_not_across_files() -> (
    None
):
    assert finding_id("a.py", "return  sum(items)") == finding_id(
        "a.py", "\treturn sum(items)"
    )
    assert finding_id("a.py", "return sum(items)") != finding_id(
        "b.py", "return sum(items)"
    )
    assert finding_id("a.py", "return sum(items)") != finding_id("a.py", "return 0")


def _candidate(
    model: str, line: str, critical: bool = False, title: str = ""
) -> Candidate:
    return Candidate(
        raised_by=(model,),
        claims_critical=critical,
        raised_as_critical_by=(model,) if critical else (),
        path="app/total.py",
        line=4,
        anchor=line,
        title=title or f"what {model} says",
        body="",
    )


def test_candidates_about_the_same_line_fold_into_one_that_names_each_reviewer() -> None:
    (folded,) = fold_candidates(
        [
            _candidate("model-a", "return sum(items)"),
            _candidate("model-b", "    return  sum(items)"),
            _candidate("model-a", "return sum(items)"),
        ]
    )
    assert folded.raised_by == ("model-a", "model-b")
    assert folded.title == "what model-a says"


def test_a_folded_candidate_claims_a_critical_if_any_reviewer_did_in_its_words() -> None:
    (folded,) = fold_candidates(
        [
            _candidate("model-a", "return sum(items)"),
            _candidate("model-b", "return sum(items)", critical=True),
            _candidate("model-c", "return sum(items)", critical=True),
        ]
    )
    assert folded.claims_critical
    assert folded.title == "what model-b says"
    assert folded.raised_by == ("model-a", "model-b", "model-c")
    assert folded.raised_as_critical_by == ("model-b", "model-c")


def test_candidates_about_different_lines_or_files_stay_apart_in_their_order() -> None:
    other_file = replace(_candidate("model-b", "return sum(items)"), path="app/tax.py")
    candidates = [
        _candidate("model-a", "return sum(items)"),
        _candidate("model-a", "items = []"),
        other_file,
    ]
    assert fold_candidates(candidates) == tuple(candidates)


ON_BOTH = replace(REPRODUCTION, failed_on_base=True)
PRE_EXISTING = replace(CRITICAL, kind="pre_existing", reproduction=ON_BOTH)


def test_a_pre_existing_finding_with_a_reproduction_that_fails_on_both_is_accepted() -> (
    None
):
    file = replace(COMPLETED, findings=(PRE_EXISTING,))
    assert parse_findings_file(_as_written(file)) == file


@pytest.mark.parametrize(
    "finding",
    [
        replace(PRE_EXISTING, reproduction=REPRODUCTION),
        replace(PRE_EXISTING, reproduction=replace(ON_BOTH, failed_on_head=False)),
        replace(PRE_EXISTING, evidence="", reproduction=None),
        replace(PRE_EXISTING, reproduction=replace(ON_BOTH, input_source="made_up")),
        replace(PRE_EXISTING, reproduction=replace(ON_BOTH, input_reference="")),
    ],
)
def test_a_pre_existing_finding_needs_a_reproduction_with_a_real_input_failing_on_both(
    finding: Finding,
) -> None:
    with pytest.raises(FindingsError):
        parse_findings_file(_as_written(replace(COMPLETED, findings=(finding,))))
