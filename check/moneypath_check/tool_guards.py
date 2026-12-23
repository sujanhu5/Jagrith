"""Writes moneypath_tools.py: the checks that a fix puts in front of the tools of an AI agent.

A tool has no request and no headers, so the approval always comes from the approval desk. The AI cannot
give it, forge it or change the payment afterwards.
"""
from __future__ import annotations

from . import guards_file

FILE = "moneypath_tools.py"
LIMIT, APPROVAL = "moneypath_amount_limit_tool", "moneypath_approval_tool"

HEAD = '''"""Checks added by MoneyPath in front of the tools that an AI agent can call.

Text that a stranger wrote can talk an AI into almost anything, so these checks do not depend on the AI.
{settings}"""
import base64
import hashlib
import hmac
import inspect
import json
import os
import sqlite3
import time
import urllib.request
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
from uuid import UUID

try:  # newer MCP servers pass on the reason of this error only, and hide all others from the AI
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:
    ToolError = Exception


class PaymentRefused(ToolError):
    """The AI is told this message, and no money moves."""


def _given(shape: inspect.Signature, args: tuple, kwargs: dict) -> dict:
    """Everything the AI sent, by name, with the tool's own defaults filled in."""
    call = shape.bind(*args, **kwargs)
    call.apply_defaults()
    return dict(call.arguments)
'''

LIMIT_HELPERS = '''

LARGEST_AMOUNT = {limit}  # in the same units as the amounts these tools receive


def _number(value: object) -> Decimal:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise PaymentRefused("The amount is missing or is not a number") from None
    if isinstance(value, bool) or not number.is_finite() or number <= 0:
        raise PaymentRefused("The amount must be above zero")
    return number
'''

LIMIT_CODE = '''

def {name}(tool):
    """Refuses more than LARGEST_AMOUNT. Reads {where}."""
    shape = inspect.signature(tool)

    @wraps(tool)
    {a}def checked(*args, **kwargs):
        amount = _number(_given(shape, args, kwargs).get("{key}"))
        if amount > LARGEST_AMOUNT:
            raise PaymentRefused("The amount is above the limit")
        return {w}tool(*args, **kwargs)
    return checked
'''

APPROVAL_HELPERS = '''

def _key(name: str) -> bytes:
    value = os.environ.get(name, "")
    if len(value) < 32:
        raise PaymentRefused(f"{name} is not set, so this payment is refused")
    return value.encode()


def _plain(value: object) -> object:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, (Decimal, UUID, date)):
        return str(value)
    if type(value).__name__ == "Context":  # the agent library passes this in, not the AI
        return "context"
    raise PaymentRefused("This payment holds something that a person could not read")


def _sign(method: str, address: str, body: bytes, number: str, expires: str) -> str:
    exact = "\\n".join([method, address, hashlib.sha256(body).hexdigest(), number, expires])
    return hmac.new(_key("MONEYPATH_APPROVAL_KEY"), exact.encode(), hashlib.sha256).hexdigest()
'''

CHECK = '''

def _approve(address: str, body: bytes) -> None:
    """Refuses unless the desk signed a yes for exactly this tool and these values, recent and unused."""
    if not os.environ.get("MONEYPATH_DESK"):
        raise PaymentRefused("The approval desk is not connected, so this payment is refused")
    given = _ask_desk("TOOL", address, body)
    if given.count(".") != 2:
        raise PaymentRefused("This payment has not been approved")
    number, expires, signature = given.split(".")
    wanted = _sign("TOOL", address, body, number, expires)
    if not hmac.compare_digest(signature.encode(), wanted.encode()):
        raise PaymentRefused("This approval is not for this payment")
    if not expires.isdigit() or int(expires) < time.time():
        raise PaymentRefused("This approval has expired")
    _use_once(number)
'''

APPROVAL_CODE = '''

def {name}(tool):
    """Refuses unless the approval desk says yes to this exact payment. Unusual ones wait there for a person."""
    shape, address = inspect.signature(tool), tool.__name__

    @wraps(tool)
    {a}def checked(*args, **kwargs):
        body = json.dumps(_given(shape, args, kwargs), sort_keys=True, default=_plain).encode()
        {call}
        return {w}tool(*args, **kwargs)
    return checked
'''


def _between(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def names(approval: bool, is_async: bool) -> str:
    return (APPROVAL if approval else LIMIT) + ("_async" if is_async else "")


def write(approvals: set[bool], limits: dict[str, tuple[str, bool]], largest: int) -> str:
    """approvals: which kinds are needed, True for async tools. limits: {name: (argument with the amount, is it async)}"""
    settings = ('''
Connect the approval desk in MoneyPath, which gives you these values. Until then every payment is refused:
  MONEYPATH_DESK=127.0.0.1:8787, MONEYPATH_DESK_APP=..., MONEYPATH_APPROVAL_KEY=...
''' if approvals else "")
    out = HEAD.format(settings=settings)
    if limits:
        out += LIMIT_HELPERS.format(limit=largest)
        for name, (key, is_async) in sorted(limits.items()):
            out += LIMIT_CODE.format(name=name, key=key, where=key, a="async " if is_async else "", w="await " if is_async else "")
    if approvals:
        # The same words that a web app gets, so that there is one way to sign, and one way to ask the desk.
        shared = _between(guards_file.APPROVAL_CODE, "\n\ndef _use_once", "\n\nasync def moneypath_approval")
        for code in ("409", "503", "403"):
            shared = shared.replace(f"raise HTTPException({code}, ", "raise PaymentRefused(")
        out += APPROVAL_HELPERS + shared.rstrip("\n") + "\n" + CHECK
        for is_async in sorted(approvals):
            call = "_approve(address, body)"
            if is_async:
                out = out.replace("import base64\n", "import asyncio\nimport base64\n", 1)
                call = "await asyncio.to_thread(_approve, address, body)"
            out += APPROVAL_CODE.format(name=names(True, is_async), a="async " if is_async else "", w="await " if is_async else "", call=call)
    else:
        for line in ("base64", "hashlib", "hmac", "json", "os", "sqlite3", "time", "urllib.request"):
            out = out.replace(f"import {line}\n", "", 1)
        out = out.replace("from datetime import date\n", "", 1).replace("from uuid import UUID\n", "", 1)
    if not limits:
        out = out.replace("from decimal import Decimal, InvalidOperation\n", "from decimal import Decimal\n", 1)
    return out
