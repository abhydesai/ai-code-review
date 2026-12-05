"""Gives every test made-up model keys, so none reads the real environment or `.env`."""

import pytest


@pytest.fixture(autouse=True)
def _made_up_model_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "made-up-openrouter-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-anthropic-key")
