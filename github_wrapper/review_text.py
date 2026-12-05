"""The text the wrapper posts: a finding, the review's body and the hidden marker."""

import re
import urllib.parse
from collections.abc import Iterable, Sequence

from ai_code_review.findings import Finding, FindingsFile
from ai_code_review.gate import GateResult

KIND_NAMES = {
    "critical": "Critical",
    "suggestion": "Suggestion",
    "pre_existing": "Pre-existing defect",
}
_MARKER = re.compile(r"<!-- ai-code-review finding (\S+) -->")


def posted_name(finding: Finding) -> str:
    """Name a finding as its marker does: by its id and its kind.

    The id names the finding's line. With the kind beside it, a suggestion that a later
    round confirms as a critical is posted again as one.
    """
    return f"{finding.id}:{finding.kind}"


def marker(finding: Finding) -> str:
    """Return the hidden line that says a finding is posted."""
    return f"<!-- ai-code-review finding {posted_name(finding)} -->"


def posted_names(texts: Iterable[str]) -> set[str]:
    """Return the names of the findings whose markers the texts hold."""
    return {found for text in texts for found in _MARKER.findall(text)}


def finding_text(finding: Finding, files_link: str = "") -> str:
    """Lay out one finding with its marker. With a link, say where in the repo it is."""
    heading = f"**{KIND_NAMES[finding.kind]}: {finding.title}**"
    if files_link:
        heading += f"\n{_where(finding, files_link)}"
    return "\n\n".join(
        [
            heading,
            finding.body,
            f"Raised by {', '.join(finding.raised_by)}.",
            marker(finding),
        ]
    )


def status_description(result: GateResult) -> str:
    """Say the gate's decision in one line, for the commit status."""
    if not result.passed:
        return f"FAIL: {'; '.join(result.reasons)}"
    return f"PASS. Warning: {result.warning}" if result.warning else "PASS"


def review_body(
    file: FindingsFile,
    result: GateResult,
    posted: set[str],
    in_body: Sequence[Finding],
    files_link: str,
) -> str:
    """Lay out the body of the review: the decision, then what has no line to sit on."""
    parts = [f"## AI code review: {'PASS' if result.passed else 'FAIL'}"]
    if result.reasons:
        parts.append("\n".join(f"- {reason}" for reason in result.reasons))
    if result.warning:
        parts.append(f"Warning: {result.warning}")
    if file.rounds:
        parts.append(f"Rounds that ended with an open critical: {file.rounds}.")
    earlier = [
        f"- {'Settled' if finding.settled_at else 'Open'}: "
        f"{_where(finding, files_link)} {finding.title}"
        for finding in file.findings
        if finding.kind == "critical"
        and (finding.settled_at or posted_name(finding) in posted)
    ]
    if earlier:
        parts.append("\n".join(["### Earlier criticals", *earlier]))
    if in_body:
        parts.append("### Findings outside the lines of the diff")
        parts += [finding_text(finding, files_link) for finding in in_body]
    left_out = file.suggestions_left_out + file.pre_existing_left_out
    if left_out:
        parts.append(
            f"Left out of this round: {file.suggestions_left_out} suggestions and "
            f"{file.pre_existing_left_out} pre-existing defects."
        )
    parts.append(
        f"Cost: ${file.cost_usd:.2f} for this review, "
        f"${file.pull_request_cost_usd:.2f} for the pull request so far."
    )
    return "\n\n".join(parts)


def _where(finding: Finding, files_link: str) -> str:
    """Name the finding's file, with a link to its line when it has one."""
    if not finding.line:
        return f"`{finding.path}`"
    link = f"{files_link}/{urllib.parse.quote(finding.path)}#L{finding.line}"
    return f"[`{finding.path}:{finding.line}`]({link})"
