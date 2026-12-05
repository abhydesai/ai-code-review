"""Decides where each finding of a review is posted: on its line, or in the body."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ai_code_review.findings import Finding
from github_wrapper.review_text import posted_name


@dataclass(frozen=True)
class PlacedFindings:
    """The findings to post now, split by where they go."""

    on_lines: tuple[Finding, ...]
    in_body: tuple[Finding, ...]


def place_findings(
    findings: Iterable[Finding],
    lines_in_diff: Mapping[str, set[int]],
    posted: set[str],
) -> PlacedFindings:
    """Place each open finding that is not posted yet.

    A finding on a line the diff shows goes on that line. A finding without a line, or
    on a line outside the diff, goes in the body, because GitHub refuses a comment there.
    """
    on_lines, in_body = [], []
    for finding in findings:
        if finding.settled_at or posted_name(finding) in posted:
            continue
        if finding.line in lines_in_diff.get(finding.path, ()):
            on_lines.append(finding)
        else:
            in_body.append(finding)
    return PlacedFindings(tuple(on_lines), tuple(in_body))
