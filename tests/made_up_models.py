"""Stands in for the models in a test: answers each call from a script, no network."""

import json
import threading
from collections.abc import Callable, Sequence
from typing import Any

from ai_code_review.models import ANTHROPIC, ModelError, Spending, Tool

Answer = str | dict[str, Any] | Exception | Callable[[Sequence[Tool]], str]


class MadeUpModels:
    """Gives each model its scripted answers in turn, and records who was asked."""

    def __init__(
        self,
        answers: dict[str, list[Answer]],
        cost_usd: float = 0.1,
        seconds: float = 2.0,
    ) -> None:
        self.answers = {model: list(given) for model, given in answers.items()}
        self.cost_usd = cost_usd
        self.seconds = seconds
        self.asked: list[tuple[str, str]] = []
        self.prompts: list[str] = []
        self._lock = threading.Lock()

    def __call__(
        self,
        provider: str,
        model: str,
        system: str,
        prompt: str,
        tools: Sequence[Tool],
        spending: Spending,
        problem_with: Callable[[str], str] | None = None,
    ) -> str:
        spending.refuse_past_the_cap()
        with self._lock:
            self.asked.append((provider, model))
            self.prompts.append(prompt)
        # As the real call does, the time is counted once per question.
        spending.add_seconds(self.seconds, model)
        said = self._next_answer(model, tools, spending)
        # As the real call does, an answer with a problem is asked for once more.
        if problem_with and problem_with(said) and self.answers.get(model):
            said = self._next_answer(model, tools, spending)
        return said

    def _next_answer(self, model: str, tools: Sequence[Tool], spending: Spending) -> str:
        with self._lock:
            if not self.answers.get(model):
                raise ModelError("no answer")
            answer = self.answers[model].pop(0)
        spending.add(self.cost_usd, model)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, str):
            return answer
        if isinstance(answer, dict):
            return json.dumps(answer)
        return answer(tools)

    def verifier_calls(self) -> int:
        """Count the calls that went to the Anthropic API."""
        return sum(1 for provider, _ in self.asked if provider == ANTHROPIC)


def findings_answer(*findings: dict[str, Any]) -> dict[str, Any]:
    """Build a reviewer's answer."""
    return {"findings": list(findings)}
