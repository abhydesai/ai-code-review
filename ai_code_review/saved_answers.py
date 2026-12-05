"""Saves each reviewer's answer as it was returned, for a person to read later."""

from pathlib import Path


def empty_answers_folder(folder: Path) -> None:
    """Make the folder, and remove the answers an earlier review saved in it."""
    folder.mkdir(parents=True, exist_ok=True)
    for earlier in folder.glob("*.txt"):
        earlier.unlink()


def save_answer(folder: Path, model: str, answer: str) -> None:
    """Write one reviewer's answer to a file named after the model."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{model.replace('/', '_')}.txt").write_text(answer)
