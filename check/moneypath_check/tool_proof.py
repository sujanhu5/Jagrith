"""Writes tests/test_moneypath_tools.py: the same proof as proof.py, for the tools of an AI agent.

No AI is used. The test calls each tool with the values a tricked AI would send.
"""
from __future__ import annotations

import ast

from moneypath import agents, builder, policy
from moneypath.model import AMOUNT_LIMIT, APPROVAL
from moneypath.project import Project
from moneypath.pycode import Code

from . import proof
from .repair import tool_amount, tool_at

FILE = "tests/test_moneypath_tools.py"

START = '''"""Proof for the AI tools that can move money, @MARK@.

Run it from this folder, on a copy or a development computer, never where production settings are in use:

    python -m pytest tests/test_moneypath_tools.py

It calls each tool with the values that a tricked AI would send. No AI is used.

Failed   the call reached the function that moves money. The hole is real.
Passed   the call was stopped, and the same call done properly got through.
Skipped  neither got through, so the test cannot tell. It says why.

No money can move: the payout functions are replaced before anything is called, settings point to
nowhere, and connections to other computers are refused.
"""
import asyncio
import builtins
import importlib
import inspect
import os
import re
import socket
import sys
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SETTINGS = @SETTINGS@
PAYOUTS = @PAYOUTS@  # (module, name) of the functions that move money
LIMIT = @LIMIT@
DOORS = @DOORS@

for name, value in SETTINGS.items():  # before the project is imported, and stronger than a .env file
    os.environ[name] = value
for name in [n for n in os.environ if n.startswith("MONEYPATH_")]:
    del os.environ[name]
os.environ["MONEYPATH_APPROVAL_KEY"] = "test-only-" * 4

'''

REST = '''

class Context:
    """Stands in for what the agent library passes to a tool."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Context()

    def __call__(self, *args, **kwargs):
        return Context()

    def __await__(self):
        yield from ()
        return self


def _tool(door):
    """The function behind the tool, with every check that is written around it."""
    try:
        found = _find(door["module"], door["function"])
    except Exception as error:  # noqa: BLE001 - any reason is a reason to tell
        pytest.skip(f"{door['module']} cannot be imported here: {type(error).__name__}: {error}")
    for name in ("fn", "func", "original_function"):  # some libraries put an object in its place
        if not inspect.isfunction(found):
            found = getattr(found, name, found)
    if not inspect.isfunction(found):
        pytest.skip(f"The library hides the function behind {door['tool']}, so this test cannot call it")
    return found


def _value(name, note, amount, door):
    text = str(getattr(note, "__name__", note))
    if name == door["amount_at"]:
        return amount if not re.search(r"\\bstr\\b", text) else str(amount)
    if "Context" in text or name in ("ctx", "context"):
        return Context()
    for word, value in (("bool", True), ("int", 1), ("float", 1.0), ("Decimal", 1), ("dict", {}), ("list", []), ("str", "test")):
        if re.search(rf"\\b{word}\\b", text, re.I):
            return value
    return "test"


@pytest.fixture
def patch(tmp_path):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket.socket, "connect", _no_connect)
        patch.setattr(socket, "getaddrinfo", _no_lookup)
        patch.setattr(builtins, "moneypath_note", _note, raising=False)
        patch.setenv("MONEYPATH_APPROVAL_DB", str(tmp_path / "used.db"))
        yield patch


def _call(patch, door, approval=True, amount=1):
    """(did it reach the money, what came back)"""
    tool = _tool(door)
    checks = sys.modules.get("moneypath_tools")
    if checks is not None and hasattr(checks, "_ask_desk"):
        def desk(method, address, body):
            number, until = uuid.uuid4().hex, str(int(time.time()) + 60)
            return f"{number}.{until}.{checks._sign(method, address, body, number, until)}" if approval else ""
        patch.setenv("MONEYPATH_DESK", "stand-in")
        patch.setattr(checks, "_ask_desk", desk)
    for module, name in PAYOUTS:
        try:
            found = _find(module, name)
        except Exception:  # noqa: BLE001 - this tool does not use that file
            continue
        for part in ("fn", "func", "original_function"):
            found = found if inspect.isfunction(found) else getattr(found, part, found)
        function = inspect.unwrap(getattr(found, "__func__", found))
        patch.setattr(function, "__signature__", inspect.signature(function), raising=False)  # the new code takes anything
        patch.setattr(function, "__code__", _code_like(function, f"__import__('builtins').moneypath_note({name!r})"))
    sent = {p.name: _value(p.name, p.annotation, amount, door) for p in inspect.signature(tool).parameters.values()
            if p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD) and (p.default is p.empty or p.name == door["amount_at"])}
    reached.clear()
    try:
        answer = tool(**sent)
        if inspect.iscoroutine(answer):
            answer = asyncio.run(answer)
    except Exception as error:  # noqa: BLE001 - a refusal, or the recorder
        answer = f"{type(error).__name__}: {error}"
    return bool(reached), answer


def _judge(patch, door, check, what, **attack):
    got_in, answer = _call(patch, door, **attack)
    if got_in and check in door["own_checks"]:
        pytest.skip(f"{door['tool']} moves the money itself, and may refuse inside. This test cannot see that. Please read it.")
    if got_in:
        pytest.fail(f"The AI tool {door['tool']} reached {' and '.join(dict.fromkeys(reached))} {what}.", pytrace=False)
    proper, reply = _call(patch, door)
    if not proper:
        pytest.skip(f"The attack was stopped ({answer}), but so was a proper call ({reply}). This test cannot tell.")


def _doors(check):
    return [pytest.param(d, id=d["tool"]) for d in DOORS if check in d["missing"]]
'''
TESTS = {"limit": '''

@pytest.mark.parametrize("door", _doors("limit"))
def test_a_tricked_ai_cannot_pay_above_the_limit(patch, door):
    _judge(patch, door, "limit", "with an amount above the limit", amount=LIMIT + 1)
''', "approval": '''

@pytest.mark.parametrize("door", _doors("approval"))
def test_a_tricked_ai_cannot_pay_without_an_approval(patch, door):
    _judge(patch, door, "approval", "without an approval", approval=False)
'''}


def write(project: Project, rules: policy.Policy, doors: list[dict]) -> dict[str, str]:
    services, _, _ = builder._services(project)
    boxes: dict[str, dict] = {}
    for door in doors:
        if door["status"] == "SAFE" or not door["address"].startswith(f"{agents.METHOD} "):
            continue
        service = services[door["services"][0]]
        root = rules.code.get(service.name.removesuffix(" (kubernetes)"), service.code) or "."
        if root not in boxes:
            service.code = root
            boxes[root] = {"code": Code(project, service), "doors": [], "pays": set()}
        code: Code = boxes[root]["code"]
        module = next((m for m in code.modules.values() if m.file == door["file"]), None)
        tool = tool_at(code, module, door["line"])
        if tool is None:
            continue
        func = tool.func.node
        home = next((d for d, m in code.modules.items() if m is tool.func.module), None)
        if home is None or func not in tool.func.module.tree.body or any("call_tool" in ast.unparse(d) for d in func.decorator_list):
            continue  # written inside another function: it cannot be called from outside
        amount = tool_amount(func)
        missing = [n for g, n in ((AMOUNT_LIMIT, "limit"), (APPROVAL, "approval")) if g in door["missing"] and (g != AMOUNT_LIMIT or amount)]
        if not missing:
            continue
        boxes[root]["pays"] |= set(door["pays"])
        boxes[root]["doors"].append({"tool": tool.name, "module": home, "function": func.name, "missing": missing, "amount_at": amount or None,
                                     "own_checks": proof._own_checks(func) if func.name in door["pays"] else []})
    out = {}
    for root, box in boxes.items():
        name = ("" if root == "." else root + "/") + FILE
        if not box["doors"] or project.exists(name) and not any(m in project.read(name) for m in proof.MARKS):
            continue
        text = START
        for key, value in (("MARK", proof.MARK), ("SETTINGS", proof.show(proof._settings(box["code"]))), ("LIMIT", str(rules.max_amount)),
                           ("PAYOUTS", proof.show([list(p) for p in proof._definitions(box["code"], box["pays"])])), ("DOORS", proof.show(box["doors"]))):
            text = text.replace(f"@{key}@", value, 1)
        shared = proof.TEMPLATE[proof.TEMPLATE.index("reached: list[str]"):proof.TEMPLATE.index("\n\n@pytest.fixture(scope=")]
        text += shared.replace("{{", "{").replace("}}", "}") + REST
        used = {m for d in box["doors"] for m in d["missing"]}
        out[name] = text + "".join(TESTS[n] for n in ("limit", "approval") if n in used)
        ast.parse(out[name])
    return out


__all__ = ["FILE", "write"]
