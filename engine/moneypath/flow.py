"""Finds FastAPI and Flask endpoints and follows each one to payouts and outgoing calls.

For every payout or outgoing call it records which guards have definitely run first.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from . import agents, binding, flask, guards
from .holds import Holds
from .guards import Frame, GuardReader, Verdict, dependencies, depends_on, swallows
from .model import AMOUNT_LIMIT, APPROVAL, AUTHENTICATION, GUARD_TYPES, MAYBE, NO, SERVICE_KEY, YES, Loc, Note
from .policy import Policy
from .pycode import CONFIG, CONFIG_HOLE, HOLE, RUNTIME, Client, Code, External, Func, Hidden, Incoming, Instance, Module, Scope, hidden
from .services import Setting

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
HTTP_CALLS = METHODS | {"request", "stream"}
HTTP_LIBRARIES = ("httpx.", "requests.", "aiohttp.")
MAX_WORK = 20_000
PERMIT = "moneypath_permit.require_permit"


_LIMIT_WORD = re.compile(r"limit|max(?!_?attempt)|ceiling|threshold|(^|_)cap(_|$)", re.I)
_WAITS = re.compile(r"(needs?|requires?|pending|awaiting|waiting_for)_(human_)?approval", re.I)


def _in_raise(func: ast.AST, node: ast.AST) -> bool:
    return any(isinstance(r, ast.Raise) and any(n is node for n in ast.walk(r)) for r in ast.walk(func))


def _hints(func: ast.AST) -> list[tuple[str, int]]:
    """Lines that look like a limit on the amount, or like holding a payment for a person."""
    def words(node: ast.AST) -> list[str]:
        return [n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(node) if isinstance(n, (ast.Attribute, ast.Name))]
    out = []
    # A line that nothing follows comes after the money has moved.
    last = max((n.lineno for n in ast.walk(func) if isinstance(n, (ast.Call, ast.Assign, ast.AugAssign)) and not _in_raise(func, n)), default=0)
    for node in ast.walk(func):
        if isinstance(node, ast.If) and (node.lineno < last or any(isinstance(n, ast.Return) and n.lineno > node.lineno for n in ast.walk(func))):
            for part in ast.walk(node.test):
                if isinstance(part, ast.Compare) and len(part.ops) == 1 and isinstance(part.ops[0], (ast.Gt, ast.GtE, ast.Lt, ast.LtE)):
                    a, b = words(part.left), words(part.comparators[0])
                    if any(any(guards.AMOUNT_NAME.search(w) for w in x) and any(_LIMIT_WORD.search(w) for w in y) for x, y in ((a, b), (b, a))):
                        out.append((AMOUNT_LIMIT, part.lineno))
            for part in ast.walk(node):
                text = part.attr if isinstance(part, ast.Attribute) else part.value if isinstance(part, ast.Constant) else ""
                if isinstance(text, str) and " " not in text and _WAITS.search(text):
                    out.append((APPROVAL, part.lineno))
        elif isinstance(node, ast.Attribute) and _WAITS.search(node.attr):
            out.append((APPROVAL, node.lineno))
    return out


@dataclass
class Endpoint:
    method: str
    path: str
    func: Func
    loc: Loc
    # Dependencies that run first: (expression, module it was written in)
    before: list[tuple[ast.expr, Module]] = field(default_factory=list)
    decorators: list[ast.expr] = field(default_factory=list)
    late: list[ast.expr] = field(default_factory=list)  # decorators above the route: they never run
    hooks: list[Func] = field(default_factory=list)  # Flask before_request functions, ready to be read
    held: dict[str, Verdict] | None = None  # the built-in approval of an agent library, which comes before the function


@dataclass
class Sink:
    kind: str  # payout | http | dynamic
    loc: Loc
    levels: dict[str, int]
    keys: tuple[Setting, ...]
    notes: tuple[Note, ...]
    certain: bool
    why: str
    name: str = ""
    method: str = ""
    url: object = ""
    evidence: tuple[Loc, ...] = ()
    ties: tuple[tuple[str, str], ...] = ()  # (field, tied or loose) for the approval
    own_host: bool = False  # the unknown start of this address does not come from the caller


@dataclass
class State:
    frame: Frame
    levels: dict[str, int] = field(default_factory=lambda: dict.fromkeys(GUARD_TYPES, NO))
    keys: tuple[Setting, ...] = ()
    notes: tuple[Note, ...] = ()
    certain: bool = True
    why: str = ""
    # For each guard, the request values it was asked about. Several uses are kept side by side.
    about: dict[str, tuple[binding.Pairs, ...]] = field(default_factory=dict)

    def copy(self) -> "State":
        return self.within(self.frame.copy())

    def within(self, frame: Frame) -> "State":
        return State(frame, dict(self.levels), self.keys, self.notes, self.certain, self.why, dict(self.about))

    def note(self, kind: str, verdict: Verdict, fallback: Loc) -> None:
        note = Note(kind, verdict.reason, verdict.loc or fallback)
        if note not in self.notes:
            self.notes += (note,)

    def learn(self, kind: str, verdict: Verdict, fallback: Loc) -> None:
        if verdict.level == YES:
            self.about[kind] = (*self.about.get(kind, ()), verdict.about)
        if verdict.level > self.levels[kind]:
            self.levels[kind] = verdict.level
            if kind == SERVICE_KEY:
                self.keys = verdict.keys
        if verdict.level < YES and verdict.reason:
            self.note(kind, verdict, fallback)


class Flow:
    def __init__(self, code: Code, policy: Policy, live: dict[str, tuple[int, tuple[Loc, ...]]]):
        self.code, self.policy, self.live = code, policy, live
        self.reader = GuardReader(code, policy.max_amount, policy.guards)
        self.sinks: list[Sink] = []
        self.issues: set[tuple[str, Loc]] = set()
        self._stack: list[str] = []
        self._work = 0
        self._method = ""
        self._followed: dict[int, list[Sink]] = {}  # endpoints live as long as this object
        self._claimed: list[str] = []  # every guard the policy names, in the order the code calls them
        self.unserved: list[Endpoint] = []  # written on a router that no app includes
        self.has_app = False
        self._by_method: dict[str, list[Func]] | None = None
        self._find_replacements()

    def _find_replacements(self) -> None:
        """Guards that other code swaps out: module.guard = ..., setattr, dependency_overrides."""
        for module in list(self.code.modules.values()):
            scope = Scope(self.code, module)
            for node in module.nodes:
                loc = Loc(module.file, getattr(node, "lineno", 1))
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Attribute) and target.attr in self.policy.guards:
                            owner = self._module_of(target.value, node, module)
                            if owner:
                                owner.replaced[target.attr] = loc
                        if isinstance(target, ast.Subscript) and self._is_overrides(target.value):
                            self._override(scope, target.slice, node.value, loc)
                        if self._is_overrides(target) and isinstance(node.value, ast.Dict):
                            for key, value in zip(node.value.keys, node.value.values):
                                self._override(scope, key, value, loc)
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == "setattr" and len(node.args) == 3 \
                            and isinstance(node.args[1], ast.Constant) and node.args[1].value in self.policy.guards:
                        owner = self._module_of(node.args[0], node, module)
                        if owner:
                            owner.replaced[node.args[1].value] = loc
                    if isinstance(node.func, ast.Attribute) and node.func.attr == "update" \
                            and self._is_overrides(node.func.value) and node.args and isinstance(node.args[0], ast.Dict):
                        for key, value in zip(node.args[0].keys, node.args[0].values):
                            self._override(scope, key, value, loc)

    def _module_of(self, node: ast.expr, near: ast.AST, module: Module) -> Module | None:
        found = Scope(self.code, module).eval(node)
        if isinstance(found, Module):
            return found
        if isinstance(node, ast.Name):  # imported inside a function
            for other in module.nodes:
                if isinstance(other, ast.Import):
                    for alias in other.names:
                        if (alias.asname or alias.name) == node.id:
                            return self.code.module(alias.name)
        return None

    @staticmethod
    def _is_overrides(node: ast.AST) -> bool:
        return isinstance(node, ast.Attribute) and node.attr == "dependency_overrides"

    def _override(self, scope: Scope, key: ast.expr | None, value: ast.expr, loc: Loc) -> None:
        target = scope.eval(key) if key is not None else None
        if isinstance(target, Func):
            self.code.overrides[target.id] = (value, scope.module, loc)

    # -- endpoints --------------------------------------------------------
    def endpoints(self) -> list[Endpoint]:
        apps: dict[tuple[str, str], tuple[bool, ast.Call, Module]] = {}
        for module in list(self.code.modules.values()):
            for name, expr in module.constants.items():
                if isinstance(expr, ast.Call):
                    kind = Scope(self.code, module).eval(expr.func)
                    if isinstance(kind, External) and (kind.name.rsplit(".", 1)[-1] in ("FastAPI", "APIRouter")
                                                       or kind.name in flask.APPS + flask.BLUEPRINTS):
                        apps[(module.file, name)] = (kind.name.endswith("FastAPI") or kind.name in flask.APPS, expr, module)

        self.has_app = any(is_app for is_app, _, _ in apps.values())

        by_expr = {id(expr): key for key, (_, expr, _) in apps.items()}

        def key_of(node: ast.expr, module: Module) -> tuple[str, str] | None:
            if isinstance(node, ast.Name):
                found = self.code.lookup_inner(module, node.id)
                return by_expr.get(id(found[1])) if isinstance(found, tuple) else None
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                base = self.code.lookup_inner(module, node.value.id)
                if isinstance(base, Module) and (base.file, node.attr) in apps:
                    return base.file, node.attr
            return None

        def keyword(call: ast.Call, name: str) -> ast.expr | None:
            return next((k.value for k in call.keywords if k.arg == name), None)

        def text(node: ast.expr | None, module: Module) -> str:
            if node is None:
                return ""
            value = Scope(self.code, module).eval(node)
            return value if isinstance(value, str) else "\x00"

        def before(call: ast.Call, module: Module) -> list[tuple[ast.expr, Module]]:
            node = keyword(call, "dependencies")
            if isinstance(node, ast.Name):
                found = self.code.lookup(module, node.id)
                if isinstance(found, tuple):
                    module, node = found
            return [(item, module) for item in node.elts] if isinstance(node, (ast.List, ast.Tuple)) else []

        includes: dict[tuple[str, str], list] = {}
        for module in list(self.code.modules.values()):
            rounds = self._loops(module)
            for node in module.nodes:
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                if node.func.attr in ("include_router", "mount", "register_blueprint") and node.args:
                    is_flask = node.func.attr == "register_blueprint"
                    is_mount = node.func.attr == "mount"
                    child_node = node.args[-1] if is_mount else node.args[0]
                    parent = key_of(node.func.value, module)
                    options = [(child_node, module)]
                    if isinstance(child_node, ast.Name) and (id(node), child_node.id) in rounds:
                        options = rounds[id(node), child_node.id]
                    prefix = text(node.args[0], module) if is_mount else text(keyword(node, "prefix"), module)
                    if is_flask:  # this prefix takes the place of the blueprint's own, and does not add to it
                        prefix = None if keyword(node, "url_prefix") is None else text(keyword(node, "url_prefix"), module)
                    for item, where in options:
                        child = key_of(item, where)
                        if child is not None:
                            includes.setdefault(child, []).append((parent, prefix, before(node, module)))
                        elif not is_mount:
                            self.issues.add(("Jagrith cannot tell which router is added here",
                                             Loc(module.file, node.lineno)))

        def places(key: tuple[str, str], seen: tuple = ()) -> list[tuple[str, list]]:
            """Every (prefix, dependencies) under which this app or router is served."""
            if key in seen:
                return []
            is_app, call, module = apps[key]
            own, prefix = before(call, module), "" if is_app else text(keyword(call, "prefix") or keyword(call, "url_prefix"), module)
            is_flask = "Blueprint" in ast.unparse(call.func)
            found = [(prefix, own)] if is_app else []
            for parent, extra, deps in includes.get(key, []):
                outer = places(parent, (*seen, key)) if parent else [("", [])]
                found += [(a + ((prefix if extra is None else extra) if is_flask else (extra or "") + prefix), b + deps + own) for a, b in outer]
            return found

        result: list[Endpoint] = []

        hooks = self._hooks(apps, key_of)

        def add(call: ast.Call, method: str, func: Func, owner: ast.expr, module: Module, decorators, late=()) -> None:
            key = key_of(owner, module)
            spots = places(key) if key else [("", [])]
            node = call.args[0] if call.args else keyword(call, "path")
            if not spots:
                self.unserved.append(Endpoint(method, text(node, module) or "/", func, Loc(module.file, call.lineno)))
            for prefix, deps in spots:
                result.append(Endpoint(method, flask.path(prefix + text(node, module)) or "/", func,
                                       Loc(module.file, call.lineno), deps + before(call, module), decorators, list(late),
                                       hooks.get(None, []) + hooks.get(key, [])))

        for module in list(self.code.modules.values()):
            factories = {
                n.targets[0].id for n in module.nodes
                if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call)
                and ast.unparse(n.value.func).rsplit(".", 1)[-1] in ("FastAPI", "APIRouter", "Flask", "Blueprint")
            }

            def is_owner(node: ast.expr) -> bool:
                return key_of(node, module) is not None or (isinstance(node, ast.Name) and node.id in factories)

            for node in module.nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    func = Func(module, node, f"{module.file}:{node.name}:{node.lineno}")
                    routes = [d for d in node.decorator_list if isinstance(d, ast.Call)
                              and isinstance(d.func, ast.Attribute) and is_owner(d.func.value)]
                    first = min((node.decorator_list.index(r) for r in routes), default=0)
                    # The route keeps the function as it is at that line, so decorators written above it change nothing.
                    late, others = node.decorator_list[:first], [d for d in node.decorator_list[first:] if d not in routes]
                    for call in routes:
                        if call.func.attr in METHODS:
                            add(call, call.func.attr.upper(), func, call.func.value, module, others, late)
                        elif call.func.attr in ("api_route", "websocket", "route"):
                            for method in self._methods(call):
                                add(call, method, func, call.func.value, module, others, late)
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in ("add_api_route", "add_route") and len(node.args) > 1 \
                        and is_owner(node.func.value):
                    func = Scope(self.code, module).eval(node.args[1])
                    if isinstance(func, Func):
                        for method in self._methods(node):
                            add(node, method, func, node.func.value, module, [])
                    else:
                        self.issues.add(("Jagrith cannot tell which function serves this address",
                                         Loc(module.file, node.lineno)))
            self._class_views(module, is_owner, add)
        tools, issues = agents.find(self.code)
        self.reader.holds = Holds(self.code, self.policy.max_amount, [t.func for t in tools], self._asks_who)
        self.issues |= issues
        self.has_app |= bool(tools)
        result += [Endpoint(agents.METHOD, t.name, t.func, t.loc, decorators=t.below, late=t.late,
                            held=agents.held(t, self.reader.holds)) for t in tools]
        return sorted(result, key=lambda e: (e.path, e.method, e.loc))

    def _asks_who(self, func: Func) -> bool:
        """Does this web address have a login that is confirmed? Its name alone proves nothing."""
        scope = Scope(self.code, func.module)
        for _, node, module in dependencies(func.node, scope):
            target = Scope(self.code, module).eval(node)
            if isinstance(target, Func) and self.policy.guards.get(target.name) == AUTHENTICATION and self.reader.confirm(AUTHENTICATION, target).level == YES:
                return True
        for node in func.node.decorator_list:
            target = scope.eval(node.func if isinstance(node, ast.Call) else node)
            if getattr(target, "name", "") in flask.LIBRARY_LOGINS:
                return True
            if isinstance(target, Func) and self.policy.guards.get(target.name) == AUTHENTICATION and (inner := flask.wrapper(target)) \
                    and self.reader.confirm(AUTHENTICATION, inner).level == YES:
                return True
        return False

    def _hooks(self, apps: dict, key_of) -> dict:
        """{app or blueprint: its before_request functions}. None: they run for every address."""
        out: dict = {}
        for module in list(self.code.modules.values()):
            scope = Scope(self.code, module)
            for node in module.nodes:
                found: list[tuple[ast.expr, str, Func]] = []
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found = [(d.value, d.attr, Func(module, node, f"{module.file}:{node.name}:{node.lineno}")) for d in node.decorator_list
                             if isinstance(d, ast.Attribute) and d.attr in ("before_request", "before_app_request")]
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args \
                        and node.func.attr in ("before_request", "before_app_request") and isinstance(func := scope.eval(node.args[0]), Func):
                    found = [(node.func.value, node.func.attr, func)]
                for owner, attr, func in found:
                    key = key_of(owner, module)
                    everywhere = attr == "before_app_request" or key is None or apps[key][0]
                    out.setdefault(None if everywhere else key, []).append(flask.hook(func, self.code))
        return out

    def _class_views(self, module: Module, is_owner, add) -> None:
        """app.add_url_rule("/pay", view_func=pay or Pay.as_view("pay")), and Flask-RESTful's api.add_resource(Pay, "/pay")."""
        scope = Scope(self.code, module)
        for node in module.nodes:
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr == "add_url_rule" and is_owner(node.func.value):
                view = next((k.value for k in node.keywords if k.arg == "view_func"), node.args[2] if len(node.args) > 2 else None)
                paths, owner = node.args[:1], node.func.value
                if isinstance(view, ast.Call) and isinstance(view.func, ast.Attribute) and view.func.attr == "as_view":
                    target = scope.eval(view.func.value)
                else:
                    target = scope.eval(view) if view is not None else None
                    if isinstance(target, Func):
                        for method in self._methods(node):
                            add(node, method, target, owner, module, [])
                        continue
            elif node.func.attr == "add_resource" and node.args:
                target, paths, owner = scope.eval(node.args[0]), node.args[1:], self._api_owner(node.func.value, module)
            else:
                continue
            if not isinstance(target, Instance):
                self.issues.add(("Jagrith cannot tell which function serves this address", Loc(module.file, node.lineno)))
                continue
            shared = [e for s in target.cls.body if isinstance(s, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in ("decorators", "method_decorators") for t in s.targets)
                and isinstance(s.value, (ast.List, ast.Tuple)) for e in s.value.elts]
            for item in target.cls.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in METHODS:
                    func = Func(target.module, item, f"{target.module.file}:{target.cls.name}.{item.name}",
                                Instance(target.cls, target.module, target.id.removesuffix(":class")))
                    for one in paths:
                        call = ast.copy_location(ast.Call(node.func, [one], []), node)
                        add(call, item.name.upper(), func, owner, module, [*shared, *item.decorator_list])

    def _api_owner(self, api: ast.expr, module: Module) -> ast.expr:
        """api = Api(app): the app or blueprint that it serves."""
        found = self.code.lookup(module, api.id) if isinstance(api, ast.Name) else None
        return found[1].args[0] if isinstance(found, tuple) and isinstance(found[1], ast.Call) and found[1].args else api

    def _loops(self, module: Module) -> dict[tuple[int, str], list[tuple[ast.expr, Module]]]:
        """for router in ROUTERS: app.include_router(router) -> what `router` is, for every call inside."""
        out: dict[tuple[int, str], list[tuple[ast.expr, Module]]] = {}
        for loop in module.nodes:
            if not (isinstance(loop, ast.For) and isinstance(loop.target, ast.Name)):
                continue
            table, where = loop.iter, module
            if isinstance(table, (ast.Name, ast.Attribute)):
                found = self.code.lookup(module, table.id) if isinstance(table, ast.Name) else None
                if isinstance(table, ast.Attribute) and isinstance(table.value, ast.Name) \
                        and isinstance(owner := self.code.lookup(module, table.value.id), Module):
                    found = self.code.lookup(owner, table.attr)
                if not isinstance(found, tuple) or self._grows(found[1]):
                    continue
                where, table = found
            if isinstance(table, (ast.Tuple, ast.List)) and table.elts \
                    and not any(isinstance(e, ast.Starred) for e in table.elts):
                for node in ast.walk(loop):
                    if isinstance(node, ast.Call):
                        out[id(node), loop.target.id] = [(e, where) for e in table.elts]
        return out

    def _grows(self, table: ast.expr) -> bool:
        """Is this list also changed by code, such as ROUTERS.append(...)?"""
        for module in self.code.modules.values():
            for node in module.nodes:
                if isinstance(node, ast.Attribute) and node.attr in ("append", "extend", "insert", "remove", "clear") \
                        and isinstance(node.value, ast.Name):
                    found = self.code.lookup(module, node.value.id)
                    if isinstance(found, tuple) and found[1] is table:
                        return True
            for name in module.changing:
                if module.constants.get(name) is table:
                    return True
        return False

    @staticmethod
    def _methods(call: ast.Call) -> list[str]:
        if call.func.attr == "websocket":
            return ["WEBSOCKET"]
        node = next((k.value for k in call.keywords if k.arg == "methods"), None)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return sorted(str(e.value).upper() for e in node.elts if isinstance(e, ast.Constant)) or ["ANY"]
        return ["GET"] if node is None else ["ANY"]

    # -- following one endpoint -------------------------------------------
    def follow(self, endpoint: Endpoint) -> list[Sink]:
        if id(endpoint) not in self._followed:
            self._followed[id(endpoint)] = self._follow(endpoint)
        return self._followed[id(endpoint)]

    def _follow(self, endpoint: Endpoint) -> list[Sink]:
        self.sinks, self._stack, self._work, self._claimed = [], [], 0, []
        self._method = endpoint.method if endpoint.method.lower() in METHODS else ""
        self.code.request = (endpoint.method, re.sub(r"\{[^}]*\}", HOLE, endpoint.path)) if self._method else None
        frame = self.reader.frame(endpoint.func)
        state = State(frame)
        for kind, verdict in (endpoint.held or {}).items():  # the library asks a person before the function starts
            if verdict.level == YES:
                names = [a.arg for a in [*endpoint.func.node.args.args, *endpoint.func.node.args.kwonlyargs]]
                verdict = Verdict(YES, loc=verdict.loc, about=tuple((n, n) for n in names) if kind == APPROVAL else ())
            (state.learn if verdict.level > NO else state.note)(kind, verdict, endpoint.loc)
        for node, module in endpoint.before:
            target = depends_on(node, Scope(self.code, module))
            if target is not None:
                state = self._dependency(target, module, state)
                if state is None:
                    return self.sinks
        for item in endpoint.hooks:
            name = item.node.name
            if kind := self.policy.guards.get(name):
                self._claimed.append(kind)
                state.learn(kind, self.reader.confirm(kind, item), item.loc)
            after = self._run(item, state.within(self.reader.frame(item)))
            if after is None:  # it refuses every request
                return self.sinks
            state = self._back(state, after)
        for node in endpoint.late:
            target = Scope(self.code, endpoint.func.module).eval(node.func if isinstance(node, ast.Call) else node)
            name = target.name.rsplit(".", 1)[-1] if isinstance(target, (Func, External)) else ""
            if kind := self.policy.guards.get(name) or (AUTHENTICATION if getattr(target, "name", "") in flask.LIBRARY_LOGINS else None):
                state.note(kind, Verdict(NO, f"{name} is written above the route, so it never runs",
                                         Loc(endpoint.func.module.file, node.lineno)), endpoint.loc)
        for node in endpoint.decorators:
            state = self._decorator(node, endpoint, state)
            if state is None:
                return self.sinks
        self._run(endpoint.func, state, entry=True)
        return self.sinks

    def _decorator(self, node: ast.expr, endpoint: Endpoint, state: State) -> State | None:
        """A decorator below the route wraps the function, so its checks run first."""
        module = endpoint.func.module
        scope = Scope(self.code, module)
        target = scope.eval(node.func if isinstance(node, ast.Call) else node)
        loc = Loc(module.file, node.lineno)
        if isinstance(target, External):
            optional = isinstance(node, ast.Call) and any(k.arg == "optional" and not (
                isinstance(k.value, ast.Constant) and k.value.value is False) for k in node.keywords)
            if target.name in flask.LIBRARY_LOGINS and not optional:
                state.learn(AUTHENTICATION, Verdict(YES, loc=loc), loc)
            elif kind := self.policy.guards.get(target.name.rsplit(".", 1)[-1]):
                state.learn(kind, Verdict(MAYBE, "its source code is not in the project"), loc)
            return state
        if not isinstance(target, Func):
            return state
        kind, inner = self.policy.guards.get(target.name), flask.wrapper(target)
        if inner is None:
            if kind:
                state.learn(kind, Verdict(MAYBE, "Jagrith cannot read how this decorator works"), loc)
            return state
        if kind:
            self._claimed.append(kind)
            state.learn(kind, self.reader.confirm(kind, inner), loc)
        return self._back(state, self._run(inner, state.within(self.reader.frame(inner))))

    def _dependency(self, node: ast.expr, module: Module, state: State) -> State | None:
        scope = Scope(self.code, module)
        target = scope.eval(node)
        if isinstance(target, Instance):
            target = scope.attribute(target, "__call__")
        call = ast.copy_location(ast.Call(node, [], []), node)
        loc = Loc(module.file, node.lineno)
        if isinstance(target, Func) and target.id in self.code.overrides:
            value, owner, where = self.code.overrides[target.id]
            if kind := self.policy.guards.get(target.name):
                state.note(kind, Verdict(NO, "FastAPI is told to use something else in its place", where), loc)
            target = Scope(self.code, owner).eval(value)
        if isinstance(target, Func):
            self._claim(target, None, None, state, loc)
            inner = self._run(target, state.within(self.reader.frame(target)))
            return self._back(state, inner)
        if isinstance(target, External):
            self._claim_external(target, state, loc)
        del call
        return state

    @staticmethod
    def _back(outer: State, inner: State | None) -> State | None:
        """Return to the caller: keep what was learned, restore the caller's names."""
        if inner is None:
            return None
        return State(outer.frame, inner.levels, inner.keys, inner.notes, inner.certain, inner.why, inner.about)

    def _claim(self, func: Func, call: ast.Call | None, frame: Frame | None, state: State, loc: Loc) -> None:
        if kind := self.policy.guards.get(func.name):
            self._claimed.append(kind)
            verdict = self.reader.confirm(kind, func, call, frame)
            if kind == APPROVAL and verdict.level == YES:
                verdict.about = binding.arguments(func, call, frame)
            state.learn(kind, verdict, loc)

    def _claim_external(self, target: External, state: State, loc: Loc, call: ast.Call | None = None) -> None:
        if target.name == PERMIT and call is not None and not any(k.arg is None for k in call.keywords):
            # Jagrith's own library: it refuses unless a signed permit matches these exact values.
            about = tuple((k.arg, binding.term(k.value, state.frame)) for k in call.keywords
                          if k.arg in ("payout_id", "recipient", "amount_paise"))
            state.learn(APPROVAL, Verdict(YES, loc=loc, about=about), loc)
            return
        if kind := self.policy.guards.get(target.name.rsplit(".", 1)[-1]):
            state.learn(kind, Verdict(MAYBE, "its source code is not in the project"), loc)

    def _run(self, func: Func, state: State, entry: bool = False) -> State | None:
        """Walk a function body. Returns the state on a normal finish, or None."""
        name = func.id
        if name in self._stack:
            # Called again from inside itself, with other values: walk it once more knowing nothing
            # about its arguments, so that no branch is ruled out by the first call's values.
            name += " (again)"
            state = state.within(self.reader.frame(func))
        if name in self._stack or len(self._stack) > 25:
            return state  # a third time adds nothing new
        self._stack.append(name)
        mark = len(self._claimed)
        self._know_request(func, state.frame)
        try:
            for name, node, module in dependencies(func.node, Scope(self.code, func.module)):
                after = self._dependency(node, module, state)
                if after is None:
                    return None
                state = after
                state.frame.aliases[name] = ast.copy_location(ast.Call(node, [], []), node)
                state.frame.origins[name] = frozenset({"param", "outside"})
            before = self._top_checks(func, state) if entry and self._pays(func) else None
            exits: list[State] = []
            end = self._block(func.node.body, state, exits)
            if end is not None:
                exits.append(end)
            done = self._merge(exits, False) if exits else None
            if before is not None:  # the web address is itself the function that moves the money
                level, evidence = self.live[self._pays(func)]
                paying = self._late_checks(before, done, func, mark)
                self._seen_inside(func, paying)
                self._sink("payout", paying, func.loc, name=self._pays(func),
                           evidence=evidence, unsure=level == MAYBE)
            return done
        finally:
            self._stack.pop()

    def _pays(self, func: Func) -> str:
        """The payout this function is, by its name or, for a method, by Class.name. '' if it is none."""
        names = [func.name] + ([f"{func.owner.cls.name}.{func.name}"] if func.owner is not None else [])
        return next((n for n in names if self.live.get(n, (NO, ()))[0]), "")

    def _know_request(self, func: Func, frame: Frame) -> None:
        """A handler for GET addresses only ever sees request.method == "GET"."""
        for arg in [*func.node.args.posonlyargs, *func.node.args.args, *func.node.args.kwonlyargs]:
            if self._method and arg.annotation is not None and frame.scope.local.get(arg.arg) is RUNTIME:
                kind = Scope(self.code, func.module).eval(arg.annotation)
                if isinstance(kind, External) and kind.name in ("fastapi.Request", "starlette.requests.Request",
                                                                "fastapi.requests.Request"):
                    frame.scope.local[arg.arg] = Incoming(self._method)

    def _late_checks(self, early: State, done: State | None, func: Func, mark: int) -> State:
        """A named guard called inside a payout function is only unconfirmed: the money may move before it."""
        out = early.copy()
        for kind in set(self._claimed[mark:]):
            if done is not None and done.levels[kind] > out.levels[kind] == NO:
                out.learn(kind, Verdict(MAYBE, "it runs inside the payout function, perhaps after the money moves"),
                          func.loc)
        return out

    def _seen_inside(self, func: Func, state: State) -> None:
        """A payout function may hold large payments back by itself, in ways that cannot be followed. Then "none" would be wrong.

        This only ever turns "no check" into "not proven". It never makes a route safe.
        """
        wanted = [k for k in (AMOUNT_LIMIT, APPROVAL) if state.levels[k] == NO]
        if not wanted:
            return
        todo, seen = [(func, 0)], set()
        while todo:
            one, depth = todo.pop(0)
            if one.id in seen:
                continue
            seen.add(one.id)
            for kind, line in _hints(one.node):
                if kind in wanted:
                    wanted.remove(kind)
                    what = "compares the amount with a limit" if kind == AMOUNT_LIMIT else "can hold a payment for approval"
                    state.learn(kind, Verdict(MAYBE, f"{one.name} {what}, but Jagrith cannot prove that every payment goes through it"),
                                Loc(one.module.file, line))
            if depth < 3 and len(seen) < 40:
                scope = self.reader.frame(one).scope
                for call in ast.walk(one.node):
                    if not (isinstance(call, ast.Call) and isinstance(call.func, (ast.Name, ast.Attribute))):
                        continue
                    if isinstance(target := scope.eval(call.func), Func):
                        todo.append((target, depth + 1))
                    elif isinstance(call.func, ast.Attribute) and not isinstance(target, External):  # service.refund(...): by its name
                        todo += [(m, depth + 1) for m in self._methods_named(call.func.attr)]

    def _methods_named(self, name: str) -> list[Func]:
        """The methods of this project with this name, unless there are too many to say anything."""
        if self._by_method is None:
            self._by_method = {}
            for module in self.code.modules.values():
                for cls in [n for n in module.tree.body if isinstance(n, ast.ClassDef)]:
                    for item in [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                        owner = Instance(cls, module, f"{module.file}:{cls.name}")
                        self._by_method.setdefault(item.name, []).append(Func(module, item, f"{module.file}:{cls.name}.{item.name}", owner))
        found = self._by_method.get(name, [])
        return found if len(found) <= 3 else []

    def _merge(self, states: list[State], config: bool) -> State:
        out = states[0].copy()
        for other in states[1:]:
            for kind in GUARD_TYPES:
                a, b = out.levels[kind], other.levels[kind]
                out.levels[kind] = MAYBE if config and a != b else min(a, b)
                if a != b and config:
                    out.note(kind, Verdict(MAYBE, "a setting outside the project can switch it off"), Loc("", 0))
            for kind in set(out.about) | set(other.about):
                if out.about.get(kind) != other.about.get(kind):
                    out.about[kind] = ((),)
            out.frame = self.reader._join([out.frame, other.frame])
            out.notes += tuple(n for n in other.notes if n not in out.notes)
            out.keys = out.keys if out.keys == other.keys else tuple(dict.fromkeys(out.keys + other.keys))
            if not other.certain:
                out.certain, out.why = (out.certain, out.why) if out.certain else (False, other.why)
        return out

    def _block(self, body: list[ast.stmt], state: State, exits: list[State]) -> State | None:
        for stmt in body:
            self._work += 1
            if self._work > MAX_WORK:
                self.issues.add(("This endpoint is too complex to follow", self.reader._loc(stmt, state.frame)))
                return None
            after = self._stmt(stmt, state, exits)
            if after is None:
                return None
            state = after
        return state

    def _stmt(self, stmt: ast.stmt, state: State, exits: list[State]) -> State | None:
        frame = state.frame
        if isinstance(stmt, ast.Return):
            if flask.is_abort(stmt.value, frame.scope):
                return None
            after = self._expr(stmt.value, state)
            if after is not None:
                exits.append(after)
            return None
        if isinstance(stmt, ast.Raise):
            self._expr(stmt.exc, state)
            return None
        if isinstance(stmt, ast.Expr) and flask.is_abort(stmt.value, frame.scope):
            return None
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                frame.scope.local[stmt.name] = Func(frame.scope.module, stmt,
                                                    f"{frame.scope.module.file}:{stmt.name}:{stmt.lineno}")
            elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
                self._local_import(stmt, frame)
            return state
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            state = self._expr(stmt.value, state)
            if state is not None and stmt.value is not None:
                self._amount_changed(stmt, state)
                if isinstance(stmt, ast.AugAssign):
                    if isinstance(stmt.target, ast.Name):
                        value = state.frame.scope.eval(ast.copy_location(
                            ast.BinOp(ast.Name(stmt.target.id, ast.Load()), stmt.op, stmt.value), stmt))
                        state.frame.scope.local[stmt.target.id] = value
                        state.frame.aliases.pop(stmt.target.id, None)
                else:
                    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                    self.reader.assign(targets, stmt.value, state.frame)
            return state
        if isinstance(stmt, ast.If):
            return self._if(stmt, state, exits)
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            state = self._expr(stmt.iter, state)
            if state is None:
                return None
            items = state.frame.scope.eval(stmt.iter)
            table = stmt.iter
            if isinstance(table, ast.Name):
                table = state.frame.aliases.get(table.id, table)
            jumps = any(isinstance(n, (ast.Break, ast.Continue)) for n in ast.walk(stmt))
            if isinstance(table, (ast.Tuple, ast.List)) and 0 < len(table.elts) <= 20 and not jumps \
                    and not any(isinstance(e, ast.Starred) for e in table.elts):
                for item in table.elts:  # a list written out in full: run each round
                    self.reader.assign([stmt.target], item, state.frame)
                    state = self._block(stmt.body, state, exits)
                    if state is None:
                        return None
                return state
            if isinstance(items, tuple) and 0 < len(items) <= 20 and isinstance(stmt.target, ast.Name) and not jumps \
                    and all(isinstance(i, Func) for i in items):
                for item in items:  # a written-out list of checks: run each one
                    state.frame.scope.local[stmt.target.id] = item
                    state = self._block(stmt.body, state, exits)
                    if state is None:
                        return None
                return state
            inner = state.copy()
            self.reader.assign([stmt.target], stmt.iter, inner.frame)
            for node in ast.walk(stmt.target):
                if isinstance(node, ast.Name):
                    inner.frame.scope.local[node.id] = RUNTIME
                    inner.frame.aliases.pop(node.id, None)
            end = self._block(stmt.body, inner, exits)
            return self._merge([state, end], False) if end else state
        if isinstance(stmt, ast.While):
            state = self._expr(stmt.test, state)
            if state is None or state.frame.scope.truth(stmt.test) is False:
                return state
            end = self._block(stmt.body, state.copy(), exits)
            return self._merge([state, end], False) if end else state
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            outside = state.copy() if swallows(stmt, frame.scope) else None
            for item in stmt.items:
                state = self._expr(item.context_expr, state)
                if state is None:
                    return None
                if item.optional_vars is not None:
                    self.reader.assign([item.optional_vars], item.context_expr, state.frame)
            after = self._block(stmt.body, state, exits)
            if outside is None:
                return after
            for kind in self._claims_in(stmt.body):
                outside.note(kind, Verdict(NO, "suppress() swallows its refusal",
                                           self.reader._loc(stmt, frame)), Loc("", 0))
            return self._merge([outside, after], False) if after else outside
        if isinstance(stmt, ast.Try):
            # `finally` runs even when a guard inside the try has just refused.
            self._block(stmt.finalbody, state.copy(), exits)
            ends = []
            end = self._block(stmt.body, state.copy(), exits)
            if end is not None and (end := self._block(stmt.orelse, end, exits)) is not None:
                ends.append(end)
            for handler in stmt.handlers:
                begin = state.copy()
                for kind in self._claims_in(stmt.body):
                    begin.note(kind, Verdict(NO, "an except block swallows its refusal",
                                             self.reader._loc(handler, frame)), Loc("", 0))
                if (end := self._block(handler.body, begin, exits)) is not None:
                    ends.append(end)
            if not ends:
                return None
            return self._block(stmt.finalbody, self._merge(ends, False), exits)
        if isinstance(stmt, ast.Match):
            state = self._expr(stmt.subject, state)
            if state is None:
                return None
            ends = [state]
            for case in stmt.cases:
                if (end := self._block(case.body, state.copy(), exits)) is not None:
                    ends.append(end)
            return self._merge(ends, False)
        if isinstance(stmt, ast.Assert):
            return self._expr(stmt.test, state)
        if isinstance(stmt, ast.Expr):
            return self._expr(stmt.value, state)
        return state

    def _local_import(self, stmt: ast.stmt, frame: Frame) -> None:
        shadow = Module(frame.scope.module.file, ast.Module([stmt], []), frame.scope.module.dotted)
        for name in shadow.imports:
            found = self.code.lookup(shadow, name)
            if isinstance(found, tuple):
                found = Scope(self.code, found[0]).eval(found[1])
            frame.scope.local[name] = RUNTIME if found is None else found

    def _claims_in(self, body: list[ast.stmt]) -> list[str]:
        """Which claimed guards are mentioned in these lines?"""
        names = {n.id if isinstance(n, ast.Name) else n.attr for s in body for n in ast.walk(s)
                 if isinstance(n, (ast.Name, ast.Attribute))}
        return sorted({kind for name, kind in self.policy.guards.items() if name in names})

    def _if(self, stmt: ast.If, state: State, exits: list[State]) -> State | None:
        after = self._expr(stmt.test, state)
        if after is None:
            return None
        state, frame = after, after.frame
        mark = len(frame.scope.used)
        truth = frame.scope.truth(stmt.test)
        used = frame.scope.used[mark:]
        here = self.reader._loc(stmt, frame)
        if not hidden(truth):
            chosen, dropped = (stmt.body, stmt.orelse) if truth else (stmt.orelse, stmt.body)
            for kind in self._claims_in(dropped):
                why = f"the setting {used[-1].source} switches it off" if used else "this code never runs"
                state.note(kind, Verdict(NO, why, used[-1].loc if used else here), here)
            if used and not truth and any(isinstance(n, ast.Raise) for s in stmt.body for n in ast.walk(s)):
                state.note(AMOUNT_LIMIT, Verdict(NO, f"the setting {used[-1].source} switches this check off",
                                                 used[-1].loc), here)
            return self._block(chosen, state, exits)
        config = truth is CONFIG
        ends = []
        for outcome, body in ((True, stmt.body), (False, stmt.orelse)):
            branch = state.copy()
            for kind in GUARD_TYPES:
                proof = self.reader.known(kind, stmt.test, outcome, frame, inline=True)
                if proof.level > NO or (proof.reason and kind == AMOUNT_LIMIT and "limit" in proof.reason):
                    branch.learn(kind, proof, here)
            if config:
                branch.certain, branch.why = False, "whether this runs is decided by a setting outside the project"
            if (end := self._block(body, branch, exits)) is not None:
                ends.append(end)
        if not ends:
            return None
        merged = self._merge(ends, config)
        if merged.levels[APPROVAL] == NO and merged.levels[AMOUNT_LIMIT] == YES > state.levels[AMOUNT_LIMIT] \
                and self.reader.holds is not None and self.reader.holds.asks(stmt, frame):
            merged.learn(APPROVAL, Verdict(MAYBE, "payments up to the limit go without a person"), here)
        if config and len(ends) == 2:
            merged.certain, merged.why = state.certain, state.why
        merged.notes = tuple(n if n.loc.line else Note(n.guard, n.reason, here) for n in merged.notes)
        return merged

    # -- expressions ------------------------------------------------------
    def _expr(self, node: ast.AST | None, state: State, awaited: bool = False) -> State | None:
        if node is None or isinstance(node, (ast.Constant, ast.Name)):
            return state
        if isinstance(node, ast.Await):
            return self._expr(node.value, state, True)
        if isinstance(node, ast.BoolOp):
            state = self._expr(node.values[0], state)
            for part in node.values[1:]:  # may not run, so it proves nothing afterwards
                if state is not None:
                    self._expr(part, state.copy())
            return state
        if isinstance(node, ast.IfExp):
            state = self._expr(node.test, state)
            if state is None:
                return None
            truth = state.frame.scope.truth(node.test)
            for outcome, part in ((True, node.body), (False, node.orelse)):
                if hidden(truth) or truth is outcome:
                    self._expr(part, state.copy())
            return state
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for child in ast.iter_child_nodes(node):
                self._maybe(child, state)
            return state
        if isinstance(node, ast.Call):
            return self._call(node, state, awaited)
        for child in ast.iter_child_nodes(node):
            state = self._expr(child, state)
            if state is None:
                return None
        return state

    def _maybe(self, node: ast.AST, state: State) -> None:
        if isinstance(node, ast.comprehension):
            for child in (node.iter, *node.ifs):
                self._expr(child, state.copy())
        elif isinstance(node, ast.expr):
            self._expr(node, state.copy())

    def _call(self, node: ast.Call, state: State, awaited: bool) -> State | None:
        parts = [node.func.value] if isinstance(node.func, ast.Attribute) else []
        if isinstance(node.func, (ast.Call, ast.Subscript)):
            parts.append(node.func)
        for part in [*parts, *node.args, *(k.value for k in node.keywords)]:
            state = self._expr(part, state)
            if state is None:
                return None
        frame = state.frame
        loc = self.reader._loc(node, frame)
        # A function handed to something else (a background task, a pool) may be called by it.
        for arg in [*node.args, *(k.value for k in node.keywords)]:
            passed = frame.scope.eval(arg) if isinstance(arg, (ast.Name, ast.Attribute)) else None
            if isinstance(passed, Func):
                rest = ast.copy_location(ast.Call(arg, [a for a in node.args if a is not arg], []), node)
                self._enter(passed, rest, state.copy(), loc)
        target = frame.scope.eval(node.func)
        if isinstance(target, tuple):
            for option in target:
                if isinstance(option, Func):
                    self._enter(option, node, state.copy(), loc)
            return state
        if isinstance(target, Func):
            if isinstance(target.node, ast.AsyncFunctionDef) and not awaited:
                # Without await the body may never run: it can still pay, but it proves nothing.
                self._enter(target, node, state.copy(), loc)
                if kind := self.policy.guards.get(target.name):
                    state.note(kind, Verdict(NO, "it is called without await, so it never runs"), loc)
                return state
            self._claim(target, node, frame, state, loc)
            return self._enter(target, node, state, loc)
        last = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        if isinstance(target, Instance):
            made = target.id.endswith(":class")
            method = frame.scope.attribute(target, "__init__" if made else "__call__")
            if isinstance(method, Func):
                method = Func(method.module, method.node, method.id,
                              Instance(target.cls, target.module, target.id.removesuffix(":class")))
                return self._enter(method, node, state, loc)
            return state
        if isinstance(node.func, ast.Name) and target is RUNTIME and node.func.id not in frame.scope.local:
            found = self.code.lookup(frame.scope.module, node.func.id)
            if isinstance(found, tuple) and isinstance(found[1], ast.Lambda) and node.func.id not in self._stack:
                self._stack.append(node.func.id)  # pay = lambda ...: at the top of a file
                inner = state.copy()
                inner.frame = Frame(Scope(self.code, found[0], {a.arg: RUNTIME for a in found[1].args.args}))
                self._expr(found[1].body, inner)
                self._stack.pop()
        if self.live.get(last, (NO, ()))[0] and (isinstance(target, External) or isinstance(node.func, ast.Attribute)):
            # The payout function by name, but its source or its owner cannot be read.
            self._sink("payout", state, loc, name=last, evidence=self.live[last][1],
                       unsure=not isinstance(target, External) or self.live[last][0] == MAYBE)
        if isinstance(target, External):
            self._claim_external(target, state, loc, node)
            if target.name.startswith(HTTP_LIBRARIES) and target.name.rsplit(".", 1)[-1] in HTTP_CALLS:
                self._http(node, target.name.rsplit(".", 1)[-1], "", state, loc)
            elif target.name in ("urllib.request.urlopen", "urllib.request.Request"):
                self._http(node, "any", "", state, loc)
            elif target.name.startswith("importlib."):
                self._sink("dynamic", state, loc)
        elif isinstance(node.func, ast.Attribute) and node.func.attr in HTTP_CALLS:
            base = frame.scope.eval(node.func.value)
            if isinstance(base, Client):
                self._http(node, node.func.attr, base.base_url, state, loc)
            elif isinstance(base, Hidden) and base is not CONFIG and self._looks_like_http(node, frame):
                self._http(node, node.func.attr, RUNTIME, state, loc)
        elif isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "__import__"):
            self._sink("dynamic", state, loc)
        elif isinstance(node.func, (ast.Name, ast.Attribute)):
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
            where = next((m.replaced[name] for m in self.code.modules.values() if name in m.replaced), None)
            if where and (kind := self.policy.guards.get(name)):
                state.note(kind, Verdict(NO, "other code replaces it while running", where), loc)
        if self._is_dynamic(node.func, frame):
            self._sink("dynamic", state, loc)
        return state

    @staticmethod
    def _looks_like_http(node: ast.Call, frame: Frame) -> bool:
        """client.post(url) where the client was made somewhere Jagrith cannot see."""
        url = next((k.value for k in node.keywords if k.arg == "url"), None)
        if url is None and node.args:
            url = node.args[1 if node.func.attr in ("request", "stream") and len(node.args) > 1 else 0]
        value = frame.scope.eval(url)
        if isinstance(value, str):
            return "://" in value or (node.func.attr not in ("get", "options", "head")
                                      and value[:1] in ("/", HOLE, CONFIG_HOLE))
        return node.func.attr in ("post", "patch", "request")

    @staticmethod
    def _is_dynamic(func: ast.expr, frame: Frame) -> bool:
        """getattr(module, name)() or globals()[name](): the target is chosen while running."""
        if isinstance(func, ast.Name) and func.id in frame.aliases:
            func = frame.aliases[func.id]
        if isinstance(func, ast.Subscript):
            func = func.value
        return isinstance(func, ast.Call) and isinstance(func.func, ast.Name) \
            and func.func.id in ("getattr", "globals", "locals", "vars", "__import__")

    def _enter(self, func: Func, call: ast.Call, state: State, loc: Loc) -> State | None:
        inner, mark = state.within(self.reader.frame(func, call, state.frame)), len(self._claimed)
        done = self._run(func, inner)
        if name := self._pays(func):
            level, evidence = self.live[name]
            if level:
                paying = self._late_checks(self._first_checks(func, call, state), done, func, mark)
                self._amount_in_call(call, paying, loc)
                self._seen_inside(func, paying)
                paid = binding.Paid()
                paid.add_call(func, call, state.frame)
                ties = self._bind(paid, paying, loc)
                self._sink("payout", paying, loc, ties=ties, name=name, evidence=evidence, unsure=level == MAYBE)
        return self._back(state, done)

    def _top_checks(self, func: Func, state: State) -> State:
        """An address that moves the money itself: refusals written at its very top come before that."""
        top: list[ast.stmt] = []
        for stmt in func.node.body:
            refuses = isinstance(stmt, ast.If) and not stmt.orelse and isinstance(stmt.body[-1], (ast.Return, ast.Raise, ast.Expr)) and (
                not isinstance(stmt.body[-1], ast.Expr) or flask.is_abort(stmt.body[-1].value, state.frame.scope)) \
                and all(isinstance(s, (ast.Return, ast.Raise, ast.Expr)) for s in stmt.body)
            text = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
            claimed = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) \
                and isinstance(stmt.value.func, ast.Name) and stmt.value.func.id in self.policy.guards
            reads = isinstance(stmt, ast.Assign) and all(
                self.reader.holds is not None and self.reader.holds.asks(c, state.frame) or flask.source_of(c, state.frame.scope) or isinstance(c.func, ast.Name) and c.func.id in ("int", "float", "str", "Decimal")
                for c in ast.walk(stmt.value) if isinstance(c, ast.Call))
            if not (refuses or text or claimed or reads):
                break
            top.append(stmt)
        sinks, self.sinks = self.sinks, []  # these lines are walked again with the rest
        try:
            after = self._block(top, state.copy(), [])
        finally:
            self.sinks = sinks
        return self._back(state, after) or state.copy() if after is not None else state.copy()

    def _first_checks(self, func: Func, call: ast.Call, state: State) -> State:
        """Checks at the very top of the payout function run before anything is sent."""
        inner = state.within(self.reader.frame(func, call, state.frame))
        top: list[ast.stmt] = []
        for stmt in func.node.body:
            refuses = isinstance(stmt, ast.If) and not stmt.orelse and len(stmt.body) == 1 \
                and isinstance(stmt.body[0], ast.Raise)
            text = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
            claimed = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) \
                and isinstance(stmt.value.func, ast.Name) and stmt.value.func.id in self.policy.guards
            if not (refuses or text or claimed):
                break
            top.append(stmt)
        return self._back(state, self._block(top, inner, [])) or state

    def _bind(self, paid: binding.Paid, state: State, loc: Loc) -> tuple[tuple[str, str], ...]:
        """Withdraw a guard that was provably asked about something other than what is paid."""
        if not paid.fields and not paid.wholes:
            return ()
        ties: dict[str, str] = {}
        for kind in (AMOUNT_LIMIT, APPROVAL):
            if state.levels[kind] != YES:
                continue
            uses = [binding.compare(pairs, paid) for pairs in state.about.get(kind, ())]
            if not uses:
                continue
            wrong = [[f for f, v in use.items() if v == binding.MISMATCHED] for use in uses]
            if kind == AMOUNT_LIMIT:  # only the amount matters here
                wrong = [[f for f in fields if "amount" in f] for fields in wrong]
            if all(wrong):
                state.levels[kind] = NO
                names = " and ".join(sorted(wrong[-1]))
                state.note(kind, Verdict(NO, f"it is asked about a different {names} than the one that is paid"), loc)
            elif kind == APPROVAL:
                best = max((u for u, w in zip(uses, wrong) if not w),
                           key=lambda u: sum(v == binding.TIED for v in u.values()))
                ties = {name: best[name] for name in paid.important()}
        return tuple(sorted(ties.items()))

    def _amount_changed(self, stmt: ast.stmt, state: State) -> None:
        """amount = amount * 100 after the check means the checked number is not the one that is paid."""
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        for target in targets:
            if state.levels[AMOUNT_LIMIT] == NO or not self.reader.is_amount(target, state.frame):
                continue
            known = isinstance(target, (ast.Attribute, ast.Subscript)) or target.id in state.frame.origins
            same = not isinstance(stmt, ast.AugAssign) and self.reader.is_amount(stmt.value, state.frame)
            if known and not same:
                state.levels[AMOUNT_LIMIT] = NO
                state.note(AMOUNT_LIMIT, Verdict(NO, "the amount is changed after it was checked"),
                           self.reader._loc(stmt, state.frame))

    def _amount_in_call(self, call: ast.Call, state: State, loc: Loc) -> None:
        for arg in [*call.args, *(k.value for k in call.keywords)]:
            if state.levels[AMOUNT_LIMIT] != NO and isinstance(arg, ast.BinOp) and any(
                    self.reader.is_amount(n, state.frame) for n in ast.walk(arg) if isinstance(n, ast.expr)):
                state.levels[AMOUNT_LIMIT] = min(state.levels[AMOUNT_LIMIT], MAYBE)
                state.note(AMOUNT_LIMIT, Verdict(MAYBE, "the amount is changed as it is paid"), loc)

    def _http(self, node: ast.Call, method: str, base: object, state: State, loc: Loc) -> None:
        args = list(node.args)
        if method in ("request", "stream"):
            first = args.pop(0) if args else next((k.value for k in node.keywords if k.arg == "method"), None)
            value = state.frame.scope.eval(first)
            method = value if isinstance(value, str) and not hidden(value) else "any"
        url_node = args[0] if args else next((k.value for k in node.keywords if k.arg == "url"), None)
        used: list[Setting] = []
        scope = Scope(self.code, state.frame.scope.module, state.frame.scope.local, used)
        url = scope.eval(url_node)
        for name in ast.walk(url_node) if url_node is not None else ():
            if isinstance(name, ast.Name) and name.id in state.frame.aliases:
                scope.eval(state.frame.aliases[name.id])
        if isinstance(url, str) and "://" not in url and base != "":
            url = Scope._hole(base).rstrip("/") + "/" + url.lstrip("/")
            if isinstance(node.func, ast.Attribute):
                for name in ast.walk(node.func.value):
                    if isinstance(name, ast.Name):
                        scope.eval(state.frame.aliases.get(name.id, name))
        paid = binding.Paid()
        for k in node.keywords:
            if k.arg in ("json", "params", "data"):
                paid.add_object(k.value, state.frame)
        state = state.copy()  # what this one call carries says nothing about later calls
        ties = self._bind(paid, state, loc)
        self._sink("http", state, loc, method=method.upper(), url=url, ties=ties,
                   own_host=url_node is not None and "param" not in self.reader.origins(url_node, state.frame),
                   evidence=tuple(dict.fromkeys(s.loc for s in used)))

    def _sink(self, kind: str, state: State, loc: Loc, unsure: bool = False, **extra) -> None:
        why = "Jagrith cannot tell whether this payout is live" if unsure else state.why
        self.sinks.append(Sink(kind, loc, dict(state.levels), state.keys, state.notes,
                               state.certain and not unsure, why, **extra))
