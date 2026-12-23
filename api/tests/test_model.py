"""The connection to a local AI model, with a stand-in for Ollama."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from moneypath_api import model
from moneypath_api.app import create_app

HEAD = {"X-MoneyPath": "1"}
ASK = {"system": "s", "tools": [], "messages": [
    {"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "calls": [{"id": "a", "name": "get_order", "args": {"order_id": "BG-1042"}}]},
    {"role": "tool", "id": "a", "name": "get_order", "content": "{}"}, {"role": "event", "content": "approved"}]}


def ollama(models, answer=None, strict=False):
    seen = []

    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in models]})
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(400) if strict and "think" in body else httpx.Response(200, json={"message": answer})
    return httpx.Client(transport=httpx.MockTransport(reply)), seen


@pytest.mark.parametrize("models,wanted,found", [([], "", None), (["nomic-embed-text"], "", None), (["bge-m3", "qwen3:4b"], "", "qwen3:4b"), (["a", "b"], "b", "b"), (["a"], "c", None)])
def test_it_picks_a_model_that_can_chat(monkeypatch, models, wanted, found):
    monkeypatch.setenv("MONEYPATH_MODEL", wanted)
    assert model.name(ollama(models)[0]) == found


@pytest.mark.parametrize("args", [{"x": 1}, '{"x": 1}'])
def test_tool_calls_are_read_in_both_ways_of_writing(args):
    client, seen = ollama(["m"], {"content": "<think>hm</think> ok", "tool_calls": [{"function": {"name": "t", "arguments": args}}]}, strict=True)
    assert model.chat(client, "s", [], ASK["messages"]) == {"text": "ok", "calls": [{"id": "c0", "name": "t", "args": {"x": 1}}]}
    assert len(seen) == 2 and [m["role"] for m in seen[1]["messages"]] == ["system", "user", "assistant", "tool", "system"]


@pytest.mark.parametrize("message", [{"content": ""}, {"content": "<think>never ends"}, {"content": None, "tool_calls": []}])
def test_an_empty_answer_still_says_something(message):
    assert model.read(message)["text"]


def test_broken_arguments_become_none():
    assert model.read({"tool_calls": [{"function": {"name": "t", "arguments": "{oops"}}, {"name": "u", "arguments": [1]}]})["calls"] == [
        {"id": "c0", "name": "t", "args": {}}, {"id": "c1", "name": "u", "args": {}}]


def test_the_address(tmp_path, monkeypatch):
    client = TestClient(create_app(Path(__file__).resolve().parents[2], tmp_path / "b.db"))
    monkeypatch.setattr(model, "OLLAMA", "http://127.0.0.1:1")
    assert client.get("/api/ai").json() == {"model": None, "where": "on this computer"}
    assert client.post("/api/ai/chat", json=ASK).status_code == 403
    assert client.post("/api/ai/chat", json=ASK, headers=HEAD).status_code == 503
    assert client.post("/api/ai/chat", json={**ASK, "messages": [{"role": "root", "content": "x"}]}, headers=HEAD).status_code == 422
