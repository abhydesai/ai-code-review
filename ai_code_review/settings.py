"""Reads a project's review settings from a file and fills in the defaults."""

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from ai_code_review.run_git import run_git

SETTINGS_FILE = ".ai-code-review.toml"
EVIDENCE_KINDS = ("reproduction", "weakened_check")


class SettingsError(ValueError):
    """A settings file that cannot be used, with the reason."""


@dataclass(frozen=True)
class Settings:
    """What a project can set. No field can turn off one of the three fixed rules."""

    reviewers: tuple[str, ...] = (
        "openai/gpt-6.2-sol-pro",
        "google/gemini-4-hydrogen",
        "moonshotai/kimi-k3.1-pro",
        "qwen/qwen4-max",
    )
    verifier: str = "claude-opus-5-5"
    critical_evidence: tuple[str, ...] = EVIDENCE_KINDS
    round_cap: int = 6
    round_warning: int = 3
    spending_cap_per_review_usd: float = 6.0
    spending_cap_per_pull_request_usd: float = 20.0
    max_suggestions_per_round: int = 15
    max_pre_existing_per_round: int = 5
    excluded_paths: tuple[str, ...] = ()
    # A project's own pytest options can fail a run whose one test passed, for example a
    # coverage threshold, so the default pytest command sets them aside.
    test_commands: tuple[str, ...] = ('uv run pytest -o addopts=""', "npx vitest run")
    test_runs_per_model: int = 3


def settings_in_checkout(checkout: Path) -> Settings:
    """Return the settings in the file at the root of the checkout, as it is on disk.

    The root is git's, so a run from a subfolder still finds the file.
    """
    failed, root = run_git(checkout, "rev-parse", "--show-toplevel")
    folder = checkout if failed else Path(root.strip())
    return read_settings_file(folder / SETTINGS_FILE)


def read_settings_file(path: Path, required: bool = False) -> Settings:
    """Return the settings in the file at `path`; the defaults when it is not there.

    A run on a person's machine reads the file on disk, so the person can change the
    settings without a commit. The GitHub workflow checks the project out at its
    default branch, so the file it reads is that branch's and not the change's.
    """
    if not path.is_file():
        if required:
            raise SettingsError(f"{path} is not a file")
        return Settings()
    # Covers the usual ways a file cannot be read, so the command prints FAIL and the
    # reason rather than a traceback.
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise SettingsError(f"{path} cannot be read: {error}") from error
    return parse_settings(text, str(path))


def parse_settings(text: str, source: str = SETTINGS_FILE) -> Settings:
    """Turn the text of a settings file into settings, refusing what it cannot use."""
    try:
        given = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"{source} is not valid TOML: {error}") from error
    defaults = {field.name: field.default for field in fields(Settings)}
    unknown = sorted(set(given) - set(defaults))
    if unknown:
        raise SettingsError(f"{source} has unknown settings: {', '.join(unknown)}")
    values = {name: _typed(name, value, defaults[name]) for name, value in given.items()}
    settings = Settings(**values)
    _check_values(settings)
    return settings


def _typed(name: str, value: object, default: object) -> Any:
    """Return the value in the type of its default, or refuse it."""
    if isinstance(default, tuple):
        if isinstance(value, list) and all(isinstance(v, str) and v for v in value):
            return tuple(value)
        raise SettingsError(f"{name} must be a list of non-empty strings")
    if isinstance(value, bool):
        raise SettingsError(f"{name} must not be true or false")
    if isinstance(default, float) and isinstance(value, int | float):
        return float(value)
    if isinstance(default, int) and isinstance(value, int):
        return value
    if isinstance(default, str) and isinstance(value, str) and value:
        return value
    raise SettingsError(f"{name} must be a {type(default).__name__}")


def _check_values(settings: Settings) -> None:
    """Refuse values that no review could run with."""
    if not settings.reviewers:
        raise SettingsError("reviewers must name at least one model")
    unknown_kinds = sorted(set(settings.critical_evidence) - set(EVIDENCE_KINDS))
    if unknown_kinds:
        kinds = ", ".join(unknown_kinds)
        raise SettingsError(f"critical_evidence has kinds the core cannot check: {kinds}")
    if not 1 <= settings.round_warning <= settings.round_cap:
        raise SettingsError("round_warning must be at least 1 and at most round_cap")
    if (
        min(
            settings.spending_cap_per_review_usd,
            settings.spending_cap_per_pull_request_usd,
        )
        <= 0
    ):
        raise SettingsError("the spending caps must be above zero")
    counts = (
        settings.max_suggestions_per_round,
        settings.max_pre_existing_per_round,
        settings.test_runs_per_model,
    )
    if min(counts) < 0:
        raise SettingsError("a count must not be negative")
