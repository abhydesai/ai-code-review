"""Tests the gate job's command against a made-up GitHub: the review and the status."""

from dataclasses import replace
from pathlib import Path

import pytest

from ai_code_review.findings import (
    Finding,
    FindingsFile,
    Reproduction,
    write_findings_file,
)
from github_wrapper.github_api import GitHubError
from github_wrapper.post_review import OverrideRefused, post_review
from github_wrapper.review_text import marker
from tests.made_up_github import MadeUpGitHub

RUN_LINK = "https://github.example/o/r/actions/runs/7"
FILES_LINK = "https://github.example/o/r/blob/head1"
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
CRITICAL = replace(
    SUGGESTION,
    id="bbb222",
    kind="critical",
    line=40,
    title="The total skips the last item",
    evidence="reproduction",
    reproduction=Reproduction(
        test_path="tests/test_total.py",
        test_text="def test_total():\n    assert False\n",
        test_command="uv run pytest",
        input_source="spec",
        input_reference="docs/SPEC.md:12",
        failed_on_head=True,
        failed_on_base=False,
    ),
)
DIFF = {"app/total.py": {3, 4, 5}}


def _review(*findings: Finding, head: str = "head1", rounds: int = 0) -> FindingsFile:
    return FindingsFile(
        base_commit="base1",
        head_commit=head,
        completed=True,
        last_reviewed_commit=head,
        rounds=rounds,
        findings=findings,
    )


def _post(
    github: MadeUpGitHub,
    tmp_path: Path,
    file: FindingsFile | None,
    head: str = "head1",
    override: bool = False,
) -> bool:
    path = tmp_path / "findings.json"
    if file is not None:
        write_findings_file(file, path)
    return post_review(github, 12, head, path, override, RUN_LINK, FILES_LINK)


def test_a_passing_review_sets_success_and_puts_a_finding_on_its_line(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    assert _post(github, tmp_path, _review(SUGGESTION))
    (status,) = github.statuses
    assert (status.commit, status.passed, status.link) == ("head1", True, RUN_LINK)
    (review,) = github.reviews
    assert review.commit == "head1"
    assert "PASS" in review.body
    (comment,) = review.comments
    assert (comment.path, comment.line) == ("app/total.py", 4)
    assert "A clearer name" in comment.body
    assert marker(SUGGESTION) in comment.body


def test_an_open_critical_sets_failure_and_a_finding_outside_the_diff_is_in_the_body(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    assert not _post(github, tmp_path, _review(CRITICAL, rounds=1))
    (status,) = github.statuses
    assert not status.passed
    assert "1 open critical finding" in status.description
    (review,) = github.reviews
    assert review.comments == ()
    assert "FAIL" in review.body
    assert "The total skips the last item" in review.body
    assert f"{FILES_LINK}/app/total.py#L40" in review.body
    assert marker(CRITICAL) in review.body


def test_comments_github_refuses_move_to_the_body_and_no_finding_is_dropped(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF, refuses_line_comments=True)
    _post(github, tmp_path, _review(SUGGESTION, CRITICAL, rounds=1))
    (review,) = github.reviews
    assert review.comments == ()
    assert marker(SUGGESTION) in review.body
    assert marker(CRITICAL) in review.body


def test_a_later_round_posts_only_the_findings_not_posted_before(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF)
    _post(github, tmp_path, _review(SUGGESTION, CRITICAL, rounds=1))
    new = replace(SUGGESTION, id="ccc333", line=5, title="An unused import")
    github.head = "head2"
    second = _review(SUGGESTION, CRITICAL, new, head="head2", rounds=2)
    _post(github, tmp_path, second, head="head2")
    later = github.reviews[1]
    assert [comment.line for comment in later.comments] == [5]
    assert marker(SUGGESTION) not in later.body
    assert marker(CRITICAL) not in later.body
    assert "Open: " in later.body


def test_a_settled_critical_is_listed_as_settled_and_the_review_passes(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    settled = replace(CRITICAL, settled_at="head1")
    assert _post(github, tmp_path, _review(settled, rounds=1))
    (review,) = github.reviews
    assert "Settled: " in review.body
    assert marker(CRITICAL) not in review.body


def test_a_missing_findings_file_sets_failure_and_posts_no_review(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF)
    assert not _post(github, tmp_path, None)
    (status,) = github.statuses
    assert (status.commit, status.passed) == ("head1", False)
    assert github.reviews == []


def test_a_findings_file_of_another_commit_sets_failure_on_the_head(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF, head="head2")
    assert not _post(github, tmp_path, _review(SUGGESTION), head="head2")
    (status,) = github.statuses
    assert (status.commit, status.passed) == ("head2", False)
    assert github.reviews == []


def test_the_round_cap_comes_from_the_settings_file_of_the_base_commit(
    tmp_path: Path,
) -> None:
    settings = "round_cap = 2\nround_warning = 1\n"
    github = MadeUpGitHub(diff=DIFF, files={(".ai-code-review.toml", "base1"): settings})
    assert not _post(github, tmp_path, _review(rounds=2))
    assert "the cap is 2" in github.statuses[0].description


def test_a_settings_file_that_cannot_be_used_sets_failure(tmp_path: Path) -> None:
    github = MadeUpGitHub(files={(".ai-code-review.toml", "base1"): "round_cap = 'x'"})
    assert not _post(github, tmp_path, _review(SUGGESTION))
    assert not github.statuses[0].passed
    assert github.reviews == []


def test_an_override_lifts_the_round_cap_for_the_head_commit(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF)
    assert not _post(github, tmp_path, _review(rounds=6))
    assert _post(github, tmp_path, _review(rounds=6), override=True)
    assert [status.passed for status in github.statuses] == [False, True]


def test_an_override_of_a_commit_that_is_not_the_head_posts_nothing(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF, head="head2")
    with pytest.raises(OverrideRefused):
        _post(github, tmp_path, _review(rounds=6), override=True)
    assert github.statuses == []
    assert github.reviews == []


def test_a_suggestion_confirmed_as_a_critical_in_a_later_round_is_posted_again(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    _post(github, tmp_path, _review(SUGGESTION))
    now_critical = replace(CRITICAL, id=SUGGESTION.id, line=4)
    _post(github, tmp_path, _review(now_critical, rounds=1))
    (comment,) = github.reviews[1].comments
    assert "Critical: The total skips the last item" in comment.body


def test_a_review_that_did_not_complete_sets_failure_and_is_still_posted(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    stopped = FindingsFile(
        base_commit="base1",
        head_commit="head1",
        completed=False,
        not_completed_reason="one reviewer did not answer",
    )
    assert not _post(github, tmp_path, stopped)
    assert "one reviewer did not answer" in github.statuses[0].description
    assert "one reviewer did not answer" in github.reviews[0].body


def test_the_status_is_set_even_when_the_review_cannot_be_posted(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF, cannot_post_reviews=True)
    with pytest.raises(GitHubError):
        _post(github, tmp_path, _review(SUGGESTION))
    assert [status.passed for status in github.statuses] == [True]


def test_a_review_github_kept_despite_a_server_error_is_not_posted_again(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF, kept_despite_server_error=[True])
    assert _post(github, tmp_path, _review(SUGGESTION))
    (review,) = github.reviews
    assert [comment.line for comment in review.comments] == [4]


def test_a_review_lost_to_a_server_error_is_posted_once_more(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF, kept_despite_server_error=[False])
    assert _post(github, tmp_path, _review(SUGGESTION))
    assert len(github.reviews) == 1


def test_a_review_kept_on_the_second_server_error_counts_as_posted(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF, kept_despite_server_error=[False, True])
    assert _post(github, tmp_path, _review(SUGGESTION))
    assert len(github.reviews) == 1


def test_a_review_lost_to_two_server_errors_is_an_error(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF, kept_despite_server_error=[False, False, False])
    with pytest.raises(GitHubError):
        _post(github, tmp_path, _review(SUGGESTION))
    assert github.reviews == []
    assert len(github.kept_despite_server_error) == 1


def test_an_earlier_review_with_the_same_text_does_not_stand_in_for_a_lost_one(
    tmp_path: Path,
) -> None:
    github = MadeUpGitHub(diff=DIFF)
    assert _post(github, tmp_path, _review())
    github.kept_despite_server_error = [False]
    assert _post(github, tmp_path, _review())
    assert len(github.reviews) == 2
    assert github.reviews[0].body == github.reviews[1].body


def test_settings_that_cannot_be_fetched_set_failure(tmp_path: Path) -> None:
    github = MadeUpGitHub(diff=DIFF, cannot_read_files=True)
    assert not _post(github, tmp_path, _review(SUGGESTION))
    assert [status.passed for status in github.statuses] == [False]
    assert github.reviews == []
