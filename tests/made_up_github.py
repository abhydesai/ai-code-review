"""Stands in for GitHub in a test: holds a pull request in memory, no network."""

import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field

from github_wrapper.fetch_last_findings import findings_artifact_name
from github_wrapper.github_api import (
    Artifact,
    GitHubError,
    LineComment,
    NoClearAnswer,
    Refused,
    Review,
)


@dataclass(frozen=True)
class PostedReview:
    commit: str
    body: str
    comments: tuple[LineComment, ...]


@dataclass(frozen=True)
class SetStatus:
    commit: str
    passed: bool
    description: str
    link: str


@dataclass
class MadeUpGitHub:
    """One pull request, the files of its commits and the artifacts of its repo."""

    head: str = "head1"
    diff: dict[str, set[int]] = field(default_factory=dict)
    files: dict[tuple[str, str], str] = field(default_factory=dict)
    refuses_line_comments: bool = False
    cannot_post_reviews: bool = False
    # One entry per post that gets a server error: whether GitHub kept the review anyway.
    kept_despite_server_error: list[bool] = field(default_factory=list)
    cannot_read_files: bool = False
    reviews: list[PostedReview] = field(default_factory=list)
    statuses: list[SetStatus] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    workflows: dict[int, int] = field(default_factory=dict)
    zips: dict[int, bytes] = field(default_factory=dict)
    artifact_names: dict[int, str] = field(default_factory=dict)

    def pull_request_head(self, number: int) -> str:
        return self.head

    def lines_in_diff(self, number: int) -> dict[str, set[int]]:
        return self.diff

    def posted_texts(self, number: int) -> list[str]:
        texts = []
        for review in self.reviews:
            texts += [review.body, *(comment.body for comment in review.comments)]
        return texts

    def reviews_of(self, number: int) -> list[Review]:
        return [
            Review(position, review.commit, review.body)
            for position, review in enumerate(self.reviews)
        ]

    def post_review(
        self, number: int, commit: str, body: str, comments: Sequence[LineComment]
    ) -> None:
        if self.cannot_post_reviews:
            raise GitHubError("the token may not post reviews")
        if comments and self.refuses_line_comments:
            raise Refused("a comment's line is not part of the diff")
        review = PostedReview(commit, body, tuple(comments))
        if self.kept_despite_server_error:
            if self.kept_despite_server_error.pop(0):
                self.reviews.append(review)
            raise NoClearAnswer("answered with 502")
        self.reviews.append(review)

    def set_status(self, commit: str, passed: bool, description: str, link: str) -> None:
        self.statuses.append(SetStatus(commit, passed, description, link))

    def file_text(self, path: str, commit: str) -> str | None:
        if self.cannot_read_files:
            raise GitHubError("the token may not read files")
        return self.files.get((path, commit))

    def artifacts_named(self, name: str) -> list[Artifact]:
        return [a for a in self.artifacts if self.artifact_names[a.id] == name]

    def workflow_of_run(self, run_id: int) -> int:
        return self.workflows[run_id]

    def download_artifact(self, artifact_id: int) -> bytes:
        return self.zips[artifact_id]

    def keep_artifact(
        self,
        artifact_id: int,
        workflow: int,
        created_at: str,
        files: dict[str, str],
        pull_request: int = 12,
    ) -> None:
        """Keep a findings artifact of the pull request, from a run of the workflow."""
        self.artifact_names[artifact_id] = findings_artifact_name(pull_request)
        run_id = 1000 + artifact_id
        self.workflows[run_id] = workflow
        self.artifacts.append(Artifact(artifact_id, run_id, created_at))
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            for name, text in files.items():
                archive.writestr(name, text)
        self.zips[artifact_id] = zipped.getvalue()
