"""Tests the calls to GitHub's API against a made-up `urlopen`, with no network."""

import io
import json
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

import pytest

from github_wrapper.github_api import (
    GitHubError,
    GitHubOverHttp,
    LineComment,
    NoClearAnswer,
    Refused,
    Review,
    _DropTokenOnRedirect,
    lines_shown_by_patch,
)

API = "https://api.example/repos/o/r"


class MadeUpUrlopen:
    """Answers each call from a table of method and URL, and keeps the requests."""

    def __init__(self, answers: dict[tuple[str, str], Any]) -> None:
        self.answers = answers
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        self.requests.append(request)
        url = request.full_url
        answer = self.answers.get((request.get_method(), url.removeprefix(API)), 404)
        if isinstance(answer, int):
            text = io.BytesIO(b"the reason GitHub gave")
            raise urllib.error.HTTPError(url, answer, "refused", Message(), text)
        if isinstance(answer, bytes):
            return io.BytesIO(answer)
        return io.BytesIO(json.dumps(answer).encode())

    def sent(self) -> dict[str, Any]:
        """Return the content of the last request."""
        data = self.requests[-1].data
        assert isinstance(data, bytes)
        return json.loads(data)


def _github(answers: dict[tuple[str, str], Any]) -> tuple[GitHubOverHttp, MadeUpUrlopen]:
    urlopen = MadeUpUrlopen(answers)
    return GitHubOverHttp("o/r", "a-token", "https://api.example", urlopen), urlopen


def test_a_patch_shows_its_added_and_unchanged_lines_by_their_head_side_numbers() -> None:
    patch = (
        "@@ -1,3 +1,3 @@\n"
        " first\n"
        "-second\n"
        "+second, changed\n"
        " third\n"
        "@@ -20,2 +20,3 @@ def total():\n"
        " \n"
        "+added\n"
        " last\n"
        "\\ No newline at end of file"
    )
    assert lines_shown_by_patch(patch) == {1, 2, 3, 20, 21, 22}
    assert lines_shown_by_patch("") == set()


def test_the_lines_in_the_diff_are_read_from_every_page_of_changed_files() -> None:
    first_page = [
        {"filename": f"f{n}.py", "patch": "@@ -0,0 +1 @@\n+a"} for n in range(100)
    ]
    second_page = [{"filename": "image.png"}]
    github, _ = _github(
        {
            ("GET", "/pulls/12/files?per_page=100&page=1"): first_page,
            ("GET", "/pulls/12/files?per_page=100&page=2"): second_page,
        }
    )
    lines = github.lines_in_diff(12)
    assert len(lines) == 101
    assert lines["f99.py"] == {1}
    assert lines["image.png"] == set()


def test_the_posted_texts_are_those_of_the_reviews_and_of_the_line_comments() -> None:
    github, _ = _github(
        {
            ("GET", "/pulls/12/reviews?per_page=100&page=1"): [
                {"body": "a review"},
                {"body": None},
            ],
            ("GET", "/pulls/12/comments?per_page=100&page=1"): [{"body": "a comment"}],
        }
    )
    assert github.posted_texts(12) == ["a review", "", "a comment"]


def test_a_review_only_comments_and_its_comments_are_on_the_head_side() -> None:
    github, urlopen = _github({("POST", "/pulls/12/reviews"): {}})
    github.post_review(12, "head1", "the body", [LineComment("a.py", 4, "look")])
    assert urlopen.sent() == {
        "commit_id": "head1",
        "event": "COMMENT",
        "body": "the body",
        "comments": [{"path": "a.py", "line": 4, "side": "RIGHT", "body": "look"}],
    }
    assert urlopen.requests[-1].get_header("Authorization") == "Bearer a-token"
    assert urlopen.requests[-1].get_header("Content-type") == "application/json"


def test_a_review_github_cannot_process_is_refused_and_another_failure_is_an_error() -> (
    None
):
    github, _ = _github({("POST", "/pulls/12/reviews"): 422})
    with pytest.raises(Refused, match="the reason GitHub gave"):
        github.post_review(12, "head1", "the body", [])
    github, _ = _github({("POST", "/pulls/12/reviews"): 403})
    with pytest.raises(GitHubError, match="403") as raised:
        github.post_review(12, "head1", "the body", [])
    assert not isinstance(raised.value, Refused)


def test_a_server_error_and_no_answer_leave_open_whether_the_call_was_carried_out() -> (
    None
):
    github, _ = _github({("POST", "/pulls/12/reviews"): 502})
    with pytest.raises(NoClearAnswer, match="502"):
        github.post_review(12, "head1", "the body", [])

    def no_answer(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        raise TimeoutError("timed out")

    unreachable = GitHubOverHttp("o/r", "a-token", "https://api.example", no_answer)
    with pytest.raises(NoClearAnswer, match="timed out"):
        unreachable.post_review(12, "head1", "the body", [])


def test_the_reviews_of_a_pull_request_come_with_their_id_commit_and_text() -> None:
    github, _ = _github(
        {
            ("GET", "/pulls/12/reviews?per_page=100&page=1"): [
                {"id": 7, "commit_id": "head1", "body": "a review"},
                {"id": 8, "commit_id": None, "body": None},
            ]
        }
    )
    assert github.reviews_of(12) == [Review(7, "head1", "a review"), Review(8, "", "")]


def test_the_status_has_the_check_name_and_a_description_github_accepts() -> None:
    github, urlopen = _github({("POST", "/statuses/head1"): {}})
    github.set_status("head1", False, "FAIL: " + "x" * 300, "https://run")
    sent = urlopen.sent()
    assert sent["context"] == "AI code review"
    assert sent["state"] == "failure"
    assert len(sent["description"]) == 140
    assert sent["target_url"] == "https://run"
    github.set_status("head1", True, "PASS", "https://run")
    assert urlopen.sent()["state"] == "success"


def test_a_file_the_commit_does_not_have_has_no_text() -> None:
    github, _ = _github({("GET", "/contents/.ai-code-review.toml?ref=base1"): b"a = 1\n"})
    assert github.file_text(".ai-code-review.toml", "base1") == "a = 1\n"
    assert github.file_text("another file.toml", "base1") is None


def test_expired_artifacts_are_left_out() -> None:
    kept = {"id": 1, "expired": False, "created_at": "t1", "workflow_run": {"id": 10}}
    expired = {"id": 2, "expired": True, "created_at": "t2", "workflow_run": {"id": 20}}
    where = "/actions/artifacts?name=findings&per_page=100&page=1"
    github, _ = _github({("GET", where): {"artifacts": [kept, expired]}})
    (artifact,) = github.artifacts_named("findings")
    assert (artifact.id, artifact.run_id, artifact.created_at) == (1, 10, "t1")


def test_a_redirect_is_followed_without_the_token() -> None:
    first = urllib.request.Request(
        "https://api.example/zip", headers={"Authorization": "Bearer t", "Accept": "a"}
    )
    redirected = _DropTokenOnRedirect().redirect_request(
        first, io.BytesIO(), 302, "Found", Message(), "https://store.example/file"
    )
    assert redirected.full_url == "https://store.example/file"
    assert redirected.get_header("Authorization") is None
    assert redirected.get_header("Accept") == "a"
