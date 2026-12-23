"""Adds the missing checks to the addresses that can reach money, then proves it with a new scan.

An edit is small on purpose: one `dependencies=[...]` on the route, and one import. The body of
the function is never touched. A check that exists but could not be confirmed is left for a person.
"""
from __future__ import annotations

import ast
import difflib

import re
from collections import Counter
from dataclasses import dataclass, field

from moneypath import agents, builder, flask, policy
from moneypath.guards import GuardReader
from moneypath.model import AMOUNT_LIMIT, APPROVAL, AUTHENTICATION, YES, ToolError
from moneypath.project import Project
from moneypath.pycode import Code, Func, Module, Scope

from . import guards_file, tool_guards
from .discover import AMOUNT

LABEL = {AUTHENTICATION: "login", AMOUNT_LIMIT: "amount limit", APPROVAL: "approval"}
SCALARS = {"int", "float", "Decimal", "str", "condecimal", "PositiveInt", "PositiveFloat"}


@dataclass
class Repair:
    files: dict[str, str] = field(default_factory=dict)  # new text of every edited or added file
    added: dict[str, list[str]] = field(default_factory=dict)  # door: checks added, in plain words
    left: list[dict] = field(default_factory=list)  # {door, check, why}
    notes: list[str] = field(default_factory=list)


@dataclass
class _Edit:
    file: str
    call: ast.expr
    names: list[str]
    above: int = 0  # Flask: put decorators above the function at this line


def _offsets(text: str) -> list[int]:
    starts, total = [0], 0
    for line in text.splitlines(True):
        total += len(line)
        starts.append(total)
    return starts


def _at(text: str, starts: list[int], line: int, col: int) -> int:
    """ast counts columns in UTF-8 bytes, Python strings do not."""
    begin = starts[line - 1]
    return begin + len(text[begin:starts[line]].encode()[:col].decode(errors="ignore"))


def _route_call(module: Module, line: int) -> tuple[ast.Call, ast.AST | None] | None:
    """The @app.post(...) or app.add_api_route(...) written at this line, and the function under it."""
    for node in module.nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for item in node.decorator_list:
                if isinstance(item, ast.Call) and item.lineno == line and item.args + item.keywords:
                    return item, node
    for node in module.nodes:
        if isinstance(node, ast.Call) and node.lineno == line and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("add_api_route", "api_route") and node.args:
            return node, None
    return None


def tool_at(code: Code, module: Module | None, line: int) -> agents.Tool | None:
    """The AI tool that is handed over at this line."""
    return next((t for t in agents.find(code)[0] if module is not None and t.loc.file == module.file and t.loc.line == line), None)


def tool_amount(func: ast.AST) -> str:
    """The one argument of a tool that holds the amount, or ''."""
    args = [a for a in [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs] if AMOUNT.search(a.arg)]
    plain = [a.arg for a in args if a.annotation is None or re.search(r"int|float|Decimal|str", ast.unparse(a.annotation))]
    return plain[0] if len(args) == len(plain) == 1 else ""


def _amount(func: ast.AST | None, code: Code, module: Module, path: str) -> tuple[str, str, str] | None:
    """(function name ending, expression, words) for the amount this address receives, or None."""
    if func is None:
        return None
    scope = Scope(code, module)
    args = [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs]
    defaults = dict(zip([a.arg for a in args if a not in func.args.kwonlyargs][::-1], func.args.defaults[::-1]))
    models, plain, dicts = [], [], []
    for arg in args:
        note = arg.annotation
        if isinstance(note, ast.Subscript) and ast.unparse(note.value).rsplit(".", 1)[-1] == "Annotated" \
                and isinstance(note.slice, ast.Tuple):
            if any("Depends" in ast.unparse(e) for e in note.slice.elts[1:]):
                continue
            note = note.slice.elts[0]
        default = defaults.get(arg.arg)
        if note is None or default is not None and re.search(r"Depends|Security|Header|Cookie|File|Form", ast.unparse(default)):
            continue
        name = ast.unparse(note).split("[")[0].split("|")[0].strip().rsplit(".", 1)[-1]
        if fields := _fields(note, scope):
            models.append((arg.arg, fields))
        elif name in ("dict", "Dict"):
            dicts.append(arg.arg)
        elif name in SCALARS and AMOUNT.search(arg.arg) and not (default is not None and "Body" in ast.unparse(default)):
            plain.append(arg.arg)
    body = [*(m for m, _ in models), *dicts]
    names: list[tuple[str, ...]] = []
    for model, fields in models:
        hits = [f for f in fields if AMOUNT.search(f)]
        names += [((model,) if len(body) > 1 else ()) + (hit,) for hit in hits]
    for holder in dicts:
        keys = {str(k.value) for n in ast.walk(func) for k in (
            [n.slice] if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == holder
            else n.args[:1] if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("get", "pop")
            and isinstance(n.func.value, ast.Name) and n.func.value.id == holder else [])
            if isinstance(k, ast.Constant) and AMOUNT.search(str(k.value))}
        names += [((holder,) if len(body) > 1 else ()) + (key,) for key in sorted(keys)]
    if len(names) + len(plain) != 1:
        return None  # none, or several: a person has to say which one counts
    if plain:
        name = plain[0]
        where = "path_params" if f"{{{name}" in path else "query_params"
        return name, f'request.{where}.get("{name}")', f"{name} from the address"
    keys = names[0]
    source = "(await _body(request))"
    for key in keys[:-1]:
        source = f'({source}.get("{key}") or {{}})'
    return "_".join(keys), f'{source}.get("{keys[-1]}")', f"{'.'.join(keys)} from the request body"


def _fields(note: ast.expr, scope: Scope) -> tuple[str, ...]:
    """Fields of a request model, with the ones it inherits. Aliased fields are left out."""
    from moneypath.pycode import Instance
    found = scope.eval(note) if isinstance(note, (ast.Name, ast.Attribute)) else None
    out: list[str] = []
    for _ in range(6):
        if not isinstance(found, Instance):
            break
        for item in found.cls.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) \
                    and "alias" not in ast.unparse(item):
                out.append(item.target.id)
        found = next((x for b in found.cls.bases if isinstance(
            x := Scope(scope.code, found.module).eval(b), Instance)), None)
    return tuple(dict.fromkeys(out))


def is_flask(module: Module) -> bool:
    return any(source.split(".")[0] in ("flask", "quart") for source, _ in [*module.imports.values(), *module.inner_imports.values()])


def _flask_amount(func: ast.AST | None, module: Module, path: str) -> tuple[str, str, str] | None:
    """Like _amount: where a Flask function takes its amount from. None when there is none, or more than one."""
    if func is None:
        return None
    kinds = {"json": "_json()", "get_json": "_json()", "form": "request.form", "args": "request.args", "values": "request.values"}
    holders: dict[str, str] = {}

    def kind_of(node: ast.expr) -> str:
        if isinstance(node, ast.BoolOp):  # request.get_json() or {}
            return kind_of(node.values[0])
        if isinstance(node, ast.Call):
            node = node.func
        if isinstance(node, ast.Name):
            return holders.get(node.id, "")
        return node.attr if isinstance(node, ast.Attribute) and node.attr in kinds and ast.unparse(node.value).endswith("request") else ""

    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and (kind := kind_of(node.value)):
            holders[node.targets[0].id] = kind
    seen = set()
    for node in ast.walk(func):
        base, key = None, None
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            base, key = node.value, node.slice.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop") and node.args \
                and isinstance(node.args[0], ast.Constant):
            base, key = node.func.value, node.args[0].value
        if base is not None and isinstance(key, str) and AMOUNT.search(key) and (kind := kind_of(base)):
            seen.add(("json" if kind == "get_json" else kind, key))
    seen |= {("view", a) for a in re.findall(r"\{(\w+)", path) if AMOUNT.search(a)}
    if len(seen) != 1:
        return None
    kind, key = seen.pop()
    if kind == "view":
        return key, f'request.view_args.get("{key}")', f"{key} from the address"
    if not re.fullmatch(r"[\w .-]+", key):
        return None
    return key, f'{kinds[kind]}.get("{key}")', f"{key} from the request ({kind})"


def _flask_login(code: Code, rules: policy.Policy) -> list[tuple[str, str]]:
    """[(module, name)] of login decorators that this service uses without arguments, and the engine confirms."""
    used: Counter[tuple[str, str]] = Counter()
    reader = GuardReader(code, rules.max_amount, rules.guards)
    for module in code.modules.values():
        for node in module.nodes:
            for item in getattr(node, "decorator_list", []):
                if not isinstance(item, ast.Name) or re.search(r"admin|staff|employee|superuser|role", item.id):
                    continue
                found = Scope(code, module).eval(item)
                name = getattr(found, "name", "")
                if name in flask.LIBRARY_LOGINS and name.count("."):
                    used[name.rsplit(".", 1)[0], name.rsplit(".", 1)[1]] += 1
                elif isinstance(found, Func) and rules.guards.get(found.name) == AUTHENTICATION and (inner := flask.wrapper(found)) \
                        and reader.confirm(AUTHENTICATION, inner).level == YES:
                    home = next((d for d, m in code.modules.items() if m is found.module), "")
                    used[home, found.name] += 1
    return [key for key, _ in used.most_common()]


def _session_key(code: Code) -> str:
    """What this project looks for in Flask's session to know that somebody is logged in."""
    seen: Counter[str] = Counter()
    for module in code.modules.values():
        for node in module.nodes:
            if isinstance(node, ast.If) and flask.is_login_test(node.test, Scope(code, module)):
                for part in ast.walk(node.test):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str) and flask._LOGIN_KEY.search(part.value) \
                            and re.fullmatch(r"\w+", part.value):
                        seen[part.value] += 1
    return seen.most_common(1)[0][0] if seen else ""


def _reaches(code: Code, start: Module, goal: Module) -> bool:
    """Does importing `start` end up importing `goal`? Then `goal` cannot import `start`."""
    seen, todo = set(), [start]
    while todo:
        module = todo.pop()
        if module is goal:
            return True
        if module.file in seen:
            continue
        seen.add(module.file)
        for source, member in module.imports.values():
            for name in (source, f"{source}.{member}" if member else source):
                if (found := code.modules.get(name)) is not None:
                    todo.append(found)
    return False


def _own_login(code: Code, rules: policy.Policy) -> list[tuple[str, Func]]:
    """Logins this service already uses and that the engine confirms, most used first."""
    used: Counter[str] = Counter()
    for module in code.modules.values():
        for node in module.nodes:
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("Depends", "Security") \
                    and node.args and isinstance(node.args[0], ast.Name):
                used[node.args[0].id] += 1
    reader, out = GuardReader(code, rules.max_amount, rules.guards), []
    for name, times in used.most_common():
        if rules.guards.get(name) != AUTHENTICATION or re.search(r"admin|supervisor|staff|employee|superuser", name):
            continue
        for dotted, module in code.modules.items():
            func = module.functions.get(name)
            if func and reader.confirm(AUTHENTICATION, func).level == YES:
                out.append((dotted, func))
    return out


def _add_import(text: str, line: str, before: int) -> str:
    """After the last import above the route, so that every name it needs exists."""
    from .discover import parse
    tree = parse(text)
    spot = 0
    for node in tree.body if tree else []:
        if node.lineno >= before:
            break
        docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and node is tree.body[0]
        if isinstance(node, (ast.Import, ast.ImportFrom)) or docstring:
            spot = node.end_lineno or node.lineno
    lines = text.splitlines(True)
    if spot and not lines[spot - 1].endswith("\n"):
        lines[spot - 1] += "\n"
    return "".join([*lines[:spot], line + "\n", *lines[spot:]])


def _edit(text: str, edits: list[_Edit]) -> str:
    """Add names to each route's dependencies, from the bottom of the file up."""
    starts = _offsets(text)
    for edit in sorted(edits, key=lambda e: (e.call.lineno, e.call.col_offset), reverse=True):
        if edit.above:
            line = text[starts[edit.above - 1]:starts[edit.above]]
            space = line[:len(line) - len(line.lstrip())]
            text = text[:starts[edit.above - 1]] + "".join(f"{space}@{n}\n" for n in edit.names) + text[starts[edit.above - 1]:]
            continue
        wanted = ", ".join(f"Depends({n})" for n in edit.names)
        existing = next((k.value for k in edit.call.keywords if k.arg == "dependencies"), None)
        if isinstance(existing, (ast.List, ast.Tuple)):
            if existing.elts:
                last = existing.elts[-1]
                spot, new = _at(text, starts, last.end_lineno, last.end_col_offset), f", {wanted}"
            else:
                spot, new = _at(text, starts, existing.end_lineno, existing.end_col_offset) - 1, wanted
        else:
            last = max([*edit.call.args, *(k.value for k in edit.call.keywords)], key=lambda n: (n.end_lineno, n.end_col_offset))
            spot, new = _at(text, starts, last.end_lineno, last.end_col_offset), f", dependencies=[{wanted}]"
        text = text[:spot] + new + text[spot:]
    return text


def _close(project: Project, services, name: str, texts: dict[str, str]) -> bool:
    """Open a service's ports on this computer only. Other services in the project still reach it."""
    lines = {e.loc for e in services[name].exposures}
    if not lines or not all(loc.file.endswith((".yml", ".yaml")) for loc in lines):
        return False
    new = dict(texts)
    for loc in lines:
        rows = new.get(loc.file, project.read(loc.file)).splitlines(True)
        row = re.sub(r"(-\s*[\"']?)(?:0\.0\.0\.0:)?((?:\$\{[^}]*\}|\d+):\d+)", r"\g<1>127.0.0.1:\2", rows[loc.line - 1], count=1)
        if row == rows[loc.line - 1]:
            return False
        rows[loc.line - 1] = row
        new[loc.file] = "".join(rows)
    texts.update(new)
    return True


def _fix_tool(door: dict, tool: agents.Tool | None, prefix: str, project: Project, out: Repair, edits: dict, imports: dict, tools: dict) -> None:
    """Put the checks right above the function, so that they run on every call, whichever library hands it over."""
    name, missing = door["address"], door["missing"]

    def leave(check: str, why: str) -> None:
        out.left.append({"door": name, "check": LABEL[check], "why": why})

    if AUTHENTICATION in missing:
        leave(AUTHENTICATION, "Other computers can call this tool server without a login. Turn on the login of your MCP library, or listen on 127.0.0.1 only.")
        missing = [m for m in missing if m != AUTHENTICATION]
    func = tool.func.node if tool else None
    args = {a.arg for a in [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs]} if func else set()
    if func is None or tool.func.module.file != door["file"] or {"self", "cls"} & args:
        for check in missing:
            leave(check, "This tool is set up in a way Jagrith cannot edit safely.")
        return
    if any(isinstance(d, (ast.Name, ast.Attribute, ast.Call)) and ast.unparse(d).split("(")[0].endswith(".call_tool") for d in func.decorator_list):
        for check in missing:
            leave(check, "One function answers for all tools here, so the check belongs beside the one that pays.")
        return
    if project.exists(prefix + tool_guards.FILE) and not any(o in project.read(prefix + tool_guards.FILE).splitlines()[0] for o in guards_file.OURS):
        raise ToolError(f"{prefix}{tool_guards.FILE} already exists and was not written by Jagrith")
    is_async, names, words = isinstance(func, ast.AsyncFunctionDef), [], []
    box = {"approvals": set(), "limits": {}}
    if AMOUNT_LIMIT in missing:
        if key := tool_amount(func):
            limit = f"{tool_guards.names(False, is_async)}_{key}"
            box["limits"][limit] = (key, is_async)
            names.append(limit)
            words.append(f"amount limit on {key}")
        else:
            leave(AMOUNT_LIMIT, "The tool does not take one clear amount, so a limit belongs inside the function, where the amount is known.")
    if APPROVAL in missing:
        box["approvals"].add(is_async)
        names.append(tool_guards.names(True, is_async))
        words.append("approval of this exact payment at the desk")
    if not names:
        return
    kept = tools.setdefault(prefix, {"approvals": set(), "limits": {}})
    kept["approvals"] |= box["approvals"]
    kept["limits"].update(box["limits"])
    file = tool.func.module.file
    edits.setdefault(file, {}).setdefault(func.lineno, _Edit(file, func, names, func.lineno))
    imports.setdefault(file, set()).add("tools:" + ",".join(names))
    out.added[name] = words


def repair(project: Project, rules: policy.Policy, doors: list[dict], calls: dict[str, list[str]],
           checks: set[str], editable: set[str]) -> Repair:
    """doors: {id, services, address, path, file, line, missing, unconfirmed, inner}. calls: address id -> who calls it.

    An address that other services call gets no login or approval, because that would break those calls.
    Its service is taken off the public internet instead. An amount limit is harmless to callers.
    """
    out = Repair()
    setup: dict[str, str] = {}
    closed: dict[str, bool] = {}
    services, _, _ = builder._services(project)
    codes: dict[str, Code] = {}
    edits: dict[str, dict[int, _Edit]] = {}
    imports: dict[str, set[str]] = {}
    tools: dict[str, dict] = {}  # code folder: what its moneypath_tools.py must hold
    made: dict[str, dict] = {}  # code folder: what its moneypath_guards.py must hold

    def shut(name: str) -> bool:
        if name not in closed:
            files = {e.loc.file for e in services[name].exposures}
            closed[name] = files <= editable and _close(project, services, name, setup)
        return closed[name]

    queue = []
    for door in doors:
        name = door["address"]
        for check in door["unconfirmed"]:
            out.left.append({"door": name, "check": LABEL[check],
                             "why": "A check is there, but Jagrith cannot prove that it works. Please look at it yourself."})
        missing = [c for c in door["missing"] if c in checks]
        callers = sorted({c for i in door["ids"] for c in calls.get(i, [])})
        if callers and {AUTHENTICATION, APPROVAL} & set(missing):
            if all([shut(s) for s in door["services"]]):
                out.added[name] = [f"{s} is taken off the public internet" for s in door["services"]]
            else:
                out.left += [{"door": name, "check": LABEL[c], "why": f"{callers[0]} calls this address, so a new check here would break "
                              "it. Keep this service on a private network, or ask for a key that only your services hold."}
                             for c in missing if c != AMOUNT_LIMIT]
            missing = [c for c in missing if c == AMOUNT_LIMIT]
        queue.append(({**door, "service": door["services"][0], "missing": missing}, True))
        if AMOUNT_LIMIT in door["missing"] and AMOUNT_LIMIT in checks:
            queue += [({**inner, "missing": [AMOUNT_LIMIT]}, False) for inner in door["inner"]]

    asked: set[tuple] = set()
    for door, is_door in queue:
        name, key = door["address"], (door["file"], door["line"], tuple(door["missing"]))
        if not door["missing"] or key in asked:
            continue
        asked.add(key)
        service = services[door["service"]]
        service.code = rules.code.get(door["service"].removesuffix(" (kubernetes)"), service.code)
        root = service.code or "."
        code = codes.get(root) or codes.setdefault(root, Code(project, service))
        module = next((m for m in code.modules.values() if m.file == door["file"]), None)
        if door["address"].startswith(f"{agents.METHOD} "):
            _fix_tool(door, tool_at(code, module, door["line"]), "" if root == "." else root + "/", project, out, edits, imports, tools)
            continue
        spot = _route_call(module, door["line"]) if module else None
        dependencies = next((k.value for k in spot[0].keywords if k.arg == "dependencies"), None) if spot else None
        if spot is None or dependencies is not None and not isinstance(dependencies, (ast.List, ast.Tuple)) \
                or any(k.arg is None for k in spot[0].keywords):
            out.left += [] if not is_door else [{"door": name, "check": LABEL[c], "why": "This address is set up in a way Jagrith cannot edit safely."}
                         for c in door["missing"]]
            continue
        call, func = spot
        prefix = "" if root == "." else root + "/"
        if project.exists(prefix + guards_file.FILE) and (prefix or ".") not in made \
                and not any(o in project.read(prefix + guards_file.FILE) for o in guards_file.OURS):
            raise ToolError(f"{prefix}{guards_file.FILE} already exists and was not written by Jagrith")
        box = made.setdefault(prefix or ".", {"prefix": prefix, "login": False, "approval": False, "limits": {}, "flask": is_flask(module), "session": ""})
        is_f = is_flask(module)
        if is_f != box["flask"]:
            out.left += [{"door": name, "check": LABEL[c], "why": "This folder mixes Flask and FastAPI, so this has to be done by hand."} for c in door["missing"]] if is_door else []
            continue
        names, words = [], []
        if AUTHENTICATION in door["missing"]:
            own = None
            for dotted, plain in _flask_login(code, rules) if is_f else ():
                known = code.lookup(module, plain)
                if known is None and plain not in module.functions and dotted and (
                        dotted not in code.modules or not _reaches(code, code.modules[dotted], module)):
                    imports.setdefault(module.file, set()).add(f"from {dotted} import {plain}")
                    own = plain
                elif isinstance(known, Func) and known.name == plain and code.modules.get(dotted) is known.module \
                        and (known.module is not module or known.node.end_lineno < door["line"]) or getattr(known, "name", "") == f"{dotted}.{plain}":
                    own = plain
                if own:
                    break
            for dotted, login in () if is_f else _own_login(code, rules):
                known = code.lookup(module, login.name)
                if isinstance(known, Func) and known.id == login.id:
                    own = login.name
                elif known is None and login.name not in module.functions and not _reaches(code, login.module, module):
                    imports.setdefault(module.file, set()).add(f"from {dotted} import {login.name}")
                    own = login.name
                if own:
                    break
            if own:
                names.append(own)
                words.append(f"login, using the project's own {own}")
            else:
                box["login"] = True
                box["session"] = _session_key(code) if is_f else ""
                names.append(guards_file.LOGIN)
                words.append("login")
        if AMOUNT_LIMIT in door["missing"]:
            if amount := (_flask_amount(func, module, door["path"]) if is_f else _amount(func, code, module, door["path"])):
                # The name says where the amount comes from, so that two addresses never share the wrong check.
                place = {"request.path": "path_", "request.quer": "query_", "request.form": "form_", "request.args": "query_",
                         "request.valu": "values_", "request.view": "path_"}.get(amount[1][:12], "")
                limit = guards_file.LIMIT if place + amount[0] == "amount" else \
                    f"{guards_file.LIMIT}_{place}{re.sub(r'[^0-9a-zA-Z_]', '_', amount[0])}"
                box["limits"][limit] = amount[1:]
                names.append(limit)
                words.append(f"amount limit on {amount[2].split(' ')[0]}")
            elif is_door:
                out.left.append({"door": name, "check": LABEL[AMOUNT_LIMIT],
                                 "why": "The request does not carry one clear amount, so a limit belongs inside the function, "
                                        "where the amount is known."})
        if APPROVAL in door["missing"]:
            box["approval"] = True
            names.append(guards_file.APPROVAL)
            words.append("signed approval of this exact request")
        if not names:
            continue
        edit = edits.setdefault(module.file, {}).setdefault(call.lineno, _Edit(module.file, call, [], func.lineno if is_f and func is not None else 0))
        edit.names += [n for n in names if n not in edit.names]
        ours = sorted(n for n in names if n.startswith("moneypath_"))
        if ours:
            imports.setdefault(module.file, set()).add("guards:" + ",".join(ours))
        if not is_f and not (isinstance(found := Scope(code, module).name("Depends"), object) and getattr(found, "name", "").endswith(".Depends")):
            imports.setdefault(module.file, set()).add("from fastapi import Depends")
        out.added[name] = [*out.added.get(name, []), *(w for w in words if w not in out.added.get(name, []))]

    for file, wanted in edits.items():
        old = project.read(file)
        first = min(wanted)
        text = _edit(old, list(wanted.values()))
        lines = {i for i in imports.get(file, ()) if not i.startswith("guards:")}
        lines = {f"from {tool_guards.FILE[:-3]} import {', '.join(sorted(n for j in lines if j.startswith('tools:') for n in j[6:].split(',')))}"
                 if i.startswith("tools:") else i for i in lines}
        ours = sorted({n for i in imports.get(file, ()) if i.startswith("guards:") for n in i[7:].split(",")})
        if ours:
            lines.add(f"from {guards_file.FILE[:-3]} import {', '.join(ours)}")
        for line in sorted(lines, reverse=True):
            text = _add_import(text, line, first)
        try:
            ast.parse(text)
        except SyntaxError as error:
            from .discover import parse
            if parse(old) is None or parse(text) is None:
                raise ToolError(f"the fix for {file} would not be valid Python (line {error.lineno}), so nothing was written") from None
        out.files[file] = text
    for box in made.values():
        if box["login"] or box["approval"] or box["limits"]:
            text = guards_file.write_flask(box["login"], box["approval"], box["limits"], rules.max_amount, box["session"]) if box["flask"] \
                else guards_file.write(box["login"], box["approval"], box["limits"], rules.max_amount)
            ast.parse(text)
            out.files[box["prefix"] + guards_file.FILE] = text
    for prefix, box in tools.items():
        text = tool_guards.write(box["approvals"], box["limits"], rules.max_amount)
        ast.parse(text)
        out.files[prefix + tool_guards.FILE] = text
    if any(b["approvals"] for b in tools.values()):
        out.notes.append("The AI's payments are refused until the approval desk is connected. The steps are at the top of moneypath_tools.py.")
    out.files.update(setup)
    if any(closed.values()):
        out.notes.append(f"{', '.join(sorted(n for n, ok in closed.items() if ok))}: open on the same computer only. If people outside "
                         "use it directly, do not apply this part.")
    if any(b["login"] or b["approval"] for b in made.values()):
        out.notes.append("The new checks refuse every payment until their keys are set. The steps are at the top of moneypath_guards.py.")
    if made:
        out.notes.append("moneypath_guards.py must be copied into the Docker image if your Dockerfile copies files one by one.")
    return out


def patch(project_text: dict[str, str | None], files: dict[str, str]) -> dict[str, str]:
    """{file: unified diff}"""
    out = {}
    for name in sorted(files):
        old = project_text.get(name)
        out[name] = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in difflib.unified_diff(
            (old or "").splitlines(True), files[name].splitlines(True), f"a/{name}" if old is not None else "/dev/null", f"b/{name}", n=2))
    return out



