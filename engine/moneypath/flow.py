"""Finds FastAPI endpoints and follows each one to payouts and outgoing calls.

For every payout or outgoing call it records which guards have definitely run first.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field

from . import binding
from .guards import Frame, GuardReader, Verdict, dependencies, depends_on, swallows
from .model import AMOUNT_LIMIT, APPROVAL, GUARD_TYPES, MAYBE, NO, SERVICE_KEY, YES, Loc, Note
from .policy import Policy
from .pycode import CONFIG, CONFIG_HOLE, HOLE, RUNTIME, Client, Code, External, Func, Hidden, Incoming, Instance, Module, Scope, hidden
from .services import Setting

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
HTTP_CALLS = METHODS | {"request", "stream"}
HTTP_LIBRARIES = ("httpx.", "requests.", "aiohttp.")
MAX_WORK = 20_000
PERMIT = "moneypath_permit.require_permit"


@dataclass
class Endpoint:
    method: str
    path: str
    func: Func
    loc: Loc
    # Dependencies that run first: (expression, module it was written in)
    before: list[tuple[ast.expr, Module]] = field(default_factory=list)
    decorators: list[ast.expr] = field(default_factory=list)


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
                    if isinstance(kind, External) and kind.name.rsplit(".", 1)[-1] in ("FastAPI", "APIRouter"):
                        apps[(module.file, name)] = (kind.name.endswith("FastAPI"), expr, module)

        self.has_app = any(is_app for is_app, _, _ in apps.values())

        by_expr = {id(expr): key for key, (_, expr, _) in apps.items()}

        def key_of(node: ast.expr, module: Module) -> tuple[str, str] | None:
            if isinstance(node, ast.Name):
                found = self.code.lookup(module, node.id)
                return by_expr.get(id(found[1])) if isinstance(found, tuple) else None
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                base = self.code.lookup(module, node.value.id)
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
                if node.func.attr in ("include_router", "mount") and node.args:
                    is_mount = node.func.attr == "mount"
                    child_node = node.args[-1] if is_mount else node.args[0]
                    parent = key_of(node.func.value, module)
                    options = [(child_node, module)]
                    if isinstance(child_node, ast.Name) and (id(node), child_node.id) in rounds:
                        options = rounds[id(node), child_node.id]
                    prefix = text(node.args[0], module) if is_mount else text(keyword(node, "prefix"), module)
                    for item, where in options:
                        child = key_of(item, where)
                        if child is not None:
                            includes.setdefault(child, []).append((parent, prefix, before(node, module)))
                        elif not is_mount:
                            self.issues.add(("MoneyPath cannot tell which router is added here",
                                             Loc(module.file, node.lineno)))

        def places(key: tuple[str, str], seen: tuple = ()) -> list[tuple[str, list]]:
            """Every (prefix, dependencies) under which this app or router is served."""
            if key in seen:
                return []
            is_app, call, module = apps[key]
            own, prefix = before(call, module), "" if is_app else text(keyword(call, "prefix"), module)
            found = [(prefix, own)] if is_app else []
            for parent, extra, deps in includes.get(key, []):
                outer = places(parent, (*seen, key)) if parent else [("", [])]
                found += [(a + extra + prefix, b + deps + own) for a, b in outer]
            return found

        result: list[Endpoint] = []

        def add(call: ast.Call, method: str, func: Func, owner: ast.expr, module: Module, decorators) -> None:
            key = key_of(owner, module)
            spots = places(key) if key else [("", [])]
            node = call.args[0] if call.args else keyword(call, "path")
            if not spots:
                self.unserved.append(Endpoint(method, text(node, module) or "/", func, Loc(module.file, call.lineno)))
            for prefix, deps in spots:
                result.append(Endpoint(method, (prefix + text(node, module)) or "/", func,
                                       Loc(module.file, call.lineno), deps + before(call, module), decorators))

        for module in list(self.code.modules.values()):
            factories = {
                n.targets[0].id for n in module.nodes
                if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call)
                and ast.unparse(n.value.func).rsplit(".", 1)[-1] in ("FastAPI", "APIRouter")
            }

            def is_owner(node: ast.expr) -> bool:
                return key_of(node, module) is not None or (isinstance(node, ast.Name) and node.id in factories)

            for node in module.nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    func = Func(module, node, f"{module.file}:{node.name}:{node.lineno}")
                    routes = [d for d in node.decorator_list if isinstance(d, ast.Call)
                              and isinstance(d.func, ast.Attribute) and is_owner(d.func.value)]
                    others = [d for d in node.decorator_list if d not in routes]
                    for call in routes:
                        if call.func.attr in METHODS:
                            add(call, call.func.attr.upper(), func, call.func.value, module, others)
                        elif call.func.attr in ("api_route", "websocket", "route"):
                            for method in self._methods(call):
                                add(call, method, func, call.func.value, module, others)
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in ("add_api_route", "add_route") and len(node.args) > 1 \
                        and is_owner(node.func.value):
                    func = Scope(self.code, module).eval(node.args[1])
                    if isinstance(func, Func):
                        for method in self._methods(node):
                            add(node, method, func, node.func.value, module, [])
                    else:
                        self.issues.add(("MoneyPath cannot tell which function serves this address",
                                         Loc(module.file, node.lineno)))
        return sorted(result, key=lambda e: (e.path, e.method, e.loc))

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
        frame = self.reader.frame(endpoint.func)
        state = State(frame)
        for node, module in endpoint.before:
            target = depends_on(node, Scope(self.code, module))
            if target is not None:
                state = self._dependency(target, module, state)
                if state is None:
                    return self.sinks
        for node in endpoint.decorators:
            target = Scope(self.code, endpoint.func.module).eval(node.func if isinstance(node, ast.Call) else node)
            name = target.name.rsplit(".", 1)[-1] if isinstance(target, (Func, External)) else ""
            if kind := self.policy.guards.get(name):
                state.learn(kind, Verdict(MAYBE, "checks written as decorators cannot be confirmed"), endpoint.loc)
        self._run(endpoint.func, state, entry=True)
        return self.sinks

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
            # MoneyPath's own library: it refuses unless a signed permit matches these exact values.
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
            before = state.copy() if entry and self.live.get(func.name, (NO, ()))[0] else None
            exits: list[State] = []
            end = self._block(func.node.body, state, exits)
            if end is not None:
                exits.append(end)
            done = self._merge(exits, False) if exits else None
            if before is not None:  # the web address is itself the function that moves the money
                level, evidence = self.live[func.name]
                self._sink("payout", self._late_checks(before, done, func, mark), func.loc, name=func.name,
                           evidence=evidence, unsure=level == MAYBE)
            return done
        finally:
            self._stack.pop()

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
            after = self._expr(stmt.value, state)
            if after is not None:
                exits.append(after)
            return None
        if isinstance(stmt, ast.Raise):
            self._expr(stmt.exc, state)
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
        """client.post(url) where the client was made somewhere MoneyPath cannot see."""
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
        if func.name in self.live:
            level, evidence = self.live[func.name]
            if level:
                paying = self._late_checks(self._first_checks(func, call, state), done, func, mark)
                self._amount_in_call(call, paying, loc)
                paid = binding.Paid()
                paid.add_call(func, call, state.frame)
                ties = self._bind(paid, paying, loc)
                self._sink("payout", paying, loc, ties=ties, name=func.name, evidence=evidence, unsure=level == MAYBE)
        return self._back(state, done)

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
                   evidence=tuple(dict.fromkeys(s.loc for s in used)))

    def _sink(self, kind: str, state: State, loc: Loc, unsure: bool = False, **extra) -> None:
        why = "MoneyPath cannot tell whether this payout is live" if unsure else state.why
        self.sinks.append(Sink(kind, loc, dict(state.levels), state.keys, state.notes,
                               state.certain and not unsure, why, **extra))
