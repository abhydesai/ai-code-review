"""What the install step and the test launcher share: the images and where things sit."""

import os
from pathlib import Path

# Public images, pinned by digest so that a tag moved later changes nothing here.
UV_IMAGE = (
    "ghcr.io/astral-sh/uv:python3.13-bookworm-slim"
    "@sha256:531f855bda2c73cd6ef67d56b733b357cea384185b3022bd09f05e002cd144ca"
)
NODE_IMAGE = (
    "node:24-bookworm-slim"
    "@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f"
)
# Names the folder the install step wrote, with one folder for each side.
DEPENDENCIES_VARIABLE = "AI_CODE_REVIEW_TEST_DEPENDENCIES"
# The code sits at the same path during the install and during a test run, because a
# virtual environment holds the full path it was made at.
CODE_IN_CONTAINER = "/work"
# Where `uv` keeps a Python it downloaded because the image's own did not fit.
PYTHON_IN_CONTAINER = "/opt/uv-python"


def docker_run(*options: str) -> list[str]:
    """Return the start of a `docker run` that leaves no root-owned file behind."""
    return [
        "docker",
        "run",
        "--rm",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--env",
        "HOME=/tmp",
        "--env",
        "UV_CACHE_DIR=/tmp/uv-cache",
        "--env",
        f"UV_PYTHON_INSTALL_DIR={PYTHON_IN_CONTAINER}",
        "--workdir",
        CODE_IN_CONTAINER,
        *options,
    ]


def mount(folder: Path, inside: str, read_only: bool = False) -> list[str]:
    """Return the option that shows the folder inside the container."""
    return ["--volume", f"{folder.resolve()}:{inside}{':ro' if read_only else ''}"]
