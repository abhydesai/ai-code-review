"""The review job's command: fetches the findings file of the last review."""

import argparse
import io
import os
import sys
import zipfile
from pathlib import Path

from github_wrapper.github_api import GitHub, GitHubError, github_from_environment


def findings_artifact_name(number: int) -> str:
    """Return the name of the artifact that holds a pull request's findings file."""
    return f"ai-code-review-findings-pr-{number}"


def fetch_last_findings(github: GitHub, number: int, this_run: int) -> bytes | None:
    """Return the newest findings file a run of this workflow kept, None without one.

    An artifact with the same name from another workflow is passed over.
    """
    workflow = github.workflow_of_run(this_run)
    artifacts = github.artifacts_named(findings_artifact_name(number))
    for artifact in sorted(artifacts, key=lambda a: a.created_at, reverse=True):
        if github.workflow_of_run(artifact.run_id) == workflow:
            return _only_file_in(github.download_artifact(artifact.id))
    return None


def _only_file_in(zipped: bytes) -> bytes:
    """Return the one file the artifact holds."""
    try:
        with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
            names = archive.namelist()
            if len(names) != 1:
                raise GitHubError(f"the findings artifact holds {len(names)} files")
            return archive.read(names[0])
    except zipfile.BadZipFile as error:
        raise GitHubError(f"the findings artifact is not a zip file: {error}") from error


def main() -> int:
    """Write the last findings file of the pull request to `--out`, if there is one."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", type=int, required=True, help="the pull request's number")
    parser.add_argument("--out", type=Path, required=True)
    asked = parser.parse_args()
    try:
        github = github_from_environment()
        this_run = int(os.environ["GITHUB_RUN_ID"])
    except KeyError as error:
        print(f"the environment has no {error.args[0]}", file=sys.stderr)
        return 1
    try:
        found = fetch_last_findings(github, asked.pr, this_run)
    except GitHubError as error:
        print(f"the last findings file was not fetched: {error}", file=sys.stderr)
        return 1
    if found is None:
        print("This pull request has no earlier findings file.")
        return 0
    asked.out.write_bytes(found)
    print(f"Written to {asked.out}.")
    return 0
