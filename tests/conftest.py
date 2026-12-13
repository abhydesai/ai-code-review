"""Keeps every test away from the machine's own keys, `.env` and records folder."""

from pathlib import Path

import pytest

from ai_code_review import models
from ai_code_review.review_records import RECORDS_VARIABLE


@pytest.fixture(autouse=True)
def _made_up_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "made-up-openrouter-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-anthropic-key")
    # A variable that is not set is looked up in `.env` beside the package. A real one
    # could name a records folder, and a test's review would be copied into it.
    monkeypatch.delenv(RECORDS_VARIABLE, raising=False)
    monkeypatch.setattr(models, "__file__", str(tmp_path / "no-package" / "models.py"))
