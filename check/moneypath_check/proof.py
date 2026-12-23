"""Writes tests/test_moneypath.py: a proof of every open address, for people to run on their own code.

Jagrith never runs somebody's code, so it cannot show that a hole is real. This file can. Each test
sends the attack, and then the same request done properly. It fails if the attack reaches the money.
It passes only if the attack is stopped and the proper request gets through. If neither gets through,
the test says that it cannot tell, because a crash must not look like protection.
"""
from __future__ import annotations

import ast
import json
import re

from moneypath import agents, builder, flask, policy
from moneypath.model import AMOUNT_LIMIT, APPROVAL, AUTHENTICATION
from moneypath.project import Project
from moneypath.pycode import Code, Scope

from .discover import AMOUNT
from .repair import _amount, _flask_amount, _route_call, is_flask

FILE = "tests/test_moneypath.py"
MARK = "written by Jagrith"
MARKS = (MARK, "written by MoneyPath")  # the earlier name of this product

TEMPLATE = '''"""Proof for the open addresses that Jagrith found, {mark}.

Run it from this folder, on a copy or a development computer, never where production settings are in use:

    python -m pytest tests/test_moneypath.py

Failed   the attack reached the function that moves money. The hole is real.
Passed   the attack was stopped, and the same request done properly got through.
Skipped  neither got through, so the test cannot tell. It says why.

No money can move: the payout functions are replaced before anything is sent, settings point to
nowhere, and connections to other computers are refused.
"""
import builtins
import importlib
import inspect
import os
import re
import socket
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOWHERE = "127.0.0.1:1"
SETTINGS = {settings}
APPS = {apps}  # (module, name) of every FastAPI app here
PAYOUTS = {payouts}  # (module, name) of the functions that move money
LOGINS = {logins}
LIMIT = {limit}
AMOUNT = {words}  # how a field with an amount is called
DOORS = {doors}

for name, value in SETTINGS.items():  # before the app is imported, and stronger than a .env file
    os.environ[name] = value
for name in [n for n in os.environ if n.startswith("MONEYPATH_")]:
    del os.environ[name]
os.environ["MONEYPATH_LOGIN_TOKEN"] = os.environ["MONEYPATH_APPROVAL_KEY"] = "test-only-" * 4

reached: list[str] = []
_connect, _lookup = socket.socket.connect, socket.getaddrinfo


def _local(host: object) -> bool:
    return str(host) in ("127.0.0.1", "::1", "localhost", "None", "")


def _no_connect(self, address):
    if isinstance(address, tuple) and not _local(address[0]):
        reached.append(f"host {{address[0]}}")
        raise OSError("This test does not connect to other computers")
    return _connect(self, address)


def _no_lookup(host, *args, **kwargs):
    host = host.decode() if isinstance(host, bytes) else host
    if not _local(host):
        reached.append(f"host {{host}}")
        raise OSError("This test does not connect to other computers")
    return _lookup(host, *args, **kwargs)


def _note(name):
    reached.append(name)
    raise RuntimeError("Stopped by the Jagrith test, before money moved")


def _code_like(function, line):
    """Code that can take the place of a function's own, with `line` as all that it does.

    The function stays the same object, so it does not matter who imported it, or that it answers an address itself.
    """
    free = function.__code__.co_freevars  # Python only accepts code with the same outer names
    kind = "async def" if inspect.iscoroutinefunction(function) else "def"
    source = (f"def outer({{', '.join(free)}}):\\n    {{kind}} inner(*args, **kwargs):\\n        ({{' '.join(n + ',' for n in free)}})\\n"
              f"        {{line}}\\n    return inner\\n")
    space = {{}}
    exec(source, space)  # noqa: S102 - the text above, and nothing from the app
    return space["outer"](*[None] * len(free)).__code__


def _find(module, name):
    found = importlib.import_module(module)
    for part in name.removesuffix("()").split("."):
        found = getattr(found, part)
    return found() if name.endswith("()") else found


@pytest.fixture(scope="module")
def apps():
    patch = pytest.MonkeyPatch()
    patch.setattr(socket.socket, "connect", _no_connect)
    patch.setattr(socket, "getaddrinfo", _no_lookup)
    patch.setattr(builtins, "moneypath_note", _note, raising=False)
    loaded, problems = [], []
    try:
        for module, name in APPS:
            try:
                loaded.append(_find(module, name))
            except Exception as error:  # noqa: BLE001 - any reason is a reason to tell
                problems.append(f"The app in {{module}} cannot be imported here: {{type(error).__name__}}: {{error}}")
        if not loaded:
            pytest.skip("; ".join(problems))
        for module, name in PAYOUTS:
            try:
                found = _find(module, name)
            except Exception:  # noqa: BLE001 - this app does not use that file
                continue
            function = inspect.unwrap(getattr(found, "__func__", found))  # not the decorators around it
            patch.setattr(function, "__code__", _code_like(function, f"__import__('builtins').moneypath_note({{name!r}})"))
        yield loaded
    finally:
        patch.undo()


{framework}def _judge(apps, door, check, what, **attack):
    app = next((a for a in apps if _knows(a, door)), None)
    if app is None:
        pytest.skip(f"{{door['method']}} {{door['path']}} is not in the running app's own list of addresses")
    fine = {{"login": True, "approval": True, "amount": 1}}
    got_in, status = _send(app, door, **{{**fine, **attack}})
    if got_in and check in door["own_checks"]:
        pytest.skip(f"{{door['method']}} {{door['path']}} moves the money itself, and may refuse inside. This test cannot see that. Please read it.")
    if got_in:
        pytest.fail(f"{{door['method']}} {{door['path']}} reached {{' and '.join(dict.fromkeys(reached))}} {{what}}.", pytrace=False)
    proper, answer = _send(app, door, **fine)
    if not proper:
        pytest.skip(f"The attack was stopped ({{status}}), but so was a proper request ({{answer}}). This test cannot tell.")


def _doors(check):
    return [pytest.param(d, id=f"{{d['method']}} {{d['path']}}") for d in DOORS if check in d["missing"]]

'''

FASTAPI = '''class Anything:
    """Stands in for a database or a user: it has every field, can be awaited, and holds plenty of money."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Anything()

    def __call__(self, *args, **kwargs):
        return Anything()

    def __await__(self):
        yield from ()
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def __exit__(self, *args):
        return False

    async def __anext__(self):
        raise StopAsyncIteration

    def __bool__(self):
        return True

    def __float__(self):
        return 1e15

    def __int__(self):
        return 10**15

    def __iter__(self):
        return iter(())

    def __setitem__(self, key, value):
        pass

    __enter__ = __aiter__ = lambda self: self
    __gt__ = __ge__ = __contains__ = lambda self, other: True
    __lt__ = __le__ = lambda self, other: False
    __getitem__ = __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __truediv__ = lambda self, other: Anything()


def _own_functions():
    """Every function in this project's loaded files."""
    for module in list(sys.modules.values()):
        if str(getattr(module, "__file__", None) or "").startswith(str(ROOT)) and module.__name__ != __name__:
            yield from (v for v in list(vars(module).values()) if inspect.isfunction(v))


def _knows(app, door):
    return door["method"].lower() in app.openapi()["paths"].get(door["path"], {{}})


def _value(schema, spec, name="", depth=0):
    """An example that fits the app's own description of a value."""
    while "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    for key in ("const", "default"):
        if schema.get(key) is not None:
            return schema[key]
    if schema.get("examples"):
        return schema["examples"][0]
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("anyOf", "oneOf", "allOf"):
        if schema.get(key):
            return _value(next((s for s in schema[key] if s.get("type") != "null"), schema[key][0]), spec, name, depth)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        needed = schema.get("required", []) if depth < 5 else []
        return {{k: _value(v, spec, k, depth + 1) for k, v in schema.get("properties", {{}}).items() if k in needed}}
    if kind == "array":
        return [_value(schema.get("items", {{}}), spec, name, depth + 1)] * max(1, schema.get("minItems", 0)) if depth < 5 else []
    if kind in ("integer", "number"):
        least = max(schema.get("minimum", 1), schema.get("exclusiveMinimum", 0) + 1)
        return int(least) if kind == "integer" else least
    if kind == "boolean":
        return True
    known = {{"uuid": str(uuid.UUID(int=5, version=4)), "email": "test@example.com", "date": "2030-01-01", "date-time": "2030-01-01T00:00:00Z"}}
    if schema.get("format") in known:
        return known[schema["format"]]
    return "test".ljust(schema.get("minLength", 0), "x")[: schema.get("maxLength", 200)] if kind == "string" else 1 if re.search(AMOUNT, name, re.I) else "test"


def _send(app, door, login, approval, amount):
    """Send one request to this address. Returns (did it reach the money, status)."""
    from fastapi.testclient import TestClient
    app.dependency_overrides = {{}}
    for call in _own_functions():
        name = call.__name__
        if name in LOGINS or name == "moneypath_login":
            text = inspect.signature(call).return_annotation in (str, "str")
            stand_in = "test" if text else Anything()
            if login:
                app.dependency_overrides[call] = lambda stand_in=stand_in: stand_in
        elif name == "moneypath_approval":
            if approval:
                app.dependency_overrides[call] = lambda: None
        elif inspect.isgeneratorfunction(call) or inspect.isasyncgenfunction(call):
            app.dependency_overrides[call] = lambda: Anything()  # such as a database connection
    spec = app.openapi()
    about = spec["paths"][door["path"]][door["method"].lower()]
    path, query, headers = door["path"], {{}}, {{}}
    for one in about.get("parameters", []):
        value = _value(one.get("schema", {{}}), spec, one["name"])
        value = amount if one["name"] == door["amount_at"] else value
        if one["in"] == "path":
            path = path.replace("{{" + one["name"] + "}}", str(value))
        elif one["in"] == "query" and (one.get("required") or one["name"] == door["amount_at"]):
            query[one["name"]] = value
        elif one["in"] == "header" and one.get("required"):
            headers[one["name"]] = str(value)
    body = None
    for kind, content in about.get("requestBody", {{}}).get("content", {{}}).items():
        if kind == "application/json":
            body = _value(content["schema"], spec)
    if door["keys"] and (body is None or isinstance(body, dict)):  # a plain dict says nothing about its fields
        body = {{**{{k: 1 if re.search(AMOUNT, k, re.I) else "test" for k in door["keys"]}}, **(body or {{}})}}
    if door["amount_in"] and isinstance(body, dict):
        inner = body
        for key in door["amount_in"][:-1]:
            inner = inner.setdefault(key, {{}})
        inner[door["amount_in"][-1]] = amount
    reached.clear()
    client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
    reply = client.request(door["method"], path, params=query, headers=headers, json=body)
    app.dependency_overrides = {{}}
    return any(name in door["money"] for name in reached), f"{{reply.status_code}} {{reply.text[:200]}}"


'''
FLASK = '''SESSION = {session}  # what this project keeps in the session after a login


def _shape(rule):
    return re.sub(r"<(?:[^<>:]+:)?([^<>]+)>", r"{{\\1}}", rule)


def _rule(app, door):
    return next((r for r in app.url_map.iter_rules() if _shape(r.rule) == door["path"] and door["method"] in r.methods), None)


def _knows(app, door):
    return _rule(app, door) is not None


def _inside(code):
    """This code and all code written inside it."""
    yield code
    for one in code.co_consts:
        if inspect.iscode(one):
            yield from _inside(one)


def _made_by(names):
    """The code of every function that a decorator with one of these names puts around another."""
    out = set()
    for module in list(sys.modules.values()):
        if str(getattr(module, "__file__", None) or "").startswith(str(ROOT)) and module.__name__ != __name__:
            for name in names:
                if inspect.isfunction(found := vars(module).get(name)):
                    out |= set(_inside(found.__code__)) - {{found.__code__}}
    return out


def _example(name, converter):
    kind = type(converter).__name__
    return {{"IntegerConverter": 1, "FloatConverter": 1.5, "UUIDConverter": uuid.UUID(int=5, version=4)}}.get(kind, "1")


def _send(app, door, login, approval, amount):
    """Send one request to this address. Returns (did it reach the money, status)."""
    rule, patch = _rule(app, door), pytest.MonkeyPatch()
    app.secret_key = app.secret_key or "test-only"
    skip = _made_by([*(LOGINS + ["moneypath_login"] if login else []), *(["moneypath_approval"] if approval else [])])
    try:
        layer, number = app.view_functions[rule.endpoint], 0
        steps = {{}}
        patch.setattr(builtins, "moneypath_steps", steps, raising=False)
        while inspect.isfunction(layer) and hasattr(layer, "__wrapped__"):  # step past the layers that are not tested now
            if layer.__code__ in skip:
                number += 1
                steps[number] = layer.__wrapped__
                patch.setattr(layer, "__code__", _code_like(layer, f"return __import__('builtins').moneypath_steps[{{number}}](*args, **kwargs)"))
            layer = layer.__wrapped__
        values = {{n: amount if n == door["amount_at"] else _example(n, rule._converters.get(n)) for n in rule.arguments}}
        path = app.url_map.bind("localhost").build(rule.endpoint, values, method=door["method"])
        sent = {{kind: {{k: amount if k == door["amount_key"] else "1" for k in keys}} for kind, keys in door["sends"].items()}}
        client = app.test_client()
        if login and SESSION:
            with client.session_transaction() as session:
                session.update(dict.fromkeys(SESSION, 1))
        reached.clear()
        app.config["PROPAGATE_EXCEPTIONS"] = False
        reply = client.open(path, method=door["method"], query_string=sent.get("args"), json=sent.get("json"), data=sent.get("form"))
        return any(name in door["money"] for name in reached), f"{{reply.status_code}} {{reply.get_data(as_text=True)[:200]}}"
    finally:
        patch.undo()


'''
TESTS = {
    "login": '''

@pytest.mark.parametrize("door", _doors("login"))
def test_money_does_not_move_without_a_login(apps, door):
    _judge(apps, door, "login", "without a login", login=False)
''',
    "limit": '''

@pytest.mark.parametrize("door", _doors("limit"))
def test_money_does_not_move_above_the_limit(apps, door):
    _judge(apps, door, "limit", "with an amount above the limit", amount=LIMIT + 1)
''',
    "approval": '''

@pytest.mark.parametrize("door", _doors("approval"))
def test_money_does_not_move_without_an_approval(apps, door):
    _judge(apps, door, "approval", "without an approval", approval=False)
'''}
PORTS = '''

@pytest.mark.parametrize("file,service", {ports})
def test_a_service_that_only_others_call_is_not_public(file, service):
    """Other services call it, so a login there would break them. Its ports must be open on this computer only."""
    lines = (Path(__file__).resolve().parents[{up}] / file).read_text("utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().split("#")[0].strip() == f"{{service}}:")
    deep = len(lines[start]) - len(lines[start].lstrip())
    block = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= deep:
            break
        block.append(line.split(" #")[0].strip())
    ports, inside = [], False
    for line in block:
        if line.startswith("ports:"):
            inside, ports = True, ports + [p.strip(" []").strip("'").strip('"') for p in line[6:].split(",") if p.strip(" []")]
        elif inside and line.startswith("-"):
            ports.append(line[1:].strip().strip("'").strip('"'))
        elif line:
            inside = False
    public = [p for p in ports if not p.startswith(("127.0.0.1:", "localhost:"))]
    assert not public, f"{{service}} is open to every network on port {{public[0]}}"
'''


def _settings(code: Code) -> dict[str, str]:
    """Settings that the app reads, with values that lead nowhere."""
    names: dict[str, str] = {}

    def add(name: str, kind: str = "", has_default: bool = False) -> None:
        upper = name.upper()
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or upper in ("PATH", "HOME", "PYTHONPATH", "TEMP", "TMP", "USERPROFILE", "SYSTEMROOT"):
            return
        # Anything that could lead to a real system is always replaced.
        if re.search(r"(DATABASE|DB|POSTGRES\w*|SQL\w*|PG)_?(UR[LI]|DSN)$|^DSN$", upper):
            value = "postgresql://test:test@127.0.0.1:1/test"
        elif re.search(r"REDIS\w*UR[LI]$", upper):
            value = "redis://127.0.0.1:1/0"
        elif upper.endswith("HOST"):
            value = "127.0.0.1"
        elif upper.endswith("PORT"):
            value = "1"
        elif re.search(r"UR[LI]$", upper):
            return  # another service: connections are refused anyway, and the name shows where the request was going
        elif kind in ("", "str", "SecretStr", "bytes") and re.search(r"(KEY|SECRET|TOKEN|PASS|PASSWORD|PASSWD|PWD|PIN|CREDENTIALS?)(_\w*)?$", upper) \
                and not re.search(r"EXPIRE|MINUTES|SECONDS|HOURS|DAYS|TTL|LENGTH|SIZE|ALGORITHM|NAME|HEADER", upper):
            value = "test-only-" * 4
        elif has_default:
            return  # the project's own value lets an honest request through
        elif kind == "int" or re.search(r"EXPIRE|MINUTES|SECONDS|HOURS|DAYS|TTL|LENGTH|SIZE|LIMIT|MAX|COUNT", upper):
            value = "30"
        else:
            value = "true" if kind == "bool" else "HS256" if "ALGORITHM" in upper else "test"
        names[name] = value

    for module in code.modules.values():
        for node in module.nodes:
            if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str) \
                    and ast.unparse(node.func).endswith(("getenv", "environ.get")):
                add(node.args[0].value, has_default=len(node.args) + len(node.keywords) > 1)
            elif isinstance(node, ast.Subscript) and ast.unparse(node.value).endswith("environ") and isinstance(node.slice, ast.Constant):
                add(str(node.slice.value))
            elif isinstance(node, ast.ClassDef) and any(ast.unparse(b).endswith("BaseSettings") for b in node.bases):
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        add(item.target.id, ast.unparse(item.annotation).split(" ")[0], item.value is not None)
    return dict(sorted(names.items()))


def _definitions(code: Code, names: set[str]) -> list[tuple[str, str]]:
    out = []
    for dotted, module in code.modules.items():
        for node in module.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
                out.append((dotted, node.name))
            elif isinstance(node, ast.ClassDef):
                out += [(dotted, f"{node.name}.{n.name}") for n in node.body
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and {n.name, f"{node.name}.{n.name}"} & names]
    return sorted(out)


def _own_checks(func: ast.AST) -> list[str]:
    """What an address that moves the money itself may check inside. The recorder replaces those lines, so they go unseen."""
    out = set()
    for node in ast.walk(func):
        if isinstance(node, (ast.If, ast.IfExp, ast.Assert)):
            test = ast.unparse(node.test)
            out |= {kind for kind, words in (("login", r"session|user|token|auth|login|cookie|header|\bpin\b|password|role|key"),
                                             ("limit", AMOUNT.pattern), ("approval", r"approv|permit|confirm")) if re.search(words, test, re.I)}
    return sorted(out)


def _sends(func: ast.AST | None) -> dict[str, list[str]]:
    """{json | form | args: fields} that a Flask function takes from the request."""
    if func is None:
        return {}
    kinds, holders = {"json": "json", "get_json": "json", "form": "form", "values": "form", "args": "args"}, {}

    def kind_of(node: ast.expr) -> str:
        node = node.values[0] if isinstance(node, ast.BoolOp) else node
        node = node.func if isinstance(node, ast.Call) else node
        if isinstance(node, ast.Name):
            return holders.get(node.id, "")
        return kinds.get(node.attr, "") if isinstance(node, ast.Attribute) and ast.unparse(node.value).endswith("request") else ""

    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and (kind := kind_of(node.value)):
            holders[node.targets[0].id] = kind
    out: dict[str, set[str]] = {k: set() for k in holders.values()}
    for node in ast.walk(func):
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            base, key = node.value, node.slice.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop") and node.args \
                and isinstance(node.args[0], ast.Constant):
            base, key = node.func.value, node.args[0].value
        else:
            continue
        if kind := kind_of(base):
            out.setdefault(kind, set()).add(str(key))
    if "json" in out:
        out.pop("form", None)  # one request has one body
    return {k: sorted(v) for k, v in out.items()}


def _session_keys(code: Code) -> list[str]:
    found = set()
    for module in code.modules.values():
        scope = Scope(code, module)
        for node in module.nodes:
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and flask.source_of(node.value, scope) == "session":
                found.add(str(node.slice.value))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
                    and isinstance(node.args[0], ast.Constant) and flask.source_of(node.func.value, scope) == "session":
                found.add(str(node.args[0].value))
            elif isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant) and flask.source_of(node.comparators[0], scope) == "session":
                found.add(str(node.left.value))
    return sorted(k for k in found if flask._LOGIN_KEY.search(k))


def _apps(code: Code) -> list[list[str]]:
    """[module, name], or [module, "create_app()"] when a function makes the app and needs nothing for it."""
    def is_app(node: ast.AST | None) -> bool:
        return isinstance(node, ast.Call) and ast.unparse(node.func).rsplit(".", 1)[-1] in ("FastAPI", "Flask")
    found, made = [], []
    for dotted, module in code.modules.items():
        found += [[dotted, name] for name, value in module.constants.items() if is_app(value)]
        for func in [n for n in module.tree.body if isinstance(n, ast.FunctionDef)]:
            names = {t.id for n in ast.walk(func) if isinstance(n, ast.Assign) and is_app(n.value) for t in n.targets if isinstance(t, ast.Name)}
            needed = len(func.args.args) - len(func.args.defaults) + len([d for d in func.args.kw_defaults if d is None])
            if names and needed == 0 and any(isinstance(n, ast.Return) and isinstance(n.value, ast.Name) and n.value.id in names for n in ast.walk(func)):
                made.append([dotted, f"{func.name}()"])
    return sorted(found or made)


def _keys(func: ast.AST | None) -> list[str]:
    """Fields that a handler takes from a plain dict body."""
    if func is None:
        return []
    holders = {a.arg for a in [*func.args.args, *func.args.kwonlyargs] if a.annotation is not None
               and re.match(r"(typing\.)?[dD]ict\b", ast.unparse(a.annotation))}
    found = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in holders and isinstance(node.slice, ast.Constant):
            found.add(str(node.slice.value))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
                and isinstance(node.func.value, ast.Name) and node.func.value.id in holders and isinstance(node.args[0], ast.Constant):
            found.add(str(node.args[0].value))
    return sorted(found)


def show(value: object) -> str:
    return ast.unparse(ast.parse(repr(value))) if len(repr(value)) < 90 else re.sub(r"\bnull\b", "None", json.dumps(value, indent=4, ensure_ascii=False))


def write(project: Project, rules: policy.Policy, doors: list[dict], calls: dict[str, list[str]]) -> dict[str, str]:
    """{file: test code}, one file for each app with open addresses. calls: address id -> who calls it."""
    services, _, _ = builder._services(project)
    boxes: dict[str, dict] = {}
    for door in doors:
        if door["status"] == "SAFE" or not door["missing"] or door["address"].startswith(f"{agents.METHOD} "):  # see tool_proof.py
            continue
        service = services[door["services"][0]]
        root = rules.code.get(service.name.removesuffix(" (kubernetes)"), service.code) or "."
        box = boxes.get(root)
        if box is None:
            service.code = root
            box = boxes[root] = {"code": Code(project, service), "doors": [], "pays": set(), "ports": set()}
        code: Code = box["code"]
        module = next((m for m in code.modules.values() if m.file == door["file"]), None)
        spot = _route_call(module, door["line"]) if module else None
        if spot is None:
            continue
        method, path = door["address"].split(" ", 1)
        shown = re.sub(r":\w+\}", "}", path)
        is_f = is_flask(module)
        if box.setdefault("flask", is_f) != is_f:
            continue
        amount = _flask_amount(spot[1], module, path) if is_f else _amount(spot[1], code, module, path)
        at, inside = None, []
        if is_f:
            at = amount[0] if amount and "view_args" in amount[1] else None
        elif amount and amount[1].startswith("request."):
            at = re.search(r'get\("(\w+)"\)$', amount[1])[1]
        elif amount:
            inside = re.findall(r'get\("(\w+)"\)', amount[1])
        missing = [n for g, n in ((AUTHENTICATION, "login"), (AMOUNT_LIMIT, "limit"), (APPROVAL, "approval"))
                   if g in door["missing"] and (g != AMOUNT_LIMIT or amount)]
        if any(calls.get(i) for i in door["ids"]):  # a fix closes this service, and leaves its code open to the others
            missing = [m for m in missing if m == "limit"]
            for name in door["services"]:
                box["ports"] |= {(e.loc.file, name) for e in services[name].exposures if e.loc.file.endswith((".yml", ".yaml"))}
        if not missing:
            continue
        here = {name for _, name in _definitions(code, set(door["pays"]))}
        hosts = sorted({f"host {a}" for i in door["inner"] for a in (services[i["service"]].aliases if i["service"] in services else ())})
        box["pays"] |= set(door["pays"])
        box["doors"].append({"method": method, "path": shown, "missing": missing, "own_checks": _own_checks(spot[1]) if spot[1] is not None and spot[1].name in door["pays"] else [], "money": sorted(here) + hosts,
                             "amount_at": at, **({"amount_key": amount[0] if amount else None, "sends": _sends(spot[1])} if is_f else
                                                {"amount_in": inside, "keys": _keys(spot[1])})})
    out = {}
    for root, box in boxes.items():
        code = box["code"]
        apps = _apps(code)
        prefix = "" if root == "." else root + "/"
        if not (box["doors"] or box["ports"]) or not apps or project.exists(prefix + FILE) and not any(m in project.read(prefix + FILE) for m in MARKS):
            continue

        out[prefix + FILE] = TEMPLATE.format(
            mark=MARK, settings=show(_settings(code)), apps=show(apps),
            payouts=show([list(p) for p in _definitions(code, box["pays"])]),
            logins=show(sorted(n for n, k in rules.guards.items() if k == AUTHENTICATION)), limit=rules.max_amount, words=repr(AMOUNT.pattern), doors=show(box["doors"]),
            framework=FLASK.format(session=show(_session_keys(code))) if box.get("flask") else FASTAPI.format())
        used = {m for d in box["doors"] for m in d["missing"]}
        out[prefix + FILE] += "".join(TESTS[n] for n in ("login", "limit", "approval") if n in used)
        if box["ports"]:
            out[prefix + FILE] += PORTS.format(ports=show([list(p) for p in sorted(box["ports"])]), up=1 + len([x for x in root.split("/") if x not in ("", ".")]))
        ast.parse(out[prefix + FILE])
    return out


def count(text: str) -> int:
    """How many tests a written file holds."""
    doors = ast.literal_eval(re.search(r"(?ms)^DOORS = (.*?)\n\nfor name, value", text)[1])
    ports = re.search(r'parametrize\("file,service", (\[.*?\])\)\n', text, re.S)
    return sum(len(d["missing"]) for d in doors) + (len(ast.literal_eval(ports[1])) if ports else 0)
