"""The one interface to GitHub: what the wrapper reads from it and posts to it."""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

STATUS_NAME = "AI code review"
# GitHub refuses a longer description of a commit status.
STATUS_DESCRIPTION_LIMIT = 140
PAGE_SIZE = 100
_HUNK_START = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


class GitHubError(Exception):
    """A call GitHub did not answer as the wrapper needs."""


class Refused(GitHubError):
    """GitHub understood the call and refused its content, such as a comment's line."""


class NoClearAnswer(GitHubError):
    """GitHub sent a server error or no answer, and may have carried out the call."""


class _NotFound(GitHubError):
    """GitHub has nothing at the path."""


@dataclass(frozen=True)
class LineComment:
    """A comment on one line of a file as the head commit has it."""

    path: str
    line: int
    body: str


@dataclass(frozen=True)
class Review:
    """A review on the pull request: the commit it is on and the text of its body."""

    id: int
    commit: str
    body: str


@dataclass(frozen=True)
class Artifact:
    """A file set a workflow run kept, with the run that wrote it."""

    id: int
    run_id: int
    created_at: str


class GitHub(Protocol):
    """Every call the wrapper makes to GitHub. Tests replace it with a made-up one."""

    def pull_request_head(self, number: int) -> str:
        """Return the pull request's head commit."""
        ...

    def lines_in_diff(self, number: int) -> dict[str, set[int]]:
        """Return, for each changed file, the head-side lines the diff shows."""
        ...

    def posted_texts(self, number: int) -> list[str]:
        """Return the text of every review and line comment on the pull request."""
        ...

    def reviews_of(self, number: int) -> list[Review]:
        """Return every review on the pull request."""
        ...

    def post_review(
        self, number: int, commit: str, body: str, comments: Sequence[LineComment]
    ) -> None:
        """Post one review that only comments.

        Raise `Refused` when GitHub refuses it, and `NoClearAnswer` when the review may
        or may not have been posted.
        """
        ...

    def set_status(self, commit: str, passed: bool, description: str, link: str) -> None:
        """Set the commit status named `AI code review`."""
        ...

    def file_text(self, path: str, commit: str) -> str | None:
        """Return the file's text at the commit, None when the commit has no such file."""
        ...

    def artifacts_named(self, name: str) -> list[Artifact]:
        """Return the artifacts with this name that GitHub still keeps."""
        ...

    def workflow_of_run(self, run_id: int) -> int:
        """Return the id of the workflow the run belongs to."""
        ...

    def download_artifact(self, artifact_id: int) -> bytes:
        """Return the artifact as GitHub stores it, a zip file."""
        ...


def lines_shown_by_patch(patch: str) -> set[int]:
    """Return the head-side line numbers a file's patch shows, added and unchanged."""
    shown: set[int] = set()
    line = 0
    for text in patch.split("\n"):
        start = _HUNK_START.match(text)
        if start:
            line = int(start.group(1))
        elif line and text.startswith(("+", " ")):
            shown.add(line)
            line += 1
    return shown


class _DropTokenOnRedirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect without the token, which the artifact store refuses."""

    def redirect_request(
        self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: Any
    ) -> Any:
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Authorization")
        return redirected


class GitHubOverHttp:
    """GitHub's REST API for one repository, with the token of the workflow run."""

    def __init__(
        self,
        repository: str,
        token: str,
        api_url: str = "https://api.github.com",
        open_url: Callable[..., Any] | None = None,
    ) -> None:
        self._repository_url = f"{api_url}/repos/{repository}"
        self._token = token
        self._open_url = (
            open_url or urllib.request.build_opener(_DropTokenOnRedirect).open
        )

    def pull_request_head(self, number: int) -> str:
        return self._json("GET", f"/pulls/{number}")["head"]["sha"]

    def lines_in_diff(self, number: int) -> dict[str, set[int]]:
        # A binary file and a very large one come without a patch, so no line is shown.
        return {
            file["filename"]: lines_shown_by_patch(file.get("patch", ""))
            for file in self._every(f"/pulls/{number}/files")
        }

    def posted_texts(self, number: int) -> list[str]:
        posted = [
            *self._every(f"/pulls/{number}/reviews"),
            *self._every(f"/pulls/{number}/comments"),
        ]
        return [item.get("body") or "" for item in posted]

    def reviews_of(self, number: int) -> list[Review]:
        return [
            Review(item["id"], item.get("commit_id") or "", item.get("body") or "")
            for item in self._every(f"/pulls/{number}/reviews")
        ]

    def post_review(
        self, number: int, commit: str, body: str, comments: Sequence[LineComment]
    ) -> None:
        review = {
            "commit_id": commit,
            "event": "COMMENT",
            "body": body,
            "comments": [
                {"path": c.path, "line": c.line, "side": "RIGHT", "body": c.body}
                for c in comments
            ],
        }
        self._call("POST", f"/pulls/{number}/reviews", review)

    def set_status(self, commit: str, passed: bool, description: str, link: str) -> None:
        status = {
            "context": STATUS_NAME,
            "state": "success" if passed else "failure",
            "description": description[:STATUS_DESCRIPTION_LIMIT],
            "target_url": link,
        }
        self._call("POST", f"/statuses/{commit}", status)

    def file_text(self, path: str, commit: str) -> str | None:
        where = f"/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(commit)}"
        try:
            raw = self._call("GET", where, accept="application/vnd.github.raw+json")
        except _NotFound:
            return None
        return raw.decode(errors="replace")

    def artifacts_named(self, name: str) -> list[Artifact]:
        listed = self._every(
            f"/actions/artifacts?name={urllib.parse.quote(name)}", inside="artifacts"
        )
        return [
            Artifact(item["id"], item["workflow_run"]["id"], item["created_at"])
            for item in listed
            if not item["expired"]
        ]

    def workflow_of_run(self, run_id: int) -> int:
        return self._json("GET", f"/actions/runs/{run_id}")["workflow_id"]

    def download_artifact(self, artifact_id: int) -> bytes:
        return self._call("GET", f"/actions/artifacts/{artifact_id}/zip")

    def _every(self, path: str, inside: str = "") -> Iterator[dict[str, Any]]:
        """Yield the items of a list GitHub hands out in pages."""
        joiner = "&" if "?" in path else "?"
        page = 1
        while True:
            answer = self._json("GET", f"{path}{joiner}per_page={PAGE_SIZE}&page={page}")
            items = answer[inside] if inside else answer
            yield from items
            if len(items) < PAGE_SIZE:
                return
            page += 1

    def _json(self, method: str, path: str) -> Any:
        return json.loads(self._call(method, path))

    def _call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
    ) -> bytes:
        """Make one call and return what GitHub sent, or raise with the call named."""
        request = urllib.request.Request(
            self._repository_url + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": accept,
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "ai-code-review",
            },
        )
        if body is not None:
            # Without it, `urllib` labels the content as form data.
            request.add_header("Content-Type", "application/json")
        try:
            with self._open_url(request, timeout=60) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            kinds = {404: _NotFound, 422: Refused}
            # GitHub can send a 5xx for a call it has carried out.
            fallback = NoClearAnswer if error.code >= 500 else GitHubError
            detail = error.read().decode(errors="replace")[:500]
            raise kinds.get(error.code, fallback)(
                f"{method} {path} was answered with {error.code}: {detail}"
            ) from error
        except OSError as error:
            raise NoClearAnswer(f"{method} {path} got no answer: {error}") from error


def github_from_environment() -> GitHubOverHttp:
    """Return GitHub for the repository and token a workflow step is given."""
    return GitHubOverHttp(
        os.environ["GITHUB_REPOSITORY"],
        os.environ["GITHUB_TOKEN"],
        os.environ.get("GITHUB_API_URL", "https://api.github.com"),
    )


def repository_link() -> str:
    """Return the repository's page on GitHub, from a workflow step's environment."""
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    return f"{server}/{os.environ['GITHUB_REPOSITORY']}"
