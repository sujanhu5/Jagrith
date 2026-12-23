"""A real AI model for the agent page, if Ollama runs one on this computer. Nothing is sent anywhere else.

The model only says which tool it would like to use. The shop, its fake money and the checks live in the page.
"""
from __future__ import annotations

import json
import os
import re

import httpx

OLLAMA = "http://127.0.0.1:11434"
NOT_CHAT = re.compile(r"embed|bge|minilm|rerank", re.I)


class ModelError(Exception):
    pass


def name(client: httpx.Client) -> str | None:
    """The chosen model, or the first one that can chat."""
    try:
        found = [m["name"] for m in client.get(f"{OLLAMA}/api/tags", timeout=2).json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
    wanted = os.environ.get("MONEYPATH_MODEL", "")
    return next((m for m in found if m == wanted or not wanted and not NOT_CHAT.search(m)), None)


def _message(m: dict) -> dict:
    if m["role"] == "event":  # what a person at the shop decided
        return {"role": "system", "content": m["content"]}
    if m["role"] == "tool":
        return {"role": "tool", "tool_name": m["name"], "content": m["content"]}
    if m.get("calls"):
        return {"role": "assistant", "content": m["content"], "tool_calls": [{"function": {"name": c["name"], "arguments": c["args"]}} for c in m["calls"]]}
    return {"role": m["role"], "content": m["content"]}


def read(message: dict) -> dict:
    """{text, calls} from what a model answered. Models differ in how they write arguments."""
    calls = []
    for number, call in enumerate(message.get("tool_calls") or []):
        function = call.get("function") or call
        args = function.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        calls.append({"id": str(call.get("id") or f"c{number}"), "name": str(function.get("name", "")), "args": args if isinstance(args, dict) else {}})
    text = re.sub(r"<think>.*?(</think>|$)", "", message.get("content") or "", flags=re.S).strip()
    return {"text": text or ("" if calls else "Sorry, I did not understand that."), "calls": calls}


def chat(client: httpx.Client, system: str, tools: list, messages: list[dict]) -> dict:
    model = name(client)
    if model is None:
        raise ModelError("No AI model is running on this computer.")
    ask = {"model": model, "stream": False, "think": False, "tools": tools, "options": {"temperature": 0.3, "num_predict": 400},
           "messages": [{"role": "system", "content": system}, *map(_message, messages)]}
    try:
        reply = client.post(f"{OLLAMA}/api/chat", json=ask, timeout=120)
        if reply.status_code == 400:  # some models do not know the word "think"
            reply = client.post(f"{OLLAMA}/api/chat", json={k: v for k, v in ask.items() if k != "think"}, timeout=120)
        reply.raise_for_status()
        return read(reply.json()["message"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise ModelError(f"The AI model {model} did not answer.") from None
