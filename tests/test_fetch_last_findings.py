"""Tests which findings artifact the review job takes as the last review's file."""

import pytest

from github_wrapper.fetch_last_findings import fetch_last_findings
from github_wrapper.github_api import GitHubError
from tests.made_up_github import MadeUpGitHub

THIS_RUN = 50
THIS_WORKFLOW = 7


def _github() -> MadeUpGitHub:
    return MadeUpGitHub(workflows={THIS_RUN: THIS_WORKFLOW})


def test_a_pull_request_without_an_artifact_has_no_last_findings_file() -> None:
    assert fetch_last_findings(_github(), 12, THIS_RUN) is None


def test_the_newest_artifact_of_this_workflow_is_the_last_findings_file() -> None:
    github = _github()
    github.keep_artifact(1, THIS_WORKFLOW, "2026-12-04T10:00:00Z", {"f.json": "one"})
    github.keep_artifact(3, THIS_WORKFLOW, "2026-12-04T12:00:00Z", {"f.json": "three"})
    github.keep_artifact(2, THIS_WORKFLOW, "2026-12-04T11:00:00Z", {"f.json": "two"})
    assert fetch_last_findings(github, 12, THIS_RUN) == b"three"


def test_an_artifact_of_another_workflow_is_passed_over() -> None:
    github = _github()
    github.keep_artifact(1, THIS_WORKFLOW, "2026-12-04T10:00:00Z", {"f.json": "ours"})
    github.keep_artifact(2, 99, "2026-12-04T12:00:00Z", {"f.json": "theirs"})
    assert fetch_last_findings(github, 12, THIS_RUN) == b"ours"
    only_theirs = _github()
    only_theirs.keep_artifact(2, 99, "2026-12-04T12:00:00Z", {"f.json": "theirs"})
    assert fetch_last_findings(only_theirs, 12, THIS_RUN) is None


def test_an_artifact_of_another_pull_request_is_passed_over() -> None:
    github = _github()
    github.keep_artifact(1, THIS_WORKFLOW, "2026-12-04T10:00:00Z", {"f.json": "ours"})
    newer = {"f.json": "of pull request 13"}
    github.keep_artifact(2, THIS_WORKFLOW, "2026-12-04T12:00:00Z", newer, pull_request=13)
    assert fetch_last_findings(github, 12, THIS_RUN) == b"ours"


def test_an_artifact_that_does_not_hold_one_file_is_an_error() -> None:
    github = _github()
    files = {"f.json": "one", "g.json": "two"}
    github.keep_artifact(1, THIS_WORKFLOW, "2026-12-04T10:00:00Z", files)
    with pytest.raises(GitHubError):
        fetch_last_findings(github, 12, THIS_RUN)
    github.zips[1] = b"not a zip file"
    with pytest.raises(GitHubError):
        fetch_last_findings(github, 12, THIS_RUN)
