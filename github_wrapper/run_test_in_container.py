"""The test launcher for GitHub: runs one test command in a container with no network.

The core calls it as `<launcher> <side> <test command...>` in the folder of the copy it
made. The container sees that folder, its side's installed dependencies read-only, and
none of the job's environment.
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

from ai_code_review.test_runs import TIME_LIMIT_VARIABLE
from github_wrapper.test_containers import (
    CODE_IN_CONTAINER,
    DEPENDENCIES_VARIABLE,
    NODE_IMAGE,
    PYTHON_IN_CONTAINER,
    UV_IMAGE,
    docker_run,
    mount,
)

IMAGE_FOR_COMMAND = {"uv": UV_IMAGE, "npx": NODE_IMAGE}
INSTALLED_FOLDERS = (".venv", "node_modules")
# The core kills the launcher at the time limit, and a killed `docker run` leaves its
# container running. So the launcher stops the container this long before the limit.
SECONDS_KEPT_FOR_STOPPING = 10
# The core reads 1 as a failed test and 125 as a run that could not be made.
STOPPED_AT_THE_TIME_LIMIT = 124
COULD_NOT_RUN = 125


def run_test_in_container(side: str, command: list[str], copy: Path) -> int:
    """Run the command on the copy in a container and return its exit code."""
    image = IMAGE_FOR_COMMAND.get(command[0]) if command else None
    if image is None:
        print(f"no image runs {command[:1]}", file=sys.stderr)
        return COULD_NOT_RUN
    # A relative path would be read inside the copy, where the launcher is started.
    dependencies = Path(os.environ.get(DEPENDENCIES_VARIABLE, ""))
    installed = dependencies / side
    if not dependencies.is_absolute() or not (installed / "code").is_dir():
        print(
            f"{DEPENDENCIES_VARIABLE} must be the full path of a folder with an "
            f"install for the {side}",
            file=sys.stderr,
        )
        return COULD_NOT_RUN
    mounts = [
        *mount(copy, CODE_IN_CONTAINER),
        *mount(installed / "python", PYTHON_IN_CONTAINER, read_only=True),
    ]
    for name in INSTALLED_FOLDERS:
        if (installed / "code" / name).is_dir():
            # Made here so that Docker does not make it, owned by root, in the copy.
            (copy / name).mkdir(exist_ok=True)
            mounts += mount(
                installed / "code" / name, f"{CODE_IN_CONTAINER}/{name}", read_only=True
            )
    container = f"ai-code-review-test-{uuid.uuid4().hex}"
    offline = ["--network", "none", "--env", "UV_OFFLINE=1", "--env", "UV_NO_SYNC=1"]
    run = [*docker_run("--name", container, *offline, *mounts), image, *command]
    limit = float(os.environ.get(TIME_LIMIT_VARIABLE, "300"))
    try:
        done = subprocess.run(
            run, check=False, timeout=max(limit - SECONDS_KEPT_FOR_STOPPING, 1)
        )
    except subprocess.TimeoutExpired:
        _stop(container)
        return STOPPED_AT_THE_TIME_LIMIT
    return done.returncode


def _stop(container: str) -> None:
    """Kill the container, and say so when that may not have worked."""
    kill = ["docker", "kill", container]
    try:
        stopped = subprocess.run(
            kill, check=False, capture_output=True, timeout=SECONDS_KEPT_FOR_STOPPING / 2
        ).returncode
    except subprocess.TimeoutExpired:
        stopped = 1
    if stopped:
        print(f"the container {container} may still be running", file=sys.stderr)


def main() -> int:
    """Run the side and the test command given on the command line, in this folder."""
    if len(sys.argv) < 3:
        print("usage: <launcher> <side> <test command...>", file=sys.stderr)
        return COULD_NOT_RUN
    try:
        return run_test_in_container(sys.argv[1], sys.argv[2:], Path.cwd())
    except (OSError, ValueError) as error:
        # Left uncaught, this would end with exit code 1, a failed test to the core.
        print(f"the test could not be run: {error}", file=sys.stderr)
        return COULD_NOT_RUN
