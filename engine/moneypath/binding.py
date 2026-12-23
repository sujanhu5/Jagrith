"""Approval binding: was the thing that got checked the same thing that gets paid?

A check can run, refuse properly, and still protect nothing, because it was asked about another
payout. To notice that, every value is given a name that says where in the request it came from,
such as `body.recipient`. The names given to a guard are then compared with the names that are paid.

  tied        both names are known and equal
  mismatched  both are known and different: the guard was asked about something else
  loose       nothing links them, or MoneyPath cannot tell
"""
from __future__ import annotations

import ast
import re

from . import flask
from .pycode import External, Func, Instance

TIED, LOOSE, MISMATCHED = "tied", "loose", "mismatched"
WHO = re.compile(r"recipient|payee|beneficiary|vpa|iban|account_(no|number|id)$|^(to|to_account|destination)$", re.I)
_SAME = {"model_dump", "dict", "model_copy", "copy", "strip", "lower", "upper", "casefold"}
_PLAIN = {"str", "int", "float", "bool", "Decimal", "bytes", "UUID", "date", "datetime"}

Pairs = tuple[tuple[str, str | None], ...]


def term(node: ast.expr | None, frame) -> str | None:
    """Where a value came from, or None when that cannot be said."""
    if isinstance(node, ast.Constant):
        return f"={node.value!r}"
    if isinstance(node, ast.Name):
        if node.id not in frame.terms and flask.source_of(node, frame.scope) == "request":
            return "request"
        return frame.terms.get(node.id)
    if isinstance(node, ast.Await):
        return term(node.value, frame)
    if isinstance(node, ast.Attribute):
        return _inside(term(node.value, frame), node.attr)
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return _inside(term(node.value, frame), str(node.slice.value))
    if isinstance(node, ast.Call):
        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        if isinstance(node.func, ast.Attribute):
            if name == "get" and node.args and isinstance(node.args[0], ast.Constant):
                return _inside(term(node.func.value, frame), str(node.args[0].value))
            if name in _SAME:
                return term(node.func.value, frame)
            if name == "get_json":  # request.get_json() and request.json are the same body
                return _inside(term(node.func.value, frame), "json")
        elif name in ("int", "str", "dict", "Decimal", "jsonable_encoder") and len(node.args) == 1:
            return term(node.args[0], frame)
    return None


def _inside(base: str | None, name: str) -> str | None:
    return f"{base}.{name}" if base and not base.startswith("=") else None


def arguments(func: Func, call: ast.Call | None, frame) -> Pairs:
    """(parameter name, where its value came from) for one call of a guard or payout function."""
    names = [a.arg for a in func.node.args.posonlyargs + func.node.args.args]
    if names and names[0] in ("self", "cls"):
        names = names[1:]
    names += [a.arg for a in func.node.args.kwonlyargs]
    if call is None or frame is None:
        return ()
    given = dict(zip(names, call.args)) | {k.arg: k.value for k in call.keywords if k.arg}
    # A parameter the function never looks at proves nothing.
    read = {n.id for n in ast.walk(func.node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    return tuple((name, term(value, frame)) for name, value in given.items() if name in read)


def model_fields(annotation: ast.expr | None, scope) -> tuple[str, ...]:
    """Field names of a request model such as `body: PayoutRequest`."""
    found = scope.eval(annotation) if isinstance(annotation, (ast.Name, ast.Attribute)) else None
    if not isinstance(found, Instance):
        return ()
    return tuple(s.target.id for s in found.cls.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name))


class Paid:
    """The values that leave: arguments of the payout function, or the body of a call to it."""

    def __init__(self) -> None:
        self.fields: dict[str, str | None] = {}
        self.wholes: list[tuple[str, tuple[str, ...]]] = []

    def add_object(self, node: ast.expr | None, frame) -> None:
        for _ in range(5):
            if isinstance(node, ast.Name) and isinstance(frame.aliases.get(node.id), (ast.Dict, ast.Call)):
                node = frame.aliases[node.id]
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if key is None:
                    self.add_object(value, frame)
                elif isinstance(key, ast.Constant):
                    self.fields[str(key.value)] = term(value, frame)
            return
        if isinstance(node, ast.Call) and isinstance(frame.scope.eval(node.func), (Instance, External)) \
                and not node.args and node.keywords and isinstance(node.func, ast.Name):
            for k in node.keywords:  # Payout(recipient=..., amount=...)
                if k.arg:
                    self.fields[k.arg] = term(k.value, frame)
            return
        base = term(node, frame)
        if base and not base.startswith("="):
            self.wholes.append((base, frame.models.get(base, ())))

    def add_call(self, func: Func, call: ast.Call, frame) -> None:
        names = [a.arg for a in func.node.args.posonlyargs + func.node.args.args if a.arg not in ("self", "cls")]
        given = dict(zip(names, call.args)) | {k.arg: k.value for k in call.keywords if k.arg}
        opened = {n.value.id for n in ast.walk(func.node)
                  if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.value, ast.Name)}
        for name, value in given.items():
            if name in opened:
                self.add_object(value, frame)
            else:
                self.fields[name] = term(value, frame)

    def names(self) -> list[str]:
        return sorted({*self.fields, *(f for _, fields in self.wholes for f in fields)})

    def get(self, name: str) -> str | None:
        if name in self.fields:
            return self.fields[name]
        if "amount" in name.lower():
            alike = [v for k, v in self.fields.items() if "amount" in k.lower()]
            if alike:
                return alike[0] if len(alike) == 1 else None
            for base, fields in self.wholes:
                alike = [f for f in fields if "amount" in f.lower()]
                if fields and len(alike) != 1:
                    return f"{base}.{name}" if name in fields else None
                if alike:
                    return f"{base}.{alike[0]}"
        for base, fields in self.wholes:
            if not fields or name in fields:
                return f"{base}.{name}"
        return None

    def important(self) -> list[str]:
        """Who is paid and how much: the two things an approval must be about."""
        return [n for n in self.names() if "amount" in n.lower() or WHO.search(n)]


def compare(guard: Pairs, paid: Paid) -> dict[str, str]:
    """{field: tied | loose | mismatched} for one use of a guard."""
    out: dict[str, str] = {}
    for name, checked in guard:
        sent = paid.get(name)
        # The guard may take the whole request: require_approval(body)
        whole = next((base for base, _ in paid.wholes if base == checked), None)
        if whole:
            out.update(dict.fromkeys(paid.important(), TIED))
        elif checked is None or sent is None:
            out.setdefault(name, LOOSE)
        else:
            out[name] = TIED if checked == sent else MISMATCHED
    for name in paid.important():
        alike = [v for k, v in out.items() if k == name or ("amount" in k.lower() and "amount" in name.lower())]
        out.setdefault(name, alike[0] if alike else LOOSE)
    return out
