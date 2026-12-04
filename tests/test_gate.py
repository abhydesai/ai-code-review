"""Tests for the gate: pass or fail from a findings file, and the count of rounds."""

from dataclasses import replace

from ai_code_review.findings import (
    Finding,
    FindingsFile,
    Reproduction,
)
from ai_code_review.gate import count_rounds, decide_gate
from ai_code_review.settings import Settings

SETTINGS = Settings()
SUGGESTION = Finding(
    id="aaa111",
    kind="suggestion",
    path="app/total.py",
    line=4,
    anchor="return sum(items)",
    title="A clearer name",
    body="Rename it.",
    raised_by=("a/model",),
)
REPRODUCTION = Reproduction(
    test_path="tests/test_total.py",
    test_text="def test_total():\n    assert False\n",
    test_command="uv run pytest",
    input_source="spec",
    input_reference="docs/SPEC.md:12",
    failed_on_head=True,
    failed_on_base=False,
)
CRITICAL = replace(
    SUGGESTION,
    id="bbb222",
    kind="critical",
    evidence="reproduction",
    reproduction=REPRODUCTION,
)
PRE_EXISTING = replace(
    CRITICAL,
    id="ccc333",
    kind="pre_existing",
    reproduction=replace(REPRODUCTION, failed_on_base=True),
)


def _completed(*findings: Finding, rounds: int = 0) -> FindingsFile:
    return FindingsFile(
        base_commit="base1",
        head_commit="head1",
        completed=True,
        last_reviewed_commit="head1",
        rounds=rounds,
        findings=findings,
    )


def test_a_completed_review_with_no_open_critical_passes() -> None:
    result = decide_gate(_completed(SUGGESTION, PRE_EXISTING), SETTINGS)
    assert result.passed
    assert result.reasons == ()


def test_an_open_critical_fails_and_a_settled_one_does_not() -> None:
    assert not decide_gate(_completed(CRITICAL, rounds=1), SETTINGS).passed
    settled = replace(CRITICAL, settled_at="head1")
    assert decide_gate(_completed(settled, rounds=1), SETTINGS).passed


def test_a_review_that_did_not_complete_fails_even_with_no_findings() -> None:
    file = FindingsFile(
        base_commit="base1",
        head_commit="head1",
        completed=False,
        not_completed_reason="one reviewer did not answer",
    )
    result = decide_gate(file, SETTINGS)
    assert not result.passed
    assert "one reviewer did not answer" in result.reasons[0]


def test_the_gate_warns_from_the_warning_round_and_still_passes() -> None:
    assert decide_gate(_completed(rounds=2), SETTINGS).warning == ""
    result = decide_gate(_completed(rounds=3), SETTINGS)
    assert result.passed
    assert "3 rounds of 6" in result.warning


def test_the_gate_fails_at_the_round_cap_even_with_no_open_critical() -> None:
    assert decide_gate(_completed(rounds=5), SETTINGS).passed
    result = decide_gate(_completed(rounds=6), SETTINGS)
    assert not result.passed
    assert "override" in result.reasons[0]


def test_an_override_lifts_the_round_cap_only_for_the_commit_it_names() -> None:
    file = _completed(rounds=6)
    assert decide_gate(file, SETTINGS, overridden_commit="head1").passed
    assert not decide_gate(file, SETTINGS, overridden_commit="an-earlier-head").passed


def test_an_override_does_not_pass_an_open_critical_or_an_incomplete_review() -> None:
    with_critical = _completed(CRITICAL, rounds=6)
    assert not decide_gate(with_critical, SETTINGS, overridden_commit="head1").passed
    incomplete = FindingsFile(
        base_commit="base1",
        head_commit="head1",
        completed=False,
        not_completed_reason="the spending cap was reached",
        rounds=6,
    )
    assert not decide_gate(incomplete, SETTINGS, overridden_commit="head1").passed


def test_the_round_cap_and_warning_come_from_the_settings() -> None:
    strict = replace(SETTINGS, round_cap=2, round_warning=1)
    assert decide_gate(_completed(rounds=1), strict).warning
    assert not decide_gate(_completed(rounds=2), strict).passed


def test_the_first_review_that_ends_with_an_open_critical_is_round_one() -> None:
    assert count_rounds(None, "head1", True, [CRITICAL]) == 1


def test_a_round_needs_a_completed_review_of_a_new_commit_and_an_open_critical() -> None:
    previous = _completed(CRITICAL, rounds=1)
    assert count_rounds(previous, "head2", True, [CRITICAL]) == 2
    assert count_rounds(previous, "head1", True, [CRITICAL]) == 1
    assert count_rounds(previous, "head2", False, [CRITICAL]) == 1
    assert count_rounds(previous, "head2", True, [SUGGESTION]) == 1
    settled = replace(CRITICAL, settled_at="head2")
    assert count_rounds(previous, "head2", True, [settled]) == 1


def test_a_review_after_one_that_did_not_complete_on_the_same_commit_can_be_a_round() -> (
    None
):
    stopped = FindingsFile(
        base_commit="base1",
        head_commit="head2",
        completed=False,
        not_completed_reason="the spending cap was reached",
        last_reviewed_commit="head1",
        rounds=1,
    )
    assert count_rounds(stopped, "head2", True, [CRITICAL]) == 2
