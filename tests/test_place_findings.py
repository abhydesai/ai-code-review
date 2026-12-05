"""Tests where a finding is posted: on its line, in the body, or not again."""

from dataclasses import replace

from ai_code_review.findings import Finding
from github_wrapper.place_findings import place_findings

ON_LINE_4 = Finding(
    id="aaa111",
    kind="suggestion",
    path="app/total.py",
    line=4,
    anchor="return sum(items)",
    title="A clearer name",
    body="Rename it.",
    raised_by=("a/model",),
)
DIFF = {"app/total.py": {3, 4, 5}}


def test_a_finding_on_a_line_the_diff_shows_goes_on_that_line() -> None:
    placed = place_findings([ON_LINE_4], DIFF, set())
    assert placed.on_lines == (ON_LINE_4,)
    assert placed.in_body == ()


def test_a_finding_outside_the_diff_or_without_a_line_goes_in_the_body() -> None:
    outside = replace(ON_LINE_4, id="bbb222", line=40)
    no_line = replace(ON_LINE_4, id="ccc333", line=0)
    other_file = replace(ON_LINE_4, id="ddd444", path="app/other.py")
    placed = place_findings([outside, no_line, other_file], DIFF, set())
    assert placed.on_lines == ()
    assert placed.in_body == (outside, no_line, other_file)


def test_a_finding_that_is_posted_already_or_settled_is_not_placed() -> None:
    settled = replace(ON_LINE_4, id="bbb222", settled_at="head2")
    placed = place_findings([ON_LINE_4, settled], DIFF, {"aaa111:suggestion"})
    assert placed.on_lines == ()
    assert placed.in_body == ()
