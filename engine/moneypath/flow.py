"""Finds FastAPI endpoints and follows each one to payouts and outgoing calls.

For every payout or outgoing call it records which guards have definitely run first.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field

from .guards import Frame, GuardReader, Verdict, dependencies, depends_on
from .model import AMOUNT_LIMIT, GUARD_TYPES, MAYBE, NO, SERVICE_KEY, YES, Loc, Note
from .policy import Policy
from .pycode import CONFIG, RUNTIME, Client, Code, External, Func, Hidden, Instance, Module, Scope, hidden
from .services import Setting

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
HTTP_CALLS = METHODS | {"request", "stream"}
HTTP_LIBRARIES = ("httpx.", "requests.", "aiohttp.")
MAX_WORK = 20_000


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


@dataclass
class State:
    frame: Frame
    levels: dict[str, int] = field(default_factory=lambda: dict.fromkeys(GUARD_TYPES, NO))
    keys: tuple[Setting, ...] = ()
    notes: tuple[Note, ...] = ()
    certain: bool = True
    why: str = ""

    def copy(self) -> "State":
        return State(self.frame.copy(), dict(self.levels), self.keys, self.notes, self.certain, self.why)

    def note(self, kind: str, verdict: Verdict, fallback: Loc) -> None:
        note = Note(kind, verdict.reason, verdict.loc or fallback)
        if note not in self.notes:
            self.notes += (note,)

    def learn(self, kind: str, verdict: Verdict, fallback: Loc) -> None:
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

    # -- endpoints --------------------------------------------------------
    def endpoints(self) -> list[Endpoint]:
        apps: dict[tuple[str, str], tuple[bool, ast.Call, Module]] = {}
        for module in list(self.code.modules.values()):
            for name, expr in module.constants.items():
                if isinstance(expr, ast.Call):
                    kind = Scope(self.code, module).eval(expr.func)
                    if isinstance(kind, External) and kind.name.rsplit(".", 1)[-1] in ("FastAPI", "APIRouter"):
                        apps[(module.file, name)] = (kind.name.endswith("FastAPI"), expr, module)

        def key_of(node: ast.expr, module: Module) -> tuple[str, str] | None:
            if isinstance(node, ast.Name):
                found, name = self.code.lookup(module, node.id), node.id
                if isinstance(found, tuple):
                    name = module.imports.get(name, ("", name))[1] or name if name not in module.constants else name
                    return (found[0].file, name) if (found[0].file, name) in apps else None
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
            for node in ast.walk(module.tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                if node.func.attr in ("include_router", "mount") and node.args:
                    is_mount = node.func.attr == "mount"
                    child_node = node.args[-1] if is_mount else node.args[0]
                    child, parent = key_of(child_node, module), key_of(node.func.value, module)
                    if child is None:
                        if not is_mount:
                            self.issues.add(("MoneyPath cannot tell which router is added here",
                                             Loc(module.file, node.lineno)))
                        continue
                    prefix = text(node.args[0], module) if is_mount else text(keyword(node, "prefix"), module)
                    includes.setdefault(child, []).append((parent, prefix, before(node, module)))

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
            for prefix, deps in spots:
                result.append(Endpoint(method, (prefix + text(node, module)) or "/", func,
                                       Loc(module.file, call.lineno), deps + before(call, module), decorators))

        for module in list(self.code.modules.values()):
            factories = {
                n.targets[0].id for n in ast.walk(module.tree)
                if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call)
                and ast.unparse(n.value.func).rsplit(".", 1)[-1] in ("FastAPI", "APIRouter")
            }

            def is_owner(node: ast.expr) -> bool:
                return key_of(node, module) is not None or (isinstance(node, ast.Name) and node.id in factories)

            for node in ast.walk(module.tree):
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
        self.sinks, self._stack, self._work = [], [], 0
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
        self._run(endpoint.func, state)
        return self.sinks

    def _dependency(self, node: ast.expr, module: Module, state: State) -> State | None:
        scope = Scope(self.code, module)
        target = scope.eval(node)
        if isinstance(target, Instance):
            target = scope.attribute(target, "__call__")
        call = ast.copy_location(ast.Call(node, [], []), node)
        loc = Loc(module.file, node.lineno)
        if isinstance(target, Func):
            self._claim(target, None, None, state, loc)
            inner = self._run(target, State(self.reader.frame(target), dict(state.levels), state.keys, state.notes,
                                            state.certain, state.why))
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
        return State(outer.frame, inner.levels, inner.keys, inner.notes, inner.certain, inner.why)

    def _claim(self, func: Func, call: ast.Call | None, frame: Frame | None, state: State, loc: Loc) -> None:
        if kind := self.policy.guards.get(func.name):
            state.learn(kind, self.reader.confirm(kind, func, call, frame), loc)

    def _claim_external(self, target: External, state: State, loc: Loc) -> None:
        if kind := self.policy.guards.get(target.name.rsplit(".", 1)[-1]):
            state.learn(kind, Verdict(MAYBE, "its source code is not in the project"), loc)

    def _run(self, func: Func, state: State) -> State | None:
        """Walk a function body. Returns the state on a normal finish, or None."""
        if func.id in self._stack or len(self._stack) > 25:
            return state  # a cycle adds nothing new
        self._stack.append(func.id)
        try:
            for name, node in dependencies(func.node, Scope(self.code, func.module)):
                after = self._dependency(node, func.module, state)
                if after is None:
                    return None
                state = after
                state.frame.aliases[name] = ast.copy_location(ast.Call(node, [], []), node)
                state.frame.origins[name] = frozenset({"param", "outside"})
            exits: list[State] = []
            end = self._block(func.node.body, state, exits)
            if end is not None:
                exits.append(end)
            return self._merge(exits, False) if exits else None
        finally:
            self._stack.pop()

    def _merge(self, states: list[State], config: bool) -> State:
        out = states[0].copy()
        for other in states[1:]:
            for kind in GUARD_TYPES:
                a, b = out.levels[kind], other.levels[kind]
                out.levels[kind] = MAYBE if config and a != b else min(a, b)
                if a != b and config:
                    out.note(kind, Verdict(MAYBE, "a setting outside the project can switch it off"), Loc("", 0))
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
            jumps = any(isinstance(n, (ast.Break, ast.Continue)) for n in ast.walk(stmt))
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
            for item in stmt.items:
                state = self._expr(item.context_expr, state)
                if state is None:
                    return None
                if item.optional_vars is not None:
                    self.reader.assign([item.optional_vars], item.context_expr, state.frame)
            return self._block(stmt.body, state, exits)
        if isinstance(stmt, ast.Try):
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
                self._block(stmt.finalbody, state.copy(), exits)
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
        if isinstance(target, External):
            self._claim_external(target, state, loc)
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
        elif isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "__import__"):
            self._sink("dynamic", state, loc)
        if self._is_dynamic(node.func, frame):
            self._sink("dynamic", state, loc)
        return state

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
        if func.name in self.live:
            level, evidence = self.live[func.name]
            if level:
                self._sink("payout", state, loc, name=func.name, evidence=evidence, unsure=level == MAYBE)
        inner = State(self.reader.frame(func, call, state.frame), dict(state.levels), state.keys, state.notes,
                      state.certain, state.why)
        return self._back(state, self._run(func, inner))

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
        self._sink("http", state, loc, method=method.upper(), url=url,
                   evidence=tuple(dict.fromkeys(s.loc for s in used)))

    def _sink(self, kind: str, state: State, loc: Loc, unsure: bool = False, **extra) -> None:
        why = "MoneyPath cannot tell whether this payout is live" if unsure else state.why
        self.sinks.append(Sink(kind, loc, dict(state.levels), state.keys, state.notes,
                               state.certain and not unsure, why, **extra))
