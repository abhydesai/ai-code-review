"""From the second review of a change: settles earlier criticals and limits new ones."""

from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from pathlib import Path, PurePosixPath

from ai_code_review.findings import Candidate, Finding, FindingsFile
from ai_code_review.run_git import is_commit
from ai_code_review.scope import ScopeError, diff_between, parse_diff
from ai_code_review.settings import Settings
from ai_code_review.test_runs import (
    RefusedTestRun,
    RunResult,
    file_exists_at,
    run_test_on_commit,
)

RunTest = Callable[..., RunResult]
NOT_ON_A_CHANGED_LINE = (
    "Raised as critical. From the second review, a new critical is allowed only on a "
    "line changed since the last reviewed commit."
)


def carry_earlier_criticals(
    checkout: Path,
    previous: FindingsFile,
    head_commit: str,
    weakened_check_ids: Collection[str],
    settings: Settings,
    run_test: RunTest = run_test_on_commit,
) -> tuple[Finding, ...]:
    """Return the earlier review's criticals, each settled only by what the core checks.

    One with a reproduction is settled while the reproduction passes on the new head.
    A weakened check is open while the change still weakens it, and settled otherwise.
    Both are checked again at every review, so a defect that comes back is open again.
    A rerun that cannot be made at all raises `CannotRunTests`.
    """
    carried = []
    for finding in previous.findings:
        if finding.kind != "critical":
            continue
        if finding.evidence == "weakened_check":
            still_there = finding.id in weakened_check_ids
        else:
            still_there = not _reproduction_passes(
                checkout, finding, head_commit, settings, run_test
            )
        settled_at = "" if still_there else finding.settled_at or head_commit
        carried.append(replace(finding, settled_at=settled_at))
    return tuple(carried)


def lines_changed_since(
    checkout: Path, last_reviewed_commit: str, head_commit: str
) -> dict[str, set[int]] | None:
    """Return the lines changed since the last reviewed commit, by file.

    A changed line is an added one, or the line on either side of a removed one.
    None means there is no earlier commit to compare with, so nothing is limited:
    there was no completed review, its commit is gone, or it is this same commit.
    """
    if last_reviewed_commit == head_commit or not last_reviewed_commit:
        return None
    if not is_commit(checkout, last_reviewed_commit):
        return None
    try:
        diff = diff_between(checkout, last_reviewed_commit, head_commit)
    except ScopeError:
        return None
    changed = {}
    for change in parse_diff(diff):
        beside_removals = {n for at in change.removed_before for n in (at - 1, at)}
        changed[change.path] = {number for number, _ in change.added} | beside_removals
    return changed


def keep_criticals_to_changed_lines(
    candidates: Sequence[Candidate], changed: dict[str, set[int]]
) -> tuple[Candidate, ...]:
    """Make a critical candidate on an unchanged line a suggestion."""
    return tuple(
        candidate
        if not candidate.claims_critical
        or candidate.line in changed.get(candidate.path, ())
        else replace(
            candidate,
            claims_critical=False,
            body=f"{candidate.body}\n\n{NOT_ON_A_CHANGED_LINE}".strip(),
        )
        for candidate in candidates
    )


def _reproduction_passes(
    checkout: Path,
    finding: Finding,
    head_commit: str,
    settings: Settings,
    run_test: RunTest,
) -> bool:
    """Run the finding's stored reproduction on the new head and say whether it passes."""
    reproduction = finding.reproduction
    if reproduction is None:
        return False
    test_path = reproduction.test_path
    if file_exists_at(checkout, head_commit, test_path):
        # The author may have added the reproduction as a test, at the same path.
        path = PurePosixPath(test_path)
        test_path = str(path.with_name(f"test_rerun_{path.name.removeprefix('test_')}"))
    try:
        result = run_test(
            checkout,
            head_commit,
            test_path,
            reproduction.test_text,
            reproduction.test_command,
            settings.test_commands,
        )
    except RefusedTestRun:
        return False
    return result.passed
