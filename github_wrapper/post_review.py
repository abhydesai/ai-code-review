"""The gate job's command: decides pass or fail, posts the review and sets the status."""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from ai_code_review.findings import FindingsError, read_findings_file
from ai_code_review.gate import decide_gate
from ai_code_review.settings import (
    SETTINGS_FILE,
    Settings,
    SettingsError,
    parse_settings,
)
from github_wrapper.github_api import (
    GitHub,
    GitHubError,
    LineComment,
    NoClearAnswer,
    Refused,
    github_from_environment,
    repository_link,
)
from github_wrapper.place_findings import place_findings
from github_wrapper.review_text import (
    finding_text,
    posted_names,
    review_body,
    status_description,
)


class OverrideRefused(Exception):
    """A person's override names a commit that is not the pull request's head."""


def _post_unless_already_there(
    github: GitHub, number: int, head: str, body: str, comments: Sequence[LineComment]
) -> None:
    """Post the review, and once more when a first post left no review behind.

    After a server error or no answer, the review counts as posted when the pull request
    has a review that was not there before, on the head commit, with this body.
    """
    before = {review.id for review in github.reviews_of(number)}
    for last_attempt in (False, True):
        try:
            github.post_review(number, head, body, comments)
            return
        except NoClearAnswer:
            arrived = any(
                review.id not in before
                and review.commit == head
                and review.body.strip() == body.strip()
                for review in github.reviews_of(number)
            )
            if arrived:
                return
            if last_attempt:
                raise


def post_review(
    github: GitHub,
    number: int,
    head: str,
    findings_path: Path,
    override: bool,
    run_link: str,
    files_link: str,
) -> bool:
    """Set the status on the head commit and post the review. Return whether it passed.

    Without a findings file that is a review of the head commit, or when the settings
    cannot be read, the status is a failure and no review is posted. The settings are
    read from the base commit through GitHub, so the job needs no checkout of the
    project.
    """
    if override and github.pull_request_head(number) != head:
        raise OverrideRefused(f"{head} is not the head of pull request {number}")
    try:
        file = read_findings_file(findings_path)
        if file.head_commit != head:
            raise FindingsError(f"{findings_path.name} is not a review of {head}")
        settings_text = github.file_text(SETTINGS_FILE, file.base_commit)
        settings = Settings() if settings_text is None else parse_settings(settings_text)
    except (FindingsError, SettingsError, GitHubError) as error:
        github.set_status(head, False, f"FAIL: {error}", run_link)
        return False
    result = decide_gate(file, settings, head if override else "")
    # The status is set first, so that a review GitHub will not take still leaves it.
    github.set_status(head, result.passed, status_description(result), run_link)
    earlier = posted_names(github.posted_texts(number))
    placed = place_findings(file.findings, github.lines_in_diff(number), earlier)
    comments = [LineComment(f.path, f.line, finding_text(f)) for f in placed.on_lines]
    body = review_body(file, result, earlier, placed.in_body, files_link)
    try:
        _post_unless_already_there(github, number, head, body, comments)
    except Refused:
        if not comments:
            raise
        # GitHub does not say which comment it refused, so all of them move to the body.
        everything = placed.on_lines + placed.in_body
        body = review_body(file, result, earlier, everything, files_link)
        _post_unless_already_there(github, number, head, body, [])
    return result.passed


def main() -> int:
    """Post the review of the pull request named on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", type=int, required=True, help="the pull request's number")
    parser.add_argument("--head", required=True, help="the commit that was reviewed")
    parser.add_argument("--findings", type=Path, default=Path("findings.json"))
    parser.add_argument(
        "--override", action="store_true", help="a person lifts the round cap for --head"
    )
    asked = parser.parse_args()
    try:
        github = github_from_environment()
        repository = repository_link()
        run_link = f"{repository}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    except KeyError as error:
        print(f"the environment has no {error.args[0]}", file=sys.stderr)
        return 1
    files_link = f"{repository}/blob/{asked.head}"
    try:
        passed = post_review(
            github,
            asked.pr,
            asked.head,
            asked.findings,
            asked.override,
            run_link,
            files_link,
        )
    except (GitHubError, OverrideRefused) as error:
        print(f"the review was not posted: {error}", file=sys.stderr)
        return 1
    # The status carries the decision. The command fails only when it could not post.
    print("PASS" if passed else "FAIL")
    return 0
