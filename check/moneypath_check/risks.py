"""Two questions that a login, a limit and an approval do not answer.

Whose money is it?      A logged-in person names the account that pays. Is it ever compared with them?
Can it be spent twice?  Two requests at once both read the old balance. Does anything make one wait?

Values are followed by labels, from the request and from the login to the line that takes money off a
balance. A finding needs that line. When the way there cannot be followed, nothing is claimed.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from moneypath import agents, builder, flask, policy
from moneypath.guards import dependencies
from moneypath.project import Project
from moneypath.pycode import Code, External, Func, Module, Scope

from .discover import AMOUNT, BALANCE
from .repair import _route_call, is_flask, tool_at

ME = "me"  # comes from the login
PIN = re.compile(r"(^|_)(pin|password|passcode|otp|secret|signature|mpin)($|_)|(_|^)pin$", re.I)
PERSON = re.compile(r"user|account|customer|merchant|member|identity|current|principal|email|uid|owner|client", re.I)
LOCK = re.compile(r"with_for_update|for\s+update|select_for_update|serializable|pg_advisory|\block\b|\block_|_lock\b|\.lock\(|mutex|semaphore|"
                  r"version_id_col|compare_and_swap", re.I)
STORE = re.compile(r"session|cursor|\bdb\b|_db\b|\bconn\b|connection|repo|collection|engine|\.query|\.objects|execute", re.I)
ROLE = re.compile(r"role|is_admin|is_staff|is_superuser|is_employee|permission|scopes?$", re.I)
DEEP = 7
MOST = 3000  # functions followed for one address, so that a very large project still gets an answer


@dataclass(frozen=True)
class Risk:
    kind: str  # owner | twice
    door: str
    file: str
    line: int
    text: str
    advice: str

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Debit:
    """One line that takes money off a balance."""

    file: str
    line: int
    labels: frozenset[str]  # what decides which account pays
    guarded: bool  # the database itself refuses when the balance is too low
    stored: bool  # it changes something in a database, and not only in memory
    subtracts: bool  # the new balance is worked out in Python from one that was read before


@dataclass
class Trace:
    debits: list[Debit] = field(default_factory=list)
    meets: set[frozenset[str]] = field(default_factory=set)  # labels that were compared, or looked up together
    text: list[str] = field(default_factory=list)  # source of every function on the way
    lost: bool = False  # part of the way could not be followed, so nothing is claimed
    checks_balance: bool = False
    reads_balance: bool = False  # SELECT balance ...: the number has no name afterwards
    staff: bool = False  # the person must have a role, so acting for somebody else may be their job


NONE: frozenset[str] = frozenset()


def _source(node: ast.AST) -> str:
    """The code of a function without its explanations: "no FOR UPDATE here" is not a lock."""
    words = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return "\n".join(ast.unparse(s) for s in ast.walk(node) if isinstance(s, (ast.stmt, ast.expr)) and s in getattr(node, "body", [])
                     and id(getattr(s, "value", None)) not in words)


def _checks_role(node: ast.AST) -> bool:
    return any(isinstance(n, (ast.Compare, ast.If)) and any(
        isinstance(x, ast.Attribute) and ROLE.search(x.attr) or isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value in ("role", "roles")
        for x in ast.walk(n if isinstance(n, ast.Compare) else n.test)) for n in ast.walk(node))


class Tracer:
    def __init__(self, code: Code, logins: set[str]):
        self.code, self.logins = code, logins
        self.by_name: dict[str, list[Func]] = {}
        self.methods: dict[str, list[Func]] = {}
        self.classes: dict[tuple[str, str], Func] = {}
        for module in code.modules.values():
            for node in module.tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.by_name.setdefault(node.name, []).append(Func(module, node, f"{module.file}:{node.name}"))
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            func = Func(module, item, f"{module.file}:{node.name}.{item.name}")
                            self.methods.setdefault(item.name, []).append(func)
                            self.classes[(node.name, item.name)] = func

    # -- one address ------------------------------------------------------
    def door(self, func: Func, path: str) -> Trace:
        self.trace, self._stack, self._walked = Trace(), [], 0
        module, node = func.module, func.node
        env: dict[str, frozenset[str]] = {}
        needs = {name: target for name, target, _ in dependencies(node, Scope(self.code, module))}
        for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            name = arg.arg
            if name in needs:
                target = Scope(self.code, module).eval(needs[name])
                known = getattr(target, "name", "").rsplit(".", 1)[-1]
                if isinstance(target, Func):
                    known = target.node.name
                    self.trace.staff |= _checks_role(target.node)
                env[name] = frozenset({ME}) if known in self.logins or known.startswith("moneypath_login") or PERSON.search(name) else NONE
            elif is_flask(module) and f"{{{name}" not in path:  # a decorator hands it over
                env[name] = frozenset({ME}) if PERSON.search(name) else NONE
            elif name not in ("self", "cls", "request"):
                kind = re.sub(r"^(typing\.)?(Annotated|Optional)\[", "", ast.unparse(arg.annotation)) if arg.annotation is not None else ""
                plain = not kind or re.match(r"(uuid\.)?(UUID|int|str|float|bool|Decimal|condecimal|EmailStr|date|datetime)\b", kind)
                env[name] = frozenset({f"req:{name}" if plain else "req:body"})
        self._function(func, env)
        return self.trace

    def _function(self, func: Func, env: dict[str, frozenset[str]]) -> frozenset[str]:
        """Walk a function with labelled arguments. Returns the labels of what it gives back."""
        key = (func.id, tuple(sorted((k, tuple(sorted(v))) for k, v in env.items())))
        if key in self._stack or len(self._stack) > DEEP:
            return frozenset().union(*env.values()) if env else NONE
        self._walked += 1
        if self._walked > MOST:
            self.trace.lost = True
            return NONE
        self._stack.append(key)
        self.trace.text.append(_source(func.node))
        try:
            step = _Step(self, func, dict(env))
            step.block(func.node.body)
            return step.back
        finally:
            self._stack.pop()

    def target(self, node: ast.Call, module: Module, kinds: dict[str, str]) -> Func | None:
        """Which function does this line call? kinds: names that hold an object of a class of this project."""
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id in kinds:
            return self.classes.get((kinds[node.func.value.id], node.func.attr))
        found = Scope(self.code, module).eval(node.func)
        if isinstance(found, Func):
            return found
        if isinstance(found, External):
            return None
        name = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        options = self.methods.get(name) or self.by_name.get(name, [])  # self.repo.debit(...): only when one function has that name
        return options[0] if len(options) == 1 and not name.startswith("__") else None


class _Step:
    """One function, line by line. Branches are read one after the other, which keeps every label."""

    def __init__(self, tracer: Tracer, func: Func, env: dict[str, frozenset[str]]):
        self.t, self.func, self.env, self.back = tracer, func, env, NONE
        self.scope = Scope(tracer.code, func.module)
        self.old: set[str] = set()  # names that hold a balance read earlier
        self.exprs: dict[str, ast.expr] = {}
        self.kinds: dict[str, str] = {}  # service = PayService(db), or service: Injected[PayService]
        known = {one for one, _ in tracer.classes}
        for arg in [*func.node.args.args, *func.node.args.kwonlyargs]:
            for part in ast.walk(arg.annotation) if arg.annotation is not None else ():
                if isinstance(part, ast.Name) and part.id in known:
                    self.kinds[arg.arg] = part.id
        for part in ast.walk(func.node):
            if isinstance(part, ast.Assign) and isinstance(part.value, ast.Call) and isinstance(part.value.func, ast.Name) and part.value.func.id in known:
                self.kinds.update({t.id: part.value.func.id for t in part.targets if isinstance(t, ast.Name)})

    # -- labels -----------------------------------------------------------
    def of(self, node: ast.AST | None) -> frozenset[str]:
        if node is None or isinstance(node, ast.Constant):
            return NONE
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
            source = flask.source_of(node, self.scope) if not (isinstance(node, ast.Name) and node.id in self.env) else ""
            if source in ("session", "user", "g"):
                return frozenset({ME})
            if source == "request":
                return self._field(node, "body")
        if isinstance(node, ast.Name):
            return self.env.get(node.id, NONE)
        if isinstance(node, ast.Attribute):
            return self._narrow(self.of(node.value), node.attr)
        if isinstance(node, ast.Subscript):
            base = self.of(node.value)
            return self._narrow(base, node.slice.value) if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str) \
                else base | self.of(node.slice)
        if isinstance(node, ast.Call):
            return self.call(node)
        if isinstance(node, ast.Lambda):
            return self.of(node.body)
        out = NONE
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.expr, ast.comprehension, ast.keyword)):
                out |= self.of(child)
        return out

    @staticmethod
    def _field(node: ast.AST, default: str) -> frozenset[str]:
        """request.json["to"], request.form.get("to"): the field that is read."""
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            return frozenset({f"req:{node.slice.value}"})
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop") and node.args \
                and isinstance(node.args[0], ast.Constant):
            return frozenset({f"req:{node.args[0].value}"})
        return frozenset({f"req:{default}"})

    @staticmethod
    def _narrow(labels: frozenset[str], name: str) -> frozenset[str]:
        """body.sender is the field `sender`. A field of something looked up keeps the labels of the lookup."""
        return frozenset({f"req:{name}"}) if labels == {"req:body"} else labels

    def call(self, node: ast.Call) -> frozenset[str]:
        args = [self.of(a.value if isinstance(a, ast.Starred) else a) for a in node.args]
        words = {k.arg: self.of(k.value) for k in node.keywords}
        on = self.of(node.func.value) if isinstance(node.func, ast.Attribute) else NONE
        everything = on.union(*args, *words.values())
        name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
        if name in ("get", "pop") and isinstance(node.func, ast.Attribute) and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            return self._narrow(on, node.args[0].value)
        if name in ("model_dump", "dict", "copy", "strip", "lower", "upper"):
            return on
        func = self.t.target(node, self.func.module, self.kinds)
        if func is not None:
            names = [a.arg for a in [*func.node.args.posonlyargs, *func.node.args.args] if a.arg not in ("self", "cls")]
            env = dict(zip(names, args))
            env.update({k: v for k, v in words.items() if k})
            return self.t._function(func, env)
        self._sql(node, args, words)
        self._mongo(node)
        if len(everything) > 1:  # a query or a check that takes both: looked up together
            self.t.trace.meets.add(everything)
        if any(isinstance(a, (ast.Name, ast.Attribute)) and isinstance(Scope(self.t.code, self.func.module).eval(a), Func) for a in node.args):
            self.t.trace.lost = True
        return everything

    # -- money leaving a balance ------------------------------------------
    def _debit(self, node: ast.AST, labels: frozenset[str], guarded: bool, stored: bool, subtracts: bool) -> None:
        self.t.trace.debits.append(Debit(self.func.module.file, node.lineno, labels, guarded, stored, subtracts))

    def _sql(self, node: ast.Call, args: list[frozenset[str]], words: dict) -> None:
        text = next((a.value for n in node.args[:1] for a in ast.walk(n) if isinstance(a, ast.Constant) and isinstance(a.value, str)), "")
        if re.match(r"\s*select\b", text, re.I) and any(BALANCE.search(w) for w in re.findall(r"\w+", text)):
            self.t.trace.reads_balance = True
        if not re.search(r"\bupdate\b.*\bset\b", text, re.I | re.S):
            return
        change = re.search(r"set\s+.*?(\w*(?:balance|saldo|solde)\w*)\s*=\s*(.+?)(\bwhere\b|$)", text, re.I | re.S)
        if not change or "-" not in change[2] and re.search(r"\+", change[2]):
            return
        where = text[change.start(3):]
        guarded = re.search(rf"{change[1]}\s*(>=|>|-)", where, re.I) is not None
        labels = NONE
        given = node.args[1] if len(node.args) > 1 else None
        if isinstance(given, (ast.Tuple, ast.List)):
            holes = [m.start() for m in re.finditer(r"%s|\?|:\w+|\$\d+", text)]
            after = [i for i, at in enumerate(holes) if at >= change.start(3)]
            picked = [given.elts[i] for i in after if i < len(given.elts)]
            labels = frozenset().union(*(self.of(p) for p in picked if not AMOUNT.search(ast.unparse(p)))) if picked else NONE
        elif isinstance(given, ast.Dict):
            named = set(re.findall(r":(\w+)", where))
            labels = frozenset().union(*(self.of(v) for k, v in zip(given.keys, given.values)
                                         if isinstance(k, ast.Constant) and k.value in named and not AMOUNT.search(str(k.value))))
        self._debit(node, labels, guarded, True, "-" not in change[2])

    def _mongo(self, node: ast.Call) -> None:
        if not (isinstance(node.func, ast.Attribute) and node.func.attr in ("update_one", "find_one_and_update", "update_many") and len(node.args) > 1):
            return
        for part in ast.walk(node.args[1]):
            if isinstance(part, ast.Dict):
                for key, value in zip(part.keys, part.values):
                    if isinstance(key, ast.Constant) and BALANCE.search(str(key.value)):
                        minus = isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub)
                        sets = "$set" in ast.unparse(node.args[1])
                        if minus or sets and self._lower(value):
                            self._debit(node, self.of(node.args[0]), "$gt" in ast.unparse(node.args[0]), True, sets)

    def _lower(self, value: ast.expr) -> bool:
        """Is this a balance with something taken off? Follows float(new) and new = old - amount."""
        todo, seen = [value], set()
        while todo:
            for n in ast.walk(todo.pop()):
                if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub):
                    return True
                if isinstance(n, ast.Name) and n.id in self.exprs and n.id not in seen:
                    seen.add(n.id)
                    todo.append(self.exprs[n.id])
        return False

    # -- statements -------------------------------------------------------
    def _test(self, node: ast.expr) -> None:
        for part in ast.walk(node):
            if isinstance(part, ast.Compare):
                labels = self.of(part)
                if len(labels) > 1:
                    self.t.trace.meets.add(labels)
                text = ast.unparse(part)
                if ME in labels and _checks_role(part):
                    self.t.trace.staff = True
                fixed = any(isinstance(x, ast.Constant) for x in (part.left, *part.comparators))  # amount > 0 says nothing about a balance
                if any(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in part.ops) and (
                        any(BALANCE.search(w) for w in re.findall(r"\w+", text)) or self.t.trace.reads_balance and AMOUNT.search(text) and not fixed):
                    self.t.trace.checks_balance = True
        self.of(node)

    def block(self, body: list[ast.stmt]) -> None:
        for stmt in body:
            self.stmt(stmt)

    def stmt(self, stmt: ast.stmt) -> None:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            labels = self.of(stmt.value)
            for target in stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]:
                self._assign(stmt, target, labels)
        elif isinstance(stmt, ast.Return):
            self.back |= self.of(stmt.value)
        elif isinstance(stmt, (ast.If, ast.While)):
            self._test(stmt.test)
            self.block(stmt.body)
            self.block(stmt.orelse)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            labels = self.of(stmt.iter)
            for node in ast.walk(stmt.target):
                if isinstance(node, ast.Name):
                    self.env[node.id] = labels
            self.block(stmt.body)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                labels = self.of(item.context_expr)
                if isinstance(item.optional_vars, ast.Name):
                    self.env[item.optional_vars.id] = labels
            self.block(stmt.body)
        elif isinstance(stmt, ast.Try):
            for group in (stmt.body, *(h.body for h in stmt.handlers), stmt.orelse, stmt.finalbody):
                self.block(group)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):  # a helper written inside: its lines run with these names
            self.t.trace.text.append(ast.unparse(stmt))
            self.block(stmt.body)
        elif isinstance(stmt, ast.Assert):
            self._test(stmt.test)
        elif isinstance(stmt, (ast.Expr, ast.Raise)):
            self.of(stmt.value if isinstance(stmt, ast.Expr) else stmt.exc)

    def _assign(self, stmt: ast.stmt, target: ast.expr, labels: frozenset[str]) -> None:
        if isinstance(target, ast.Name):
            self.env[target.id] = labels | (self.env.get(target.id, NONE) if isinstance(stmt, ast.AugAssign) else NONE)
            if isinstance(stmt, ast.Assign):
                self.exprs[target.id] = stmt.value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for one in target.elts:
                self._assign(stmt, one, labels)
        elif isinstance(target, (ast.Attribute, ast.Subscript)):
            name = target.attr if isinstance(target, ast.Attribute) else str(getattr(target.slice, "value", ""))
            if AMOUNT.search(name) and isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and BALANCE.search(target.value.id):
                name = target.value.id  # balance.amount -= amount
            if BALANCE.search(name) and (isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, ast.Sub)
                                         or isinstance(stmt, ast.Assign) and self._lower(stmt.value)):
                self._debit(stmt, self.of(target.value), False, STORE.search(" ".join(self.t.trace.text)) is not None, True)


def _owner(door: dict, trace: Trace) -> Risk | None:
    if "authentication" in door["missing"] + door["unconfirmed"] or trace.staff or door["address"].startswith(f"{agents.METHOD} "):
        return None  # nobody to compare with, which is reported already, or staff who act for others
    for debit in trace.debits:
        asked = frozenset(x for x in debit.labels if x.startswith("req:"))
        if not asked or ME in debit.labels:
            continue
        met = [m for m in trace.meets if m & asked]
        if any(ME in m for m in met) or any(PIN.search(x[4:]) for m in met for x in m if x.startswith("req:")):
            continue
        field_ = sorted(asked)[0][4:]
        return Risk("owner", door["address"], debit.file, debit.line,
                    f"The account that pays comes from the request ({field_}), and is never compared with the person who is logged in. "
                    "Anybody with a login can name somebody else's account.",
                    "Take the account from the logged-in person, or refuse when it does not belong to them.")
    return None


def _twice(door: dict, trace: Trace) -> Risk | None:
    if LOCK.search("\n".join(trace.text)):
        return None
    for debit in trace.debits:
        if not debit.stored or debit.guarded or not (debit.subtracts or trace.checks_balance):
            continue
        return Risk("twice", door["address"], debit.file, debit.line,
                    "The balance is read, checked and then changed, and nothing makes a second request wait. "
                    "Two requests at the same moment can both pass the check and spend the same money." if trace.checks_balance else
                    "The balance is read and written back, and nothing makes a second request wait. "
                    "Of two requests at the same moment, one can overwrite the other, so money is spent but not taken off.",
                    "Lock the row while it is read (with_for_update or SELECT ... FOR UPDATE), or let one UPDATE both check and subtract.")
    return None


def find(project: Project, rules: policy.Policy, doors: list[dict]) -> list[dict]:
    services, _, _ = builder._services(project)
    codes: dict[str, Tracer] = {}
    out: list[Risk] = []
    logins = {name for name, kind in rules.guards.items() if kind == "authentication"}
    for door in doors:
        service = services.get(door["services"][0])
        if service is None:
            continue
        root = rules.code.get(service.name.removesuffix(" (kubernetes)"), service.code) or "."
        if root not in codes:
            service.code = root
            codes[root] = Tracer(Code(project, service), logins)
        tracer = codes[root]
        module = next((m for m in tracer.code.modules.values() if m.file == door["file"]), None)
        is_tool = door["address"].startswith(f"{agents.METHOD} ")
        spot = ((None, t.func.node) if (t := tool_at(tracer.code, module, door["line"])) else None) if is_tool else \
            _route_call(module, door["line"]) if module else None
        if spot is None or spot[1] is None:
            continue
        trace = tracer.door(Func(module, spot[1], f"{module.file}:{spot[1].name}:{spot[1].lineno}"), door["path"])
        if trace.lost:
            continue
        out += [risk for risk in (_owner(door, trace), _twice(door, trace)) if risk]
    return [r.to_dict() for r in out]
