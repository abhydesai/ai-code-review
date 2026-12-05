"""Decides pass or fail from a findings file, and counts rounds."""

from collections.abc import Iterable
from dataclasses import dataclass

from ai_code_review.findings import Finding, FindingsFile
from ai_code_review.settings import Settings


@dataclass(frozen=True)
class GateResult:
    """Whether the change passes, why it does not, and a warning about the rounds."""

    passed: bool
    reasons: tuple[str, ...] = ()
    warning: str = ""


def open_criticals(findings: Iterable[Finding]) -> tuple[Finding, ...]:
    """Return the criticals that are not settled."""
    return tuple(f for f in findings if f.kind == "critical" and not f.settled_at)


def count_rounds(
    previous: FindingsFile | None,
    head_commit: str,
    completed: bool,
    findings: Iterable[Finding],
) -> int:
    """Count the rounds so far, this review included.

    A round is a completed review of a new commit that ends with an open critical.
    """
    rounds = previous.rounds if previous else 0
    last_reviewed = previous.last_reviewed_commit if previous else ""
    if completed and head_commit != last_reviewed and open_criticals(findings):
        return rounds + 1
    return rounds


def decide_gate(
    file: FindingsFile, settings: Settings, overridden_commit: str = ""
) -> GateResult:
    """Pass only a completed review with no open critical and rounds under the cap.

    A person's override of the reviewed commit lifts the round cap and nothing else.
    """
    reasons = []
    if not file.completed:
        reasons.append(f"the review did not complete: {file.not_completed_reason}")
    criticals = open_criticals(file.findings)
    if criticals:
        findings = "finding" if len(criticals) == 1 else "findings"
        reasons.append(f"{len(criticals)} open critical {findings}")
    at_cap = file.rounds >= settings.round_cap
    if at_cap and overridden_commit != file.head_commit:
        reasons.append(
            f"{file.rounds} rounds, and the cap is {settings.round_cap}: "
            "a person must look and override"
        )
    warning = ""
    if settings.round_warning <= file.rounds and not at_cap:
        warning = f"{file.rounds} rounds of {settings.round_cap} used"
    return GateResult(passed=not reasons, reasons=tuple(reasons), warning=warning)
