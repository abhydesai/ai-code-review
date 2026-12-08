"""Runs one review of a change from start to end and returns its findings file."""

import time
from pathlib import Path

from ai_code_review import VERSION
from ai_code_review.findings import Finding, FindingsFile, finding_id, fold_candidates
from ai_code_review.gate import count_rounds
from ai_code_review.models import (
    BROKEN_BY_WHAT_IT_WAS_GIVEN,
    ModelError,
    Spending,
    ask_model,
    without_model_keys,
)
from ai_code_review.review import (
    Ask,
    Report,
    counted,
    report_nothing,
    review_change,
)
from ai_code_review.run_git import commit_id
from ai_code_review.scope import Scope, ScopeError, read_scope
from ai_code_review.second_round import (
    carry_earlier_criticals,
    keep_criticals_to_changed_lines,
    lines_changed_since,
)
from ai_code_review.settings import Settings, settings_in_checkout
from ai_code_review.test_runs import CannotRunTests
from ai_code_review.verify import verify_candidates
from ai_code_review.weakened_checks import WeakenedCheck, find_weakened_checks


def run_review(
    checkout: Path,
    base: str,
    head: str,
    previous: FindingsFile | None = None,
    ask: Ask = ask_model,
    report: Report = report_nothing,
    answers_folder: Path | None = None,
    settings: Settings | None = None,
) -> FindingsFile:
    """Review the change from base to head; `previous` is the last review's file.

    Without `settings`, they are the file at the checkout's root, as it is on disk.

    `report` is given a line as each step ends, for a person watching the review.
    Each reviewer's answer is saved in `answers_folder`.
    """
    started = time.monotonic()
    base_commit, head_commit = commit_id(checkout, base), commit_id(checkout, head)
    if not base_commit or not head_commit:
        raise ScopeError(f"{base} or {head} is not a commit in {checkout}")
    if settings is None:
        settings = settings_in_checkout(checkout)
    scope = read_scope(checkout, base_commit, head_commit, settings.excluded_paths)
    weakened = find_weakened_checks(
        checkout, scope.merge_base, head_commit, scope.changes
    )
    report(
        f"{counted(len(scope.changes), 'file')} changed, "
        f"{counted(len(weakened), 'weakened check')} found"
    )
    spent_before = previous.pull_request_cost_usd if previous else 0.0
    left_for_the_pull_request = settings.spending_cap_per_pull_request_usd - spent_before
    spending = Spending(
        min(settings.spending_cap_per_review_usd, left_for_the_pull_request)
    )
    carried: tuple[Finding, ...] = ()
    reason, new = "", ()
    if previous:
        # A changed setting and a removed test no longer block, so a critical an
        # earlier version raised for one is settled here.
        now = {finding_id(c.path, c.anchor) for c in weakened if c.blocks}
        try:
            carried = carry_earlier_criticals(
                checkout, previous, head_commit, now, settings
            )
        except CannotRunTests as error:
            # The earlier criticals are kept as the last review left them.
            carried = tuple(f for f in previous.findings if f.kind == "critical")
            reason = f"an earlier critical could not be run again: {error}"
        else:
            still_open = sum(1 for finding in carried if not finding.settled_at)
            earlier = counted(len(carried), "earlier critical")
            report(f"{earlier} checked again, {still_open} still open")
    if not reason:
        reason, new = _review(
            checkout,
            scope,
            settings,
            weakened,
            previous,
            spending,
            ask,
            report,
            answers_folder,
        )
    carried_ids = {finding.id for finding in carried}
    findings = (*carried, *(f for f in new if f.id not in carried_ids))
    kept, suggestions_left_out, pre_existing_left_out = _within_limits(findings, settings)
    completed = not reason
    earlier_reviewed = previous.last_reviewed_commit if previous else ""
    return FindingsFile(
        base_commit=base_commit,
        head_commit=head_commit,
        completed=completed,
        core_version=VERSION,
        # A second guard: no error text should hold a key by the time it gets here.
        not_completed_reason=without_model_keys(reason),
        last_reviewed_commit=head_commit if completed else earlier_reviewed,
        rounds=count_rounds(previous, head_commit, completed, kept),
        cost_usd=spending.spent_usd,
        pull_request_cost_usd=spent_before + spending.spent_usd,
        cost_by_model_usd=dict(spending.spent_by_model_usd),
        seconds=time.monotonic() - started,
        seconds_by_model=dict(spending.seconds_by_model),
        suggestions_left_out=suggestions_left_out,
        pre_existing_left_out=pre_existing_left_out,
        findings=kept,
    )


def _review(
    checkout: Path,
    scope: Scope,
    settings: Settings,
    weakened: tuple[WeakenedCheck, ...],
    previous: FindingsFile | None,
    spending: Spending,
    ask: Ask,
    report: Report,
    answers_folder: Path | None,
) -> tuple[str, tuple[Finding, ...]]:
    """Return why the review did not complete, or nothing and its new findings."""
    if spending.cap_usd <= 0:
        return "the pull request's spending cap was reached", ()
    if not scope.diff.strip():
        return "", ()
    result = review_change(
        checkout, scope, settings, spending, ask, report, answers_folder
    )
    if result.not_completed_reason:
        return result.not_completed_reason, ()
    candidates = fold_candidates(result.candidates)
    if previous:
        changed = lines_changed_since(
            checkout, previous.last_reviewed_commit, scope.head_commit
        )
        if changed is not None:
            candidates = keep_criticals_to_changed_lines(candidates, changed)
    try:
        return "", verify_candidates(
            checkout, scope, settings, candidates, weakened, spending, ask, report=report
        )
    except ModelError as error:
        return f"the verifier did not answer: {error}", ()
    except CannotRunTests as error:
        return f"a reproduction could not be run: {error}", ()
    except BROKEN_BY_WHAT_IT_WAS_GIVEN as error:
        return f"the verifier's answer broke the core: {error!r}", ()


def _within_limits(
    findings: tuple[Finding, ...], settings: Settings
) -> tuple[tuple[Finding, ...], int, int]:
    """Keep every critical and the first suggestions and pre-existing defects.

    Returns what is kept, then how many suggestions and pre-existing defects are not.
    """
    room = {
        "suggestion": settings.max_suggestions_per_round,
        "pre_existing": settings.max_pre_existing_per_round,
    }
    left_out = dict.fromkeys(room, 0)
    kept = []
    for finding in findings:
        if finding.kind == "critical":
            kept.append(finding)
        elif room[finding.kind] > 0:
            room[finding.kind] -= 1
            kept.append(finding)
        else:
            left_out[finding.kind] += 1
    return tuple(kept), left_out["suggestion"], left_out["pre_existing"]
