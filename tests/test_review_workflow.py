"""Tests of the condition that skips a pull request in the reusable workflow."""

from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/ai-code-review.yaml"


def _job_settings(job: str) -> str:
    """Return the lines of a job above its steps, with single spaces between words."""
    _, jobs = WORKFLOW.read_text(encoding="utf-8").split("\njobs:\n")
    _, settings = f"\n{jobs}".split(f"\n  {job}:\n")
    return " ".join(settings.split("\n    steps:\n")[0].split())


def test_a_pull_request_labelled_review_locally_is_skipped_with_nothing_posted() -> None:
    label = "!contains(github.event.pull_request.labels.*.name, 'review-locally')"
    assert f"if: >- {label} runs-on:" in _job_settings("review")
    # A skipped review job has no outputs, so this keeps the gate job from running.
    assert "needs.review.outputs.head != ''" in _job_settings("gate")
