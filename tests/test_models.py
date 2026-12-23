"""Tests for calling a model with tools, against made-up server replies."""

import http.client
import io
import json
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from ai_code_review import models
from ai_code_review.models import (
    ANTHROPIC,
    OPENROUTER,
    ModelError,
    Spending,
    SpendingCapReached,
    Tool,
    ask_model,
    post_json,
    without_model_keys,
)

ECHO = Tool(
    "echo",
    "Say it back.",
    {"type": "object", "properties": {"text": {"type": "string"}}},
    lambda arguments: f"you said {arguments.get('text')}",
)


class Server:
    """Answers each request with the next made-up reply and keeps what was sent."""

    def __init__(self, *replies: dict[str, Any]) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []

    def __call__(
        self, url: str, headers: dict[str, str], body: dict[str, Any]
    ) -> dict[str, Any]:
        self.requests.append(json.loads(json.dumps(body)))
        self.headers.append(headers)
        return self.replies.pop(0)


def _openrouter(message: dict[str, Any], cost: float = 0.01) -> dict[str, Any]:
    return {"choices": [{"message": message}], "usage": {"cost": cost}}


def _openrouter_tool_call(text: str) -> dict[str, Any]:
    call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "echo", "arguments": json.dumps({"text": text})},
    }
    return _openrouter({"role": "assistant", "content": None, "tool_calls": [call]})


def _anthropic(content: list[dict[str, Any]], stopped: str) -> dict[str, Any]:
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000}
    return {"content": content, "stop_reason": stopped, "usage": usage}


def test_an_openrouter_model_gets_its_tool_result_back_and_its_answer_is_returned() -> (
    None
):
    server = Server(
        _openrouter_tool_call("hello"),
        _openrouter({"role": "assistant", "content": "done"}, cost=0.02),
    )
    spending = Spending(cap_usd=1)
    answer = ask_model(
        OPENROUTER, "a/model", "system", "prompt", [ECHO], spending, server
    )
    assert answer == "done"
    sent_back = server.requests[1]["messages"]
    assert sent_back[0] == {"role": "system", "content": "system"}
    assert sent_back[2]["tool_calls"][0]["id"] == "call_1"
    assert sent_back[3] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "you said hello",
    }
    assert spending.spent_usd == pytest.approx(0.03)
    assert spending.spent_by_model_usd == pytest.approx({"a/model": 0.03})
    assert server.headers[0] == {"authorization": "Bearer made-up-openrouter-key"}


def test_an_anthropic_model_gets_its_tool_result_back_with_its_whole_reply() -> None:
    thinking = {"type": "thinking", "thinking": "", "signature": "made-up"}
    tool_use = {
        "type": "tool_use",
        "id": "toolu_1",
        "name": "echo",
        "input": {"text": "x"},
    }
    server = Server(
        _anthropic([thinking, tool_use], "tool_use"),
        _anthropic([{"type": "text", "text": "done"}], "end_turn"),
    )
    spending = Spending(cap_usd=100)
    answer = ask_model(
        ANTHROPIC, "claude-opus-5-6", "system", "prompt", [ECHO], spending, server
    )
    assert answer == "done"
    second = server.requests[1]
    assert second["system"] == "system"
    assert second["messages"][1] == {"role": "assistant", "content": [thinking, tool_use]}
    assert second["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "you said x"}
    ]
    assert second["tools"][0]["input_schema"] == ECHO.parameters
    # Two calls, each a million input tokens at $4 and 100,000 output tokens at $20.
    assert spending.spent_usd == pytest.approx(2 * (4.0 + 2.0))


def test_a_models_time_covers_its_tool_calls_and_counts_a_question_that_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [100.0]
    monkeypatch.setattr(models.time, "monotonic", lambda: clock[0])

    def slow_echo(arguments: dict[str, Any]) -> str:
        clock[0] += 30.0
        return "said"

    slow = Tool("echo", "Say it back.", ECHO.parameters, slow_echo)
    server = Server(
        _openrouter_tool_call("hello"),
        _openrouter({"role": "assistant", "content": "done"}),
        {"error": {"message": "no such model"}},
    )
    spending = Spending(cap_usd=1)
    ask_model(OPENROUTER, "a/model", "s", "p", [slow], spending, server)
    clock[0] += 7.0
    assert spending.seconds_by_model == pytest.approx({"a/model": 30.0})
    with pytest.raises(ModelError):
        ask_model(OPENROUTER, "b/model", "s", "p", [], spending, server)
    assert spending.seconds_by_model == pytest.approx({"a/model": 30.0, "b/model": 0.0})


def test_cached_tokens_are_costed_at_their_own_prices() -> None:
    usage = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_creation_input_tokens": 1_000_000,
        "cache_read_input_tokens": 1_000_000,
    }
    reply = {
        "content": [{"type": "text", "text": "ok"}],
        "stop_reason": "end_turn",
        "usage": usage,
    }
    spending = Spending(cap_usd=100)
    ask_model(ANTHROPIC, "claude-opus-5-6", "s", "p", [], spending, Server(reply))
    assert spending.spent_usd == pytest.approx(5.0 + 0.2)


def test_a_sonnet_verifier_is_costed_at_its_own_prices() -> None:
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    reply = {
        "content": [{"type": "text", "text": "ok"}],
        "stop_reason": "end_turn",
        "usage": usage,
    }
    spending = Spending(cap_usd=100)
    ask_model(ANTHROPIC, "claude-sonnet-5-6", "s", "p", [], spending, Server(reply))
    assert spending.spent_usd == pytest.approx(2.0 + 10.0)


def test_no_call_is_made_once_the_spending_cap_is_reached() -> None:
    server = Server(_openrouter_tool_call("hello"), _openrouter({"content": "done"}))
    spending = Spending(cap_usd=0.01)
    with pytest.raises(SpendingCapReached):
        ask_model(OPENROUTER, "a/model", "s", "p", [ECHO], spending, server)
    assert len(server.requests) == 1
    assert spending.spent_usd == pytest.approx(0.01)


@pytest.mark.parametrize(
    "reply",
    [
        {"choices": [{"message": {"content": "an answer with no cost"}}]},
        {"choices": [{"message": {"content": "x"}}], "usage": {"cost": "free"}},
        {"error": {"message": "no such model"}},
        {"choices": [], "usage": {"cost": 0.01}},
    ],
)
def test_an_openrouter_reply_without_an_answer_or_a_cost_is_an_error(
    reply: dict[str, Any],
) -> None:
    with pytest.raises(ModelError):
        ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), Server(reply))


@pytest.mark.parametrize("stopped", ["refusal", "max_tokens"])
def test_an_anthropic_model_that_stops_without_an_answer_is_an_error(
    stopped: str,
) -> None:
    server = Server(_anthropic([{"type": "text", "text": "partial"}], stopped))
    with pytest.raises(ModelError, match=stopped):
        ask_model(ANTHROPIC, "claude-opus-5-6", "s", "p", [], Spending(100), server)


def test_an_anthropic_model_without_a_known_price_is_refused_before_any_call() -> None:
    server = Server()
    with pytest.raises(ModelError, match="no price"):
        ask_model(ANTHROPIC, "claude-unknown", "s", "p", [], Spending(100), server)
    assert server.requests == []


def test_a_tool_call_the_core_cannot_run_is_answered_and_does_not_end_the_review() -> (
    None
):
    unknown = _openrouter_tool_call("hello")
    unknown["choices"][0]["message"]["tool_calls"][0]["function"] = {
        "name": "delete_everything",
        "arguments": "not json",
    }
    server = Server(unknown, _openrouter({"content": "done"}))
    assert (
        ask_model(OPENROUTER, "a/model", "s", "p", [ECHO], Spending(1), server) == "done"
    )
    assert (
        "no tool named delete_everything" in server.requests[1]["messages"][3]["content"]
    )


def test_a_model_that_never_stops_calling_tools_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(models, "MAX_TURNS", 3)
    server = Server(*[_openrouter_tool_call("again") for _ in range(3)])
    with pytest.raises(ModelError, match="still calling tools"):
        ask_model(OPENROUTER, "a/model", "s", "p", [ECHO], Spending(1), server)


def test_a_missing_key_is_an_error_that_names_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(models, "__file__", "/nowhere/ai_code_review/models.py")
    with pytest.raises(ModelError, match="OPENROUTER_API_KEY"):
        ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), Server())


def _http_error(code: int, said: str) -> urllib.error.HTTPError:
    body = io.BytesIO(said.encode())
    return urllib.error.HTTPError("https://x", code, "error", Message(), body)


def test_a_busy_server_is_tried_again_and_a_refused_request_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcomes: list[Any] = [_http_error(529, "busy"), io.BytesIO(b'{"ok": true}')]
    calls = []

    def urlopen(request: Any, timeout: float) -> Any:
        calls.append(request)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(models.time, "sleep", lambda seconds: None)
    assert post_json("https://example.test/v1", {"x-api-key": "k"}, {}) == {"ok": True}
    assert len(calls) == 2
    outcomes[:] = [_http_error(400, "bad request"), io.BytesIO(b"{}")]
    with pytest.raises(ModelError, match="example.test answered 400: bad request"):
        post_json("https://example.test/v1", {"x-api-key": "k"}, {})
    assert len(calls) == 3


def test_a_tool_that_breaks_on_a_models_arguments_tells_the_model_so() -> None:
    def breaks(arguments: dict[str, Any]) -> str:
        raise ValueError("embedded null byte")

    tool = Tool("echo", "Breaks.", {"type": "object"}, breaks)
    server = Server(_openrouter_tool_call("x"), _openrouter({"content": "done"}))
    assert (
        ask_model(OPENROUTER, "a/model", "s", "p", [tool], Spending(1), server) == "done"
    )
    assert "could not run: ValueError" in server.requests[1]["messages"][3]["content"]


@pytest.mark.parametrize(
    "call", [{"id": "c1"}, {"id": "c1", "function": {"name": "echo", "arguments": None}}]
)
def test_an_openrouter_tool_call_the_core_cannot_read_is_a_model_error(
    call: dict[str, Any],
) -> None:
    server = Server(_openrouter({"role": "assistant", "tool_calls": [call]}))
    with pytest.raises(ModelError):
        ask_model(OPENROUTER, "a/model", "s", "p", [ECHO], Spending(1), server)


def test_an_anthropic_block_the_core_cannot_read_is_a_model_error() -> None:
    server = Server(_anthropic([{"type": "tool_use", "name": "echo"}], "tool_use"))
    with pytest.raises(ModelError):
        ask_model(ANTHROPIC, "claude-opus-5-6", "s", "p", [ECHO], Spending(100), server)


def test_a_key_saved_with_a_newline_at_its_end_is_sent_without_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "made-up-openrouter-key\n")
    server = Server(_openrouter({"role": "assistant", "content": "done"}))
    ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), server)
    assert server.headers[0] == {"authorization": "Bearer made-up-openrouter-key"}


def test_a_key_a_header_cannot_carry_is_an_error_that_names_it_and_hides_its_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "first-half\nsecond-half")
    server = Server()
    with pytest.raises(ModelError, match="ANTHROPIC_API_KEY") as raised:
        ask_model(ANTHROPIC, "claude-opus-5-6", "s", "p", [], Spending(100), server)
    assert "first-half" not in str(raised.value)
    assert "second-half" not in str(raised.value)
    assert server.requests == []


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Invalid header value b'Bearer made-up-key\\n'"),
        http.client.InvalidURL("nonnumeric port: 'made-up-key'"),
    ],
)
def test_a_request_that_cannot_be_built_or_sent_is_reported_without_the_errors_text(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def urlopen(request: Any, timeout: float) -> Any:
        raise error

    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(models.time, "sleep", lambda seconds: None)
    with pytest.raises(ModelError, match=type(error).__name__) as raised:
        post_json("https://example.test/v1", {"x-api-key": "made-up-key"}, {})
    assert "made-up-key" not in str(raised.value)


def test_the_values_of_the_model_keys_are_replaced_in_a_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "made-up-openrouter-key\n")
    text = "sent Bearer made-up-openrouter-key and made-up-anthropic-key"
    assert without_model_keys(text) == (
        "sent Bearer [OPENROUTER_API_KEY] and [ANTHROPIC_API_KEY]"
    )


def test_a_key_written_in_an_escaped_form_is_replaced_in_a_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = 'first-half\nsecond"half'
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    for written in (repr(key), repr(key.encode()), json.dumps(key)):
        said = without_model_keys(f"Invalid header value {written}")
        assert "first-half" not in said
        assert "half" not in said.replace("[OPENROUTER_API_KEY]", "")


def test_a_key_in_a_servers_reply_is_replaced_before_the_reply_is_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = "x" * 290 + "made-up-openrouter-key"

    def urlopen(request: Any, timeout: float) -> Any:
        raise _http_error(400, said)

    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    with pytest.raises(ModelError) as raised:
        post_json("https://example.test/v1", {}, {})
    assert "made-up" not in str(raised.value)
    reply = {"error": {"message": said}}
    with pytest.raises(ModelError) as raised:
        ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), Server(reply))
    assert "made-up" not in str(raised.value)


def test_an_env_file_that_cannot_be_read_is_an_error_that_names_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_bytes(b"OPENROUTER_API_KEY=\xff\n")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(models, "__file__", str(tmp_path / "package" / "models.py"))
    with pytest.raises(ModelError, match=r"\.env could not be read"):
        ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), Server())
    assert without_model_keys("a reason") == "a reason"


def test_a_reply_that_is_not_json_is_reported_as_such(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def urlopen(request: Any, timeout: float) -> Any:
        return io.BytesIO(b"<html>busy</html>")

    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(models.time, "sleep", lambda seconds: None)
    with pytest.raises(ModelError, match="example.test gave a reply that is not JSON"):
        post_json("https://example.test/v1", {}, {})


def test_a_key_that_is_not_in_the_environment_is_read_from_the_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("OTHER=x\nOPENROUTER_API_KEY='from-the-file'\n")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(models, "__file__", str(tmp_path / "package" / "models.py"))
    server = Server(_openrouter({"role": "assistant", "content": "done"}))
    ask_model(OPENROUTER, "a/model", "s", "p", [], Spending(1), server)
    assert server.headers[0] == {"authorization": "Bearer from-the-file"}


def _wants_json(answer: str) -> str:
    return "" if answer.startswith("{") else "it was not JSON"


def test_an_openrouter_answer_with_a_problem_is_sent_back_once_with_the_problem() -> None:
    server = Server(
        _openrouter({"role": "assistant", "content": "Here it is."}),
        _openrouter({"role": "assistant", "content": '{"ok": 1}'}, cost=0.02),
    )
    spending = Spending(cap_usd=1)
    answer = ask_model(
        OPENROUTER, "a/model", "s", "p", [], spending, server, problem_with=_wants_json
    )
    assert answer == '{"ok": 1}'
    earlier, asked_again = server.requests[1]["messages"][-2:]
    assert earlier == {"role": "assistant", "content": "Here it is."}
    assert asked_again["role"] == "user"
    assert "it was not JSON" in asked_again["content"]
    assert spending.spent_usd == pytest.approx(0.03)


def test_an_anthropic_answer_with_a_problem_is_sent_back_once_with_the_problem() -> None:
    server = Server(
        _anthropic([{"type": "text", "text": "Here it is."}], "end_turn"),
        _anthropic([{"type": "text", "text": '{"ok": 1}'}], "end_turn"),
    )
    answer = ask_model(
        ANTHROPIC,
        "claude-opus-5-6",
        "s",
        "p",
        [],
        Spending(100),
        server,
        problem_with=_wants_json,
    )
    assert answer == '{"ok": 1}'
    earlier, asked_again = server.requests[1]["messages"][-2:]
    assert earlier == {"role": "assistant", "content": "Here it is."}
    assert "it was not JSON" in asked_again["content"]


def test_an_empty_answer_is_not_sent_back_as_a_message_of_its_own() -> None:
    server = Server(
        _openrouter({"role": "assistant", "content": None}),
        _openrouter({"role": "assistant", "content": "{}"}),
    )
    ask_model(
        OPENROUTER, "a/model", "s", "p", [], Spending(1), server, problem_with=_wants_json
    )
    roles = [message["role"] for message in server.requests[1]["messages"]]
    assert roles == ["system", "user", "user"]


def test_a_second_answer_with_a_problem_is_returned_without_a_third_ask() -> None:
    server = Server(
        _openrouter({"role": "assistant", "content": "First."}),
        _openrouter({"role": "assistant", "content": "Second."}),
    )
    answer = ask_model(
        OPENROUTER, "a/model", "s", "p", [], Spending(1), server, problem_with=_wants_json
    )
    assert answer == "Second."
    assert len(server.requests) == 2


@pytest.mark.parametrize("stopped", ["length", "content_filter", "error"])
def test_an_openrouter_model_that_stops_without_an_answer_is_an_error_and_is_paid_for(
    stopped: str,
) -> None:
    reply = _openrouter({"role": "assistant", "content": '{"findings": ['})
    reply["choices"][0]["finish_reason"] = stopped
    spending = Spending(cap_usd=1)
    with pytest.raises(ModelError, match=f"stopped without an answer: {stopped}"):
        ask_model(OPENROUTER, "a/model", "s", "p", [], spending, Server(reply))
    assert spending.spent_usd == pytest.approx(0.01)
