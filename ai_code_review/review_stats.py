"""Counts, from the recorded reviews, what each model raised in each review."""

from dataclasses import dataclass
from itertools import groupby

from ai_code_review.findings import Finding
from ai_code_review.review_records import Record

# The note in the body of a critical that ended as a suggestion. It is read only for
# a finding written before the findings file recorded who called it critical.
RAISED_AS_CRITICAL = "Raised as critical."
NOT_COMPLETED = "not completed"


@dataclass
class ModelInReview:
    """One model's results in one recorded review."""

    project: str
    change: str
    pull_request: int | None
    round: str
    reviewed_at: str
    model: str
    criticals_raised: int = 0
    criticals_confirmed: int = 0
    suggestions: int = 0
    suggestions_taken: int = 0
    shared: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0


def count_by_model(
    records: list[Record], taken: dict[tuple[str, str], set[str]]
) -> list[ModelInReview]:
    """Return a row for each model in each recorded review, by project and change.

    A round is a completed review of a new head commit of the change. A finding counts
    in the review that first reported it, once for each model that raised it. `taken`
    holds the taken finding ids of each project and change.
    """
    rows: list[ModelInReview] = []

    def place(record: Record) -> tuple[str, str]:
        return record.project, record.change

    for (project, change), reviews in groupby(sorted(records, key=place), key=place):
        round_of_commit: dict[str, int] = {}
        seen = set[str]()
        for record in sorted(reviews, key=lambda one: one.order):
            review = record.review
            label = NOT_COMPLETED
            if review.completed:
                number = round_of_commit.setdefault(
                    review.head_commit, len(round_of_commit) + 1
                )
                label = str(number)
            # A review that did not complete reports no findings of its own; the ones
            # in its file are carried from the review before it.
            new = [f for f in review.findings if review.completed and f.id not in seen]
            seen.update(finding.id for finding in new)
            models = dict.fromkeys(
                [
                    *review.cost_by_model_usd,
                    *review.seconds_by_model,
                    *(m for f in new for m in f.raised_by),
                ]
            )
            by_model = {
                model: ModelInReview(
                    project,
                    change,
                    record.pull_request,
                    label,
                    record.time,
                    model,
                    cost_usd=review.cost_by_model_usd.get(model, 0.0),
                    seconds=review.seconds_by_model.get(model, 0.0),
                )
                for model in models
            }
            for finding in new:
                for model in finding.raised_by:
                    row = by_model[model]
                    is_suggestion = finding.kind == "suggestion"
                    called_critical = _called_critical(finding, model)
                    row.criticals_raised += called_critical
                    row.criticals_confirmed += (
                        called_critical and finding.kind == "critical"
                    )
                    row.suggestions += is_suggestion
                    row.suggestions_taken += is_suggestion and finding.id in taken.get(
                        (project, change), ()
                    )
                    row.shared += len(finding.raised_by) > 1
            rows += by_model.values()
    return rows


def _called_critical(finding: Finding, model: str) -> bool:
    """Say whether the model raised the finding as critical."""
    if finding.raised_as_critical_by is not None:
        return model in finding.raised_as_critical_by
    # An older finding does not say who called it critical, so every model that raised
    # it is counted, and a suggestion is one when a line of its body starts with the
    # note. That reading covers the ways the core wrote the note, not every text.
    lines = finding.body.splitlines()
    return finding.kind != "suggestion" or any(
        line.lstrip().startswith(RAISED_AS_CRITICAL) for line in lines
    )


_COLUMNS = (
    "Project",
    "Change",
    "PR",
    "Round",
    "Reviewed",
    "Model",
    "Criticals raised",
    "Criticals confirmed",
    "Suggestions",
    "Suggestions taken",
    "Shared",
    "Cost",
    "Seconds",
)
_NOTES = """\
Criticals raised: findings the model raised as critical. Confirmed: the ones the
core's own run of a test confirmed.
Suggestions: findings that ended as suggestions, the criticals not confirmed among
them. Taken: the ones recorded with `taken`.
A finding counts in the review that first reported it, and once for each model that
raised it. Shared: the model's findings that another model also raised."""


def describe_stats(rows: list[ModelInReview]) -> str:
    """Lay the rows out as a table, with what its columns mean under it."""
    cells = [
        (
            row.project,
            row.change,
            str(row.pull_request or ""),
            row.round,
            row.reviewed_at,
            row.model,
            str(row.criticals_raised),
            str(row.criticals_confirmed),
            str(row.suggestions),
            str(row.suggestions_taken),
            str(row.shared),
            f"${row.cost_usd:.2f}",
            f"{row.seconds:.0f}",
        )
        for row in rows
    ]
    widths = [
        max(len(line[i]) for line in (_COLUMNS, *cells)) for i in range(len(_COLUMNS))
    ]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True))
        for line in (_COLUMNS, *cells)
    ]
    return "\n".join([*(line.rstrip() for line in lines), "", _NOTES])
