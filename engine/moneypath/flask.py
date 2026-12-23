"""What is special about Flask: where a request comes from, and how checks refuse.

FastAPI checks raise an error. Flask checks usually return an answer such as `abort(401)` or
`return jsonify(error=...), 401`, and sit in a decorator or a before_request function. Both are
rewritten here, as syntax trees and only for reading, into a plain function that raises when it
refuses. The same rules then judge both frameworks.
"""
from __future__ import annotations

import ast
import copy
import re

from .pycode import Code, External, Func, Module, Scope

APPS, BLUEPRINTS = ("flask.Flask", "quart.Quart"), ("flask.Blueprint", "quart.Blueprint")
PARAM, OUTSIDE = "param", "outside"
# These libraries refuse callers who are not logged in. Their source is not in the project, but what they do is known.
LIBRARY_LOGINS = {"flask_login.login_required", "flask_login.utils.login_required", "flask_login.fresh_login_required",
                  "flask_jwt_extended.jwt_required", "flask_security.login_required", "flask_security.auth_required"}
_LOGIN_KEY = re.compile(r"user|login|logged|account|auth|admin|uid|email|token|member|customer", re.I)


def _root(node: ast.AST) -> ast.Name | None:
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node if isinstance(node, ast.Name) else None


def source_of(node: ast.expr, scope: Scope) -> str:
    """'request', 'session', 'user', 'g' or '' for an expression that starts at one of Flask's own objects."""
    root = _root(node)
    if root is None or root.id in scope.local and not isinstance(scope.local[root.id], External):
        return ""
    found = scope.local.get(root.id) or scope.module.imports.get(root.id)
    name = found.name if isinstance(found, External) else ".".join(p for p in found if p) if isinstance(found, tuple) else ""
    if name in ("flask", "quart") and isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):  # import flask; flask.request.json
        chain = ast.unparse(node).split(".")
        name = f"flask.{re.split(r'[^A-Za-z_]', chain[1])[0]}" if len(chain) > 1 else name
    return {"flask.request": "request", "quart.request": "request", "flask.session": "session", "quart.session": "session",
            "flask_login.current_user": "user", "flask_login.utils.current_user": "user", "flask_security.current_user": "user",
            "flask.g": "g", "quart.g": "g", "flask_jwt_extended.get_jwt_identity": "user", "flask_jwt_extended.get_jwt": "user",
            "flask_jwt_extended.current_user": "user"}.get(name, "")


def is_login_test(node: ast.expr, scope: Scope) -> bool:
    """`"user_id" in session`, `session.get("user")`, `current_user.is_authenticated`: a login written in place."""
    for part in ast.walk(node):
        if isinstance(part, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
            source = source_of(part, scope)
            if source == "user":
                return True
            if source == "session" and _LOGIN_KEY.search(ast.unparse(node)):
                return True
    return False


_busy: set[str] = set()


def is_abort(node: ast.AST | None, scope: Scope) -> bool:
    """abort(401) raises, so nothing after it runs. The same goes for a helper that always ends that way."""
    if not isinstance(node, ast.Call):
        return False
    found = scope.eval(node.func)
    if isinstance(found, Func) and isinstance(found.node, ast.FunctionDef) and found.id not in _busy:
        body = found.node.body
        if any(not isinstance(s, (ast.Expr, ast.Assign, ast.Raise)) for s in body):
            return False
        _busy.add(found.id)
        try:
            return isinstance(body[-1], ast.Raise) or isinstance(body[-1], ast.Expr) and is_abort(body[-1].value, Scope(scope.code, found.module))
        finally:
            _busy.discard(found.id)
    return isinstance(found, External) and found.name in ("flask.abort", "quart.abort", "werkzeug.exceptions.abort", "flask_restful.abort", "flask_restx.abort")


def path(text: str) -> str:
    """<int:order_id> becomes {order_id}, the form the rest of MoneyPath uses."""
    return re.sub(r"<(?:([^<>:]+):)?([^<>]+)>", lambda m: "{%s%s}" % (m[2], ":path" if m[1] == "path" else ""), text)


def _refuse(near: ast.stmt) -> ast.stmt:
    return ast.copy_location(ast.Raise(None, None), near)


def _mentions(node: ast.AST, name: str) -> bool:
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))


class _Turned(ast.NodeTransformer):
    """Going on to the wrapped function is the normal way out. Every other answer is a refusal."""

    def __init__(self, wrapped: str):
        self.wrapped = wrapped

    def visit_FunctionDef(self, node):  # helpers inside keep their own returns
        return node

    visit_AsyncFunctionDef = visit_Lambda = visit_FunctionDef

    def visit_Return(self, node):
        if node.value is not None and _mentions(node.value, self.wrapped):
            return ast.copy_location(ast.Return(None), node)
        return _refuse(node)

    def _plain(self, node):
        return ast.copy_location(ast.Return(None), node) if _mentions(node, self.wrapped) else node

    visit_Expr = visit_Assign = visit_AnnAssign = _plain


class _Hook(ast.NodeTransformer):
    """before_request: returning nothing lets the request through, returning an answer refuses it."""

    def __init__(self, scope: Scope):
        self.scope = scope

    def visit_FunctionDef(self, node):
        return node

    visit_AsyncFunctionDef = visit_Lambda = visit_FunctionDef

    def visit_Return(self, node):
        value = node.value
        if value is None or isinstance(value, ast.Constant) and value.value is None:
            return node
        if isinstance(value, ast.Call) and isinstance(self.scope.eval(value.func), Func):  # its answer may be nothing
            return [ast.copy_location(ast.Expr(value), node), ast.copy_location(ast.Return(None), node)]
        return _refuse(node)


def _turn(node: ast.FunctionDef | ast.AsyncFunctionDef, change: ast.NodeTransformer, ends: bool) -> ast.AST:
    new = copy.copy(node)
    body = [part for stmt in copy.deepcopy(node.body) for part in _many(change.visit(stmt))]
    new.body = body + ([_refuse(node.body[-1])] if ends else [])
    new.decorator_list = []
    return new


def _many(found: object) -> list[ast.stmt]:
    return found if isinstance(found, list) else [found]


def wrapper(func: Func) -> Func | None:
    """The part of a decorator that runs on each request, as a function that raises when it refuses."""
    # @role_required("admin") has one more layer around the real decorator, so start with the innermost.
    for outer in reversed([n for n in ast.walk(func.node) if isinstance(n, ast.FunctionDef)]):
        names = [a.arg for a in outer.args.args if a.arg not in ("self", "cls")]
        if not names:
            continue
        for inner in outer.body:
            if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef)) and _mentions(ast.Module(inner.body, []), names[0]) \
                    and any(isinstance(s, ast.Return) and s.value is not None and _mentions(s.value, inner.name) for s in outer.body):
                return Func(func.module, _turn(inner, _Turned(names[0]), True), f"{func.id}:on each request", func.owner)
    return None


def hook(func: Func, code: Code) -> Func:
    return Func(func.module, _turn(func.node, _Hook(Scope(code, func.module)), False), f"{func.id}:before each request", func.owner)


def g_values(code: Code, field: str) -> list[tuple[ast.FunctionDef, ast.expr, Module]]:
    """Every place in the project that sets g.<field>."""
    out = []
    for one in code.modules.values():
        for func in [n for n in one.nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            for node in ast.walk(func):
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == field and isinstance(t.value, ast.Name)
                                                        and t.value.id == "g" for t in node.targets):
                    out.append((func, node.value, one))
    return out
