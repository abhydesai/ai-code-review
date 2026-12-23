"""Calls a model through OpenRouter or the Anthropic API, and adds up the cost."""

import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

OPENROUTER = "openrouter"
ANTHROPIC = "anthropic"
_URLS = {
    OPENROUTER: "https://openrouter.ai/api/v1/chat/completions",
    ANTHROPIC: "https://api.anthropic.com/v1/messages",
}
_KEY_NAMES = {OPENROUTER: "OPENROUTER_API_KEY", ANTHROPIC: "ANTHROPIC_API_KEY"}
ANTHROPIC_VERSION = "2026-10-21"
# US dollars for a million tokens: input, output, cache write, cache read. OpenRouter
# reports the cost of each call itself, so only Anthropic models are listed.
ANTHROPIC_PRICES = {
    "claude-opus-5-6": (4.0, 20.0, 5.0, 0.2),
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.2),
    "claude-sonnet-5-6": (2.0, 10.0, 2.5, 0.1),
}
MAX_OUTPUT_TOKENS = 16000
MAX_TURNS = 40
REQUEST_SECONDS = 600
ATTEMPTS = 3
# The reasons OpenRouter gives when a model ended with no usable answer.
STOPPED_WITHOUT_AN_ANSWER = ("length", "content_filter", "error")
ASK_AGAIN = (
    "Your last answer could not be used. The problem: {problem}. "
    "Answer again with one JSON object and nothing else."
)

# What code can raise when a model hands it a value of the wrong kind or shape.
BROKEN_BY_WHAT_IT_WAS_GIVEN = (
    ValueError,
    TypeError,
    LookupError,
    AttributeError,
    OSError,
)

Send = Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]


class ModelError(Exception):
    """A model that gave no usable answer, with the reason."""


class SpendingCapReached(ModelError):
    """The review has spent its cap."""


@dataclass(frozen=True)
class Tool:
    """Something a model may call: its name, what it takes, and the code that runs it."""

    name: str
    description: str
    parameters: dict[str, Any]
    run: Callable[[dict[str, Any]], str]


class Spending:
    """What one review has spent across all its model calls, against its cap.

    It also adds up how long each model took, since every call already passes it.
    """

    def __init__(self, cap_usd: float) -> None:
        self.cap_usd = cap_usd
        self.spent_usd = 0.0
        self.spent_by_model_usd: dict[str, float] = {}
        self.seconds_by_model: dict[str, float] = {}
        self._lock = threading.Lock()

    def add(self, cost_usd: float, model: str) -> None:
        """Record the cost of one call to a model."""
        with self._lock:
            self.spent_usd += cost_usd
            earlier = self.spent_by_model_usd.get(model, 0.0)
            self.spent_by_model_usd[model] = earlier + cost_usd

    def add_seconds(self, seconds: float, model: str) -> None:
        """Record how long one question to a model took, its tool calls included."""
        with self._lock:
            earlier = self.seconds_by_model.get(model, 0.0)
            self.seconds_by_model[model] = earlier + seconds

    def refuse_past_the_cap(self) -> None:
        """Stop the next call once the cap is reached."""
        if self.spent_usd >= self.cap_usd:
            raise SpendingCapReached(
                f"the spending cap of ${self.cap_usd:.2f} was reached"
            )


def ask_model(
    provider: str,
    model: str,
    system: str,
    prompt: str,
    tools: Sequence[Tool],
    spending: Spending,
    send: Send | None = None,
    problem_with: Callable[[str], str] | None = None,
) -> str:
    """Ask the model, run the tools it calls until it answers, and return its answer.

    `problem_with` says what is wrong with an answer, or nothing. An answer with a
    problem is sent back once with the problem, and the next answer is returned.
    """
    send = send or post_json
    key = read_model_key(_KEY_NAMES[provider])
    turn = _openrouter_turn if provider == OPENROUTER else _anthropic_turn
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    started = time.monotonic()
    try:
        for _ in range(MAX_TURNS):
            spending.refuse_past_the_cap()
            answer = turn(model, system, messages, tools, spending, key, send)
            if answer is None:
                continue
            problem = problem_with(answer) if problem_with else ""
            if not problem:
                return answer
            problem_with = None
            # Some servers refuse an empty message, so an empty answer is left out.
            if answer.strip():
                messages.append({"role": "assistant", "content": answer})
            asked_again = ASK_AGAIN.format(problem=problem)
            messages.append({"role": "user", "content": asked_again})
        raise ModelError(f"{model} was still calling tools after {MAX_TURNS} turns")
    finally:
        # A question that failed took time too, so it is counted.
        spending.add_seconds(time.monotonic() - started, model)


def read_json_answer(text: str) -> dict[str, Any] | None:
    """Return the JSON object in a model's answer, or None when there is none."""
    start, end = text.find("{"), text.rfind("}")
    try:
        answer = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return answer if isinstance(answer, dict) else None


def read_model_key(name: str) -> str:
    """Return a model key from the environment, or from `.env` beside this package."""
    value = read_environment_value(name)
    if not value:
        raise ModelError(f"{name} is not set in the environment or in .env")
    if not (value.isascii() and value.isprintable()):
        raise ModelError(f"{name} holds a character an HTTP header cannot carry")
    return value


def without_model_keys(text: str) -> str:
    """Return the text with the value of each model key replaced by the key's name."""
    for name in _KEY_NAMES.values():
        try:
            value = read_environment_value(name)
        except ModelError:
            continue
        if not value:
            continue
        # An error can quote the key as Python or JSON writes it, with escapes.
        written = {value, repr(value)[1:-1], json.dumps(value)[1:-1]}
        for form in sorted(written, key=len, reverse=True):
            text = text.replace(form, f"[{name}]")
    return text


def read_environment_value(name: str) -> str:
    """Return a variable from the environment or `.env`, or nothing when it is not set.

    The whitespace around the value is removed.
    """
    # A secret is often saved with a newline at its end.
    value = os.environ.get(name, "").strip()
    keys_file = Path(__file__).resolve().parent.parent / ".env"
    if not value and keys_file.is_file():
        try:
            lines = keys_file.read_text().splitlines()
        except (OSError, UnicodeDecodeError) as error:
            raise ModelError(f".env could not be read: {type(error).__name__}") from error
        for line in lines:
            found, _, rest = line.partition("=")
            if found.strip() == name:
                value = rest.strip().strip("'\"")
    return value


def post_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """Send one request and return the reply, trying again when the server is busy."""
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", **headers},
        method="POST",
    )
    host = url.split("/")[2]
    problem = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2**attempt)
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_SECONDS) as reply:
                return json.loads(reply.read())
        except urllib.error.HTTPError as error:
            said = without_model_keys(error.read().decode("utf-8", "replace"))[:300]
            problem = f"{host} answered {error.code}: {said}"
            if error.code != 429 and error.code < 500:
                break
        except OSError as error:
            problem = f"{host} could not be reached or read: {error}"
        except json.JSONDecodeError as error:
            problem = f"{host} gave a reply that is not JSON: {error}"
        except (http.client.HTTPException, ValueError) as error:
            # The text of these errors can hold a header's value, which is a key.
            problem = f"{host} could not be reached or read: {type(error).__name__}"
    raise ModelError(problem)


def _run_tool(tools: Sequence[Tool], name: str, arguments: object) -> str:
    """Run the tool the model named and return what it says."""
    tool = next((tool for tool in tools if tool.name == name), None)
    if tool is None:
        return f"There is no tool named {name}."
    if not isinstance(arguments, dict):
        return "The arguments must be a JSON object."
    try:
        return tool.run(arguments)
    except BROKEN_BY_WHAT_IT_WAS_GIVEN as error:
        return f"The tool could not run: {type(error).__name__}: {error}"


def _openrouter_turn(
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    tools: Sequence[Tool],
    spending: Spending,
    key: str,
    send: Send,
) -> str | None:
    """Send the conversation; return the answer, or run the tool calls and return None."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "usage": {"include": True},
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]
    reply = send(_URLS[OPENROUTER], {"authorization": f"Bearer {key}"}, body)
    try:
        cost = reply["usage"]["cost"]
        message = reply["choices"][0]["message"]
        calls = message.get("tool_calls") or []
        stopped = reply["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        said = json.dumps(reply.get("error", "no answer and no cost"))
        said = without_model_keys(said)[:300]
        raise ModelError(f"{model} gave a reply the core cannot use: {said}") from error
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        raise ModelError(f"OpenRouter did not report what the call to {model} cost")
    spending.add(cost, model)
    if not calls:
        if stopped in STOPPED_WITHOUT_AN_ANSWER:
            raise ModelError(f"{model} stopped without an answer: {stopped}")
        return message.get("content") or ""
    messages.append(message)
    for call in calls:
        try:
            name, call_id = call["function"]["name"], call["id"]
            arguments = json.loads(call["function"]["arguments"])
        except (KeyError, TypeError) as error:
            raise ModelError(f"{model} sent a tool call the core cannot read") from error
        except ValueError:
            arguments = None
        said = _run_tool(tools, name, arguments)
        messages.append({"role": "tool", "tool_call_id": call_id, "content": said})
    return None


def _anthropic_turn(
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    tools: Sequence[Tool],
    spending: Spending,
    key: str,
    send: Send,
) -> str | None:
    """Send the conversation; return the answer, or run the tool calls and return None."""
    if model not in ANTHROPIC_PRICES:
        raise ModelError(f"the core has no price for {model}, so it cannot keep to a cap")
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "system": system,
        "messages": messages,
        "output_config": {"effort": "high"},
        # Each turn resends the whole conversation, so the part already sent is cached.
        "cache_control": {"type": "ephemeral"},
    }
    if tools:
        body["tools"] = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.parameters,
            }
            for tool in tools
        ]
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    reply = send(_URLS[ANTHROPIC], headers, body)
    try:
        usage, content, stopped = reply["usage"], reply["content"], reply["stop_reason"]
        spending.add(_anthropic_cost(model, usage), model)
    except (KeyError, TypeError) as error:
        raise ModelError(f"{model} gave a reply the core cannot use") from error
    try:
        if stopped == "end_turn":
            return "".join(block["text"] for block in content if block["type"] == "text")
        if stopped != "tool_use":
            raise ModelError(f"{model} stopped without an answer: {stopped}")
        results = [
            {
                "type": "tool_result",
                "tool_use_id": block["id"],
                "content": _run_tool(tools, block["name"], block["input"]),
            }
            for block in content
            if block["type"] == "tool_use"
        ]
    except (KeyError, TypeError) as error:
        raise ModelError(f"{model} gave a reply the core cannot use") from error
    # The whole reply goes back unchanged, its thinking blocks included.
    messages.append({"role": "assistant", "content": content})
    messages.append({"role": "user", "content": results})
    return None


def _anthropic_cost(model: str, usage: dict[str, Any]) -> float:
    """Work out the cost of one call from its token counts."""
    fresh, output, cache_write, cache_read = ANTHROPIC_PRICES[model]
    return (
        usage["input_tokens"] * fresh
        + usage["output_tokens"] * output
        + (usage.get("cache_creation_input_tokens") or 0) * cache_write
        + (usage.get("cache_read_input_tokens") or 0) * cache_read
    ) / 1_000_000
