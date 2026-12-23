"""Decides whether code really is a guard: can it refuse, on every path, for the right reason?

The central idea is `known(test, outcome)`: if this test came out True (or False),
how sure are we that the guard's condition holds? A guard function is confirmed only
when every way of leaving it normally happens after such a test.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from .model import AMOUNT_LIMIT, APPROVAL, AUTHENTICATION, MAYBE, NO, SERVICE_KEY, YES, Loc
from . import binding, flask
from .pycode import CONFIG, RUNTIME, Client, Code, External, Func, Hidden, Instance, Module, Scope, hidden
from .services import Setting

PARAM, OUTSIDE = "param", "outside"
TOKEN_READERS = {"jwt.decode", "jose.jwt.decode"}  # they raise when the signature is wrong
AMOUNT_NAME = re.compile(r"amount|ammount|monto|importe|montant|betrag|quantia|(?<!balance)_(cents|minor|centavos|paise)$")
# Library code that only transforms its input. It proves nothing about who is asking.
PURE = ("re.", "json.", "base64.", "logging.", "math.", "time.", "datetime.", "typing.", "uuid.", "string.")
QUIET = ("logging", "logger", "structlog", "fastapi", "starlette", "flask.", "quart.", "werkzeug.", "print", "warnings", "time", "datetime", "json", "re.")
BUILTINS = {"len", "str", "int", "bool", "float", "print", "isinstance", "repr", "sorted", "list", "dict", "set",
            "tuple", "min", "max", "abs", "sum", "any", "all", "getattr", "hasattr", "type"}
BAD_STATES = {"pending", "rejected", "denied", "missing", "expired", "cancelled", "canceled", "new", "draft"}
GOOD_STATES = {"approved", "accepted", "granted", "authorised", "authorized", "yes", "ok"}
_OPPOSITE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
             ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}


@dataclass
class Frame:
    """What is known about local names at one point in a function."""

    scope: Scope
    origins: dict[str, frozenset[str]] = field(default_factory=dict)
    aliases: dict[str, ast.expr] = field(default_factory=dict)
    amounts: dict[str, bool] = field(default_factory=dict)
    terms: dict[str, str] = field(default_factory=dict)  # where in the request a value came from
    models: dict[str, tuple[str, ...]] = field(default_factory=dict)
    shown: dict[int, dict[str, str | None]] = field(default_factory=dict)  # what a person was shown, when they were asked. 0: at the start

    def copy(self) -> "Frame":
        scope = Scope(self.scope.code, self.scope.module, dict(self.scope.local), self.scope.used)
        return Frame(scope, dict(self.origins), dict(self.aliases), dict(self.amounts), dict(self.terms), self.models, dict(self.shown))


@dataclass
class Verdict:
    level: int
    reason: str = ""
    loc: Loc | None = None
    keys: tuple[Setting, ...] = ()
    about: tuple[tuple[str, str | None], ...] = ()  # which request values were checked


def last_word(node: ast.expr) -> str:
    """The most specific name in an expression: body.amount_paise -> amount_paise."""
    if isinstance(node, ast.Attribute):
        return node.attr.lower()
    if isinstance(node, ast.Name):
        return node.id.lower()
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return str(node.slice.value).lower()
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
                and isinstance(node.args[0], ast.Constant):
            return str(node.args[0].value).lower()
        if isinstance(node.func, ast.Name) and node.func.id in ("int", "float", "Decimal", "abs", "round") and node.args:
            return last_word(node.args[0])
        return last_word(node.func)
    return ""


class GuardReader:
    def __init__(self, code: Code, max_amount: int, claims: dict[str, str]):
        self.code, self.max_amount, self.claims = code, max_amount, claims
        self.holds = None  # built-in approvals of agent libraries, set by Flow
        self._stack: list[str] = []
        self._proving: list[str] = []
        self._answers: dict[tuple, tuple] = {}

    # -- where does a value come from? ------------------------------------
    def origins(self, node: ast.expr | None, frame: Frame) -> frozenset[str]:
        if node is None or isinstance(node, ast.Constant):
            return frozenset()
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)) and (known := self._flask(node, frame)):
            return known
        if isinstance(node, ast.Name):
            if node.id in frame.origins:
                return frame.origins[node.id]
            if node.id in BUILTINS or node.id in ("True", "False", "None"):
                return frozenset()
            return frozenset({OUTSIDE})
        if isinstance(node, ast.Call):
            out: frozenset[str] = frozenset()
            for arg in [*node.args, *(k.value for k in node.keywords)]:
                out |= self.origins(arg.value if isinstance(arg, ast.Starred) else arg, frame)
            target = frame.scope.eval(node.func)
            if isinstance(target, Func):
                return out | self._return_origins(target)
            if isinstance(target, External):
                return out if (target.name + ".").startswith(PURE) else out | {OUTSIDE}
            if isinstance(node.func, ast.Attribute):
                return out | self.origins(node.func.value, frame)
            return out | self.origins(node.func, frame)
        out = frozenset()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                out |= self.origins(child, frame)
        return out

    def _flask(self, node: ast.expr, frame: Frame) -> frozenset[str]:
        """Flask hands over the request through objects that are imported, not through parameters."""
        source = flask.source_of(node, frame.scope)
        if source == "request":
            return frozenset({PARAM})
        if source in ("session", "user"):  # signed by the server, or looked up by a library: a caller cannot make it up
            return frozenset({PARAM, OUTSIDE})
        if source == "g":
            field = next((n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "g"), "")
            key = f"g.{field}"
            if not field or key in self._stack:
                return frozenset({OUTSIDE})
            self._stack.append(key)
            try:
                found: frozenset[str] = frozenset()
                for func, value, module in flask.g_values(self.code, field):
                    inner = self.frame(Func(module, func, f"{module.file}:{func.name}:{func.lineno}"))
                    for step in ast.walk(func):
                        if isinstance(step, ast.Assign):
                            self.assign(step.targets, step.value, inner)
                    found |= self.origins(value, inner)
                return found or frozenset({OUTSIDE})
            finally:
                self._stack.pop()
        return frozenset()

    def _return_origins(self, func: Func) -> frozenset[str]:
        if func.id in self._stack or len(self._stack) > 20:
            return frozenset()
        self._stack.append(func.id)
        try:
            frame = self.frame(func)
            # What the caller passes in is added at the call. What is left is what the helper gets by itself,
            # and in Flask that can be the request.
            frame.origins = {name: origin - {PARAM} for name, origin in frame.origins.items()}
            found: frozenset[str] = frozenset()
            for node in ast.walk(func.node):
                if isinstance(node, ast.Assign):
                    self.assign(node.targets, node.value, frame)
                if isinstance(node, ast.Return) and node.value is not None:
                    found |= self.origins(node.value, frame)
            return found
        finally:
            self._stack.pop()

    # -- frames -----------------------------------------------------------
    def frame(self, func: Func, call: ast.Call | None = None, caller: Frame | None = None) -> Frame:
        """Names at the start of a function, using the call's arguments when known."""
        frame = Frame(Scope(self.code, func.module, {}, caller.scope.used if caller else []))
        args = func.node.args
        names = [a.arg for a in args.posonlyargs + args.args]
        if names and names[0] in ("self", "cls"):
            frame.origins[names[0]] = frozenset({OUTSIDE})
            frame.scope.local[names[0]] = func.owner or RUNTIME
            names = names[1:]
        place = Scope(self.code, func.module)
        notes = {a.arg: found for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]
                 if (found := place.declared(a.annotation))}
        given: dict[str, ast.expr] = {}
        if call is not None:
            given.update(zip(names, call.args))
            given.update({k.arg: k.value for k in call.keywords if k.arg})
        defaults = dict(zip(names[len(names) - len(args.defaults):], args.defaults)) if args.defaults else {}
        defaults.update({a.arg: d for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None})
        for extra in (args.vararg, args.kwarg):  # def checked(*args, **kwargs): everything the caller sent
            if extra is not None:
                frame.scope.local[extra.arg], frame.origins[extra.arg] = RUNTIME, frozenset({PARAM})
        for name in [*names, *(a.arg for a in args.kwonlyargs)]:
            frame.scope.local[name] = RUNTIME
            frame.origins[name] = frozenset({PARAM})
            if caller is None and call is None:
                frame.terms[name] = name
            elif caller is not None and name in given and (came := binding.term(given[name], caller)):
                frame.terms[name] = came
            if name in given and caller is not None:
                frame.scope.local[name] = caller.scope.eval(given[name])
                frame.origins[name] = self.origins(given[name], caller)
                frame.amounts[name] = self.is_amount(given[name], caller)
            elif call is not None and name in defaults:
                frame.scope.local[name] = Scope(self.code, func.module).eval(defaults[name])
            if frame.scope.local[name] is RUNTIME and name in notes:
                frame.scope.local[name] = notes[name]
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            if arg.arg in frame.terms and (fields := binding.model_fields(arg.annotation, frame.scope)):
                frame.models[frame.terms[arg.arg]] = fields
        if caller is not None:
            frame.models = {**caller.models, **frame.models}
        if caller is None and call is None:
            frame.shown[0] = dict(frame.terms)
        for extra in (args.vararg, args.kwarg):
            if extra:
                frame.scope.local[extra.arg] = RUNTIME
                frame.origins[extra.arg] = frozenset({PARAM})
        return frame

    def assign(self, targets: list[ast.expr], value: ast.expr, frame: Frame) -> None:
        if isinstance(value, (ast.Tuple, ast.List)):
            for target in targets:
                if isinstance(target, (ast.Tuple, ast.List)) and len(target.elts) == len(value.elts) \
                        and not any(isinstance(n, ast.Starred) for n in [*target.elts, *value.elts]):
                    before = frame.copy()  # a, b = b, a reads both sides first
                    for one, part in zip(target.elts, value.elts):
                        step = before.copy()
                        self.assign([one], part, step)
                        for node in ast.walk(one):
                            if isinstance(node, ast.Name):
                                for new, old in ((step.scope.local, frame.scope.local), (step.origins, frame.origins),
                                                 (step.aliases, frame.aliases), (step.amounts, frame.amounts),
                                                 (step.terms, frame.terms)):
                                    old.pop(node.id, None)
                                    if node.id in new:
                                        old[node.id] = new[node.id]
                    return
        if self.holds is not None:
            self.holds.remember(value, frame)
        result, origins = frame.scope.eval(value), self.origins(value, frame)
        amount = self.is_amount(value, frame)
        came = binding.term(value, frame)
        for target in targets:
            for node in ast.walk(target):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    plain = node is target
                    frame.scope.local[node.id] = result if plain else RUNTIME
                    frame.origins[node.id] = origins
                    frame.aliases.pop(node.id, None)
                    frame.amounts.pop(node.id, None)
                    frame.terms.pop(node.id, None)
                    if plain and came:
                        frame.terms[node.id] = came
                    # An alias stays valid only while it does not mention itself.
                    if plain and not any(isinstance(n, ast.Name) and n.id == node.id for n in ast.walk(value)):
                        frame.aliases[node.id] = value.value if isinstance(value, ast.Await) else value
                    if plain and amount:
                        frame.amounts[node.id] = True

    def is_amount(self, node: ast.expr, frame: Frame) -> bool:
        if isinstance(node, ast.Name) and node.id in frame.amounts:
            return frame.amounts[node.id]
        return AMOUNT_NAME.search(last_word(node)) is not None

    # -- what does a test prove? ------------------------------------------
    def known(self, kind: str, test: ast.expr, outcome: bool, frame: Frame, inline: bool = False) -> Verdict:
        if isinstance(test, ast.Await):
            return self.known(kind, test.value, outcome, frame, inline)
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self.known(kind, test.operand, not outcome, frame, inline)
        if isinstance(test, ast.Compare) and len(test.ops) > 1:
            lefts = [test.left, *test.comparators[:-1]]
            parts = [ast.copy_location(ast.Compare(a, [op], [b]), test)
                     for a, op, b in zip(lefts, test.ops, test.comparators)]
            test = ast.copy_location(ast.BoolOp(ast.And(), parts), test)
        if isinstance(test, ast.BoolOp):
            is_and = isinstance(test.op, ast.And)
            live = []
            for part in test.values:
                truth = frame.scope.truth(part)
                if hidden(truth):
                    live.append((part, truth))
                elif truth is not is_and:  # this part alone decides the result
                    return Verdict(NO, "part of the condition is fixed by the settings", self._loc(test, frame))
            found = [
                Verdict(MAYBE, "part of the condition is decided outside the project", self._loc(test, frame))
                if truth is CONFIG and is_and is not outcome
                else self.known(kind, part, outcome, frame, inline)
                for part, truth in live
            ]
            if not found:
                return Verdict(NO)
            # All parts true (and) or all false (or): one proof is enough. Otherwise every part must prove it.
            pick = max if is_and is outcome else min
            return pick(found, key=lambda v: v.level)
        if isinstance(test, ast.Name) and test.id in frame.aliases:
            alias = frame.aliases[test.id]
            if not isinstance(alias, ast.Name) or alias.id != test.id:
                return self.known(kind, alias, outcome, frame, inline)
        return self._leaf(kind, test, outcome, frame, inline)

    @staticmethod
    def _loc(node: ast.AST, frame: Frame) -> Loc:
        return Loc(frame.scope.module.file, getattr(node, "lineno", 1))

    def _leaf(self, kind: str, node: ast.expr, outcome: bool, frame: Frame, inline: bool) -> Verdict:
        loc = self._loc(node, frame)
        if inline and self.holds is not None and kind in (AMOUNT_LIMIT, APPROVAL) and (reply := self.holds.reply(kind, node, outcome, frame, self)):
            return reply
        if isinstance(node, ast.Call):
            target = frame.scope.eval(node.func)
            if isinstance(target, Func):
                claimed = self.claims.get(target.name) == kind
                if inline and not claimed and kind != AMOUNT_LIMIT:
                    return Verdict(NO)
                verdict = self.returns(kind, target, outcome, node, frame)
                if claimed and kind == APPROVAL and verdict.level == YES:
                    verdict.about = binding.arguments(target, node, frame)
                return verdict
            if inline and isinstance(target, External) and self.claims.get(target.name.rsplit(".", 1)[-1]) == kind:
                return Verdict(MAYBE, "its source code is not in the project", loc)
        if kind == AMOUNT_LIMIT:
            return self._amount(node, outcome, frame)
        if inline and not (kind == AUTHENTICATION and flask.is_login_test(node, frame.scope)):
            return Verdict(NO)
        if isinstance(node, ast.Compare):
            op = type(node.ops[0])
            op = op if outcome else _OPPOSITE[op]
            sides = [node.left, node.comparators[0]]
            nothing = any(isinstance(s, ast.Constant) and s.value in (None, "", False) for s in sides)
            fixed = next((s.value for s in sides if isinstance(s, ast.Constant)), None)
            if nothing and op in (ast.Eq, ast.NotEq, ast.Is, ast.IsNot):
                # "is not None" says the same as a plain truth test on the other side.
                other = sides[0] if isinstance(sides[1], ast.Constant) else sides[1]
                if op in (ast.Eq, ast.Is):
                    return Verdict(NO, "it does not refuse a missing value", loc)
                if isinstance(other, ast.Name) and other.id in frame.aliases:
                    other = frame.aliases[other.id]
                return self._truthy(kind, other, frame, loc)
            if op not in (ast.Eq, ast.In, ast.Is):
                return Verdict(NO, "it only refuses some values and lets the rest through", loc)
            origins = self.origins(sides[0], frame) | self.origins(sides[1], frame)
            verdict = self._both(kind, origins, loc)
            if verdict.level == YES and kind == APPROVAL and fixed is not None and fixed is not True:
                word = str(fixed).lower()
                if word in BAD_STATES:
                    return Verdict(NO, f'it accepts the state "{fixed}"', loc)
                if word not in GOOD_STATES:
                    return Verdict(MAYBE, "Jagrith cannot tell that this value means approved", loc)
            if verdict.level == YES:
                verdict.keys = self._keys(sides, frame)
            return verdict
        if not outcome:
            return Verdict(NO, "it does not refuse a missing value", loc)
        return self._truthy(kind, node, frame, loc)

    def _keys(self, sides: list[ast.expr], frame: Frame) -> tuple[Setting, ...]:
        used: list[Setting] = []
        for side in sides:
            for node in ast.walk(side):
                if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
                    if isinstance(node, ast.Name) and node.id in frame.aliases:
                        node = frame.aliases[node.id]
                    Scope(self.code, frame.scope.module, dict(frame.scope.local), used).eval(node)
        return tuple(dict.fromkeys(used))

    @staticmethod
    def _both(kind: str, origins: frozenset[str], loc: Loc) -> Verdict:
        if {PARAM, OUTSIDE} <= origins:
            return Verdict(YES, loc=loc)
        if PARAM in origins:
            return Verdict(NO, "it only looks at what the caller sent and compares it with nothing trusted", loc)
        return Verdict(NO, "it does not look at the request", loc)

    def _truthy(self, kind: str, node: ast.expr, frame: Frame, loc: Loc) -> Verdict:
        if isinstance(node, ast.Await):
            node = node.value
        target = frame.scope.eval(node.func) if isinstance(node, ast.Call) else None
        if isinstance(target, Func):
            return self.returns(kind, target, True, node, frame)
        verdict = self._both(kind, self.origins(node, frame), loc)
        if verdict.level != YES:
            return verdict
        if isinstance(node, ast.Call):
            verdict.keys = self._keys(list(node.args), frame)
        if kind == APPROVAL and "approv" not in last_word(node) and "compare_digest" not in ast.unparse(node):
            return Verdict(MAYBE, "it only checks that a record exists, not that it was approved", loc)
        return verdict

    def _amount(self, node: ast.expr, outcome: bool, frame: Frame) -> Verdict:
        loc = self._loc(node, frame)
        if not isinstance(node, ast.Compare):
            return Verdict(NO)
        op = type(node.ops[0])
        op = op if outcome else _OPPOSITE[op]
        left, right = node.left, node.comparators[0]
        if op in (ast.Lt, ast.LtE):
            amount, bound = left, right
        elif op in (ast.Gt, ast.GtE):
            amount, bound = right, left
        else:
            return Verdict(NO)
        if not self.is_amount(amount, frame):
            scaled = any(self.is_amount(n, frame) for n in ast.walk(amount) if isinstance(n, ast.expr))
            if scaled and not isinstance(amount, ast.Constant):
                return Verdict(MAYBE, "the amount is changed before it is compared", loc)
            return Verdict(NO, "it does not compare the payout amount", loc)
        if PARAM not in self.origins(amount, frame):
            return Verdict(NO, "it does not compare the requested amount", loc)
        used: list[Setting] = []
        limit = Scope(self.code, frame.scope.module, frame.scope.local, used).eval(bound)
        where = used[-1].loc if used else loc
        if type(limit) is int:
            if limit <= self.max_amount:
                return Verdict(YES, loc=where, about=(("amount", binding.term(amount, frame)),))
            return Verdict(NO, f"its limit of {rupees(limit)} is above the policy limit of "
                               f"{rupees(self.max_amount)}", where)
        if isinstance(limit, Hidden) and self.origins(bound, frame) == {PARAM}:
            return Verdict(NO, "the caller chooses the limit", loc)
        return Verdict(MAYBE, "the size of the limit cannot be read from the project", where)

    # -- whole functions --------------------------------------------------
    def returns(self, kind: str, func: Func, outcome: bool, call: ast.Call | None, caller: Frame | None) -> Verdict:
        """If func gives back a true (or false) value, is the guard's condition proven?"""
        if func.id in self._proving or len(self._proving) > 20:  # return check(...) inside check itself
            return Verdict(MAYBE, "the check calls itself", func.loc)
        self._proving.append(func.id)
        try:
            return self._only_declared(self._returns(kind, func, outcome, call, caller), func)
        finally:
            self._proving.pop()

    @staticmethod
    def _only_declared(verdict: Verdict, func: Func) -> Verdict:
        if verdict.level == YES and func.owner is not None and func.owner.declared:
            return Verdict(MAYBE, "it is known only by its declared class, and another could be handed in", func.loc)
        return verdict

    def _returns(self, kind: str, func: Func, outcome: bool, call: ast.Call | None, caller: Frame | None) -> Verdict:
        exits = self._exits(kind, func, call, caller)
        if exits is None:
            return Verdict(MAYBE, "the check calls itself", func.loc)
        relevant = []
        for level, expr, frame, loc in exits:
            truth = False if expr is None else frame.scope.truth(expr)
            if not hidden(truth) and truth is not outcome:
                continue
            proof = Verdict(NO, "it always gives the same answer", loc)
            if expr is not None and hidden(truth):
                proof = self.known(kind, expr, outcome, frame)
            relevant.append(max((level, proof), key=lambda v: v.level))
        return self._weakest(relevant, func)

    def confirm(self, kind: str, func: Func, call: ast.Call | None = None, caller: Frame | None = None) -> Verdict:
        """Does calling func always refuse when the guard's condition is not met?"""
        return self._only_declared(self._confirm(kind, func, call, caller), func)

    def _confirm(self, kind: str, func: Func, call: ast.Call | None, caller: Frame | None) -> Verdict:
        if call is not None and caller is not None and (call.args or call.keywords):
            values = [caller.scope.eval(a) for a in [*call.args, *(k.value for k in call.keywords)]]
            if all(isinstance(v, (str, int, float, bool)) and not hidden(v) for v in values):
                return Verdict(NO, "it is always called with the same fixed value", self._loc(call, caller))
        exits = self._exits(kind, func, call, caller)
        if exits is None:
            return Verdict(MAYBE, "the check calls itself", func.loc)
        return self._weakest([e[0] for e in exits], func)

    @staticmethod
    def _weakest(found: list[Verdict], func: Func) -> Verdict:
        if not found:
            return Verdict(YES, loc=func.loc)
        worst = min(found, key=lambda v: v.level)
        if worst.level == YES:
            keys = tuple(dict.fromkeys(k for v in found for k in v.keys))
            about = next((v.about for v in found if v.about), ())
            return Verdict(YES, "", found[0].loc, keys, about)
        return Verdict(worst.level, worst.reason or "it can finish without refusing anything", worst.loc or func.loc)

    def _exits(self, kind, func, call, caller):
        if func.id in self._stack or len(self._stack) > 20:
            return None
        frame = self.frame(func, call, caller)
        # The same helper is often judged again with the same knowledge, so remember the answer.
        key = (kind, func.id, id(func.node), id(func.owner), id(call), tuple(self._stack), tuple(self._proving), self.code.request, _known(frame))
        mark, alive = len(frame.scope.used), (call, func, list(frame.scope.local.values()))
        if key in self._answers:
            exits, used, _ = self._answers[key]
            frame.scope.used.extend(used)
            return exits
        self._stack.append(func.id)
        try:
            start = Verdict(NO, "it can finish without refusing anything", func.loc)
            start = self._depends(kind, func, frame, start)
            exits: list = []
            end = self._walk(kind, func.node.body, frame, start, exits)
            if end is not None:
                exits.append((end[0], None, end[1], Loc(func.module.file, func.node.body[-1].lineno)))
            self._answers[key] = exits, frame.scope.used[mark:], alive  # kept, so that no id is given to something else
            return exits
        finally:
            self._stack.pop()

    def _depends(self, kind: str, func: Func, frame: Frame, level: Verdict) -> Verdict:
        scope = Scope(self.code, func.module)
        for name, target_node, module in dependencies(func.node, scope):
            target = Scope(self.code, module).eval(target_node)
            if isinstance(target, Func) and target.id in self.code.overrides:
                continue
            if isinstance(target, Func):
                level = self._raise(level, self.confirm(kind, target))
                if name:
                    frame.aliases[name] = ast.copy_location(ast.Call(target_node, [], []), target_node)
                    frame.origins[name] = frozenset({PARAM}) | self._return_origins(target)
            elif isinstance(target, External) and kind != AMOUNT_LIMIT:
                level = self._raise(level, Verdict(MAYBE, "its source code is not in the project", func.loc))
        return level

    @staticmethod
    def _raise(old: Verdict, new: Verdict) -> Verdict:
        if new.level > old.level:
            return new
        return new if new.level == old.level == NO and new.reason else old

    def _walk(self, kind: str, body: list[ast.stmt], frame: Frame, level: Verdict, exits: list):
        """Returns (level, frame) when the end of the block can be reached, else None."""
        for stmt in body:
            if isinstance(stmt, ast.Return) and flask.is_abort(stmt.value, frame.scope):
                return None
            if isinstance(stmt, ast.Return):
                if stmt.value is not None:
                    level = self._calls(kind, stmt.value, frame, level)
                exits.append((level, stmt.value, frame, self._loc(stmt, frame)))
                return None
            if isinstance(stmt, ast.Raise) or isinstance(stmt, ast.Expr) and flask.is_abort(stmt.value, frame.scope):
                return None
            if isinstance(stmt, (ast.Break, ast.Continue)):
                return level, frame
            if isinstance(stmt, ast.Expr):
                level = self._calls(kind, stmt.value, frame, level)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
                level = self._calls(kind, stmt.value, frame, level)
                self.assign(stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target], stmt.value, frame)
            elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
                frame.scope.local[stmt.target.id] = RUNTIME
                frame.aliases.pop(stmt.target.id, None)
            elif isinstance(stmt, ast.Assert):
                proof = self.known(kind, stmt.test, True, frame)
                if proof.level == YES:
                    proof = Verdict(MAYBE, "it uses assert, which Python can be told to skip", self._loc(stmt, frame))
                level = self._raise(level, proof)
            elif isinstance(stmt, ast.If):
                level = self._calls(kind, stmt.test, frame, level)
                before = len(frame.scope.used)
                truth = frame.scope.truth(stmt.test)
                if not hidden(truth):
                    count = len(exits)
                    after = self._walk(kind, stmt.body if truth else stmt.orelse, frame, level, exits)
                    if used := frame.scope.used[before:]:
                        # Point at the setting that opened this way out.
                        for i in range(count, len(exits)):
                            if exits[i][0].level == NO:
                                old = exits[i]
                                exits[i] = (Verdict(NO, f"the setting {used[-1].source} switches it off",
                                                    used[-1].loc), *old[1:])
                    if after is None:
                        return None
                    level, frame = after
                    continue
                ends = []
                for outcome, block in ((True, stmt.body), (False, stmt.orelse)):
                    proof = self._raise(level, self.known(kind, stmt.test, outcome, frame))
                    if truth is CONFIG and proof.level == NO:
                        proof = Verdict(MAYBE, "a setting outside the project can switch it off", self._loc(stmt, frame))
                        own = self._walk(kind, block, frame.copy(), level, [])
                        if own is not None and own[0].level > MAYBE:
                            proof = level
                    if end := self._walk(kind, block, frame.copy(), proof, exits):
                        ends.append(end)
                if not ends:
                    return None
                level = min((e[0] for e in ends), key=lambda v: v.level)
                frame = self._join([e[1] for e in ends])
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                inner = frame.copy()
                proof = level
                if isinstance(stmt, ast.While):
                    proof = self._raise(level, self.known(kind, stmt.test, True, frame))
                else:
                    self.assign([stmt.target], stmt.iter, inner)
                    for node in ast.walk(stmt.target):
                        if isinstance(node, ast.Name):
                            inner.scope.local[node.id] = RUNTIME
                            inner.aliases.pop(node.id, None)
                self._walk(kind, stmt.body, inner, proof, exits)
                frame = self._join([frame, inner])
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                outside = level if swallows(stmt, frame.scope) else None
                for item in stmt.items:
                    level = self._calls(kind, item.context_expr, frame, level)
                    if item.optional_vars is not None:
                        self.assign([item.optional_vars], item.context_expr, frame)
                after = self._walk(kind, stmt.body, frame, level, exits)
                if outside is not None:
                    level = Verdict(outside.level, "suppress() swallows its refusal", self._loc(stmt, frame))
                    continue
                if after is None:
                    return None
                level, frame = after
            elif isinstance(stmt, ast.Try):
                # `finally` also runs while a refusal is on its way out, and a return there cancels it.
                self._walk(kind, stmt.finalbody, frame.copy(), level, exits)
                ends = []
                own = self._walk(kind, stmt.body, frame.copy(), level, exits)
                if own and (own := self._walk(kind, stmt.orelse, own[1], own[0], exits)):
                    ends.append(own)
                for handler in stmt.handlers:
                    swallowed = Verdict(level.level, "an except block swallows its refusal",
                                        self._loc(handler, frame)) if level.level == NO else level
                    if end := self._walk(kind, handler.body, frame.copy(), swallowed, exits):
                        ends.append(end)
                if not ends:
                    return None
                level = min((e[0] for e in ends), key=lambda v: v.level)
                after = self._walk(kind, stmt.finalbody, self._join([e[1] for e in ends]), level, exits)
                if after is None:
                    return None
                level, frame = after
            elif isinstance(stmt, ast.Match):
                ends = [(level, frame)]
                for case in stmt.cases:
                    if end := self._walk(kind, case.body, frame.copy(), level, exits):
                        ends.append(end)
                level = min((e[0] for e in ends), key=lambda v: v.level)
        return level, frame

    def _checks_token(self, node: ast.Call, frame: Frame) -> bool:
        """jwt.decode(token, SECRET) raises unless somebody with the secret signed it. Not when that is switched off."""
        text = " ".join(ast.unparse(k) for k in node.keywords)
        key = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "key"), None)
        return bool(node.args) and key is not None and PARAM in self.origins(node.args[0], frame) and PARAM not in self.origins(key, frame) \
            and not (isinstance(key, ast.Constant) and not key.value) and "verify" not in text and "options" not in text \
            and not any(k.arg is None for k in node.keywords)

    def _calls(self, kind: str, expr: ast.expr, frame: Frame, level: Verdict) -> Verdict:
        """Calls that may refuse by raising an error of their own."""
        awaited = {id(n.value) for n in ast.walk(expr) if isinstance(n, ast.Await)}
        for node in ast.walk(expr):
            if not isinstance(node, ast.Call):
                continue
            target = frame.scope.eval(node.func)
            if isinstance(target, Func):
                if not (isinstance(target.node, ast.AsyncFunctionDef) and id(node) not in awaited):
                    level = self._raise(level, self.confirm(kind, target, node, frame))
            elif isinstance(target, External) and target.name in TOKEN_READERS and kind == AUTHENTICATION and self._checks_token(node, frame):
                level = self._raise(level, Verdict(YES, loc=self._loc(node, frame)))
            elif isinstance(target, External) and not target.name.startswith(QUIET) and kind != AMOUNT_LIMIT:
                if PARAM in self.origins(node, frame) and "compare_digest" not in target.name:
                    level = self._raise(level, Verdict(
                        MAYBE, f"it relies on {target.name}, whose source code is not in the project",
                        self._loc(node, frame)))
        return level

    @staticmethod
    def _join(frames: list[Frame]) -> Frame:
        out = frames[0].copy()
        for other in frames[1:]:
            for name in set(out.scope.local) | set(other.scope.local):
                if out.scope.local.get(name, RUNTIME) != other.scope.local.get(name, RUNTIME):
                    out.scope.local[name] = RUNTIME
            for name in set(out.origins) | set(other.origins):
                out.origins[name] = out.origins.get(name, frozenset()) | other.origins.get(name, frozenset())
            for name in list(out.terms):
                if other.terms.get(name) != out.terms[name]:
                    del out.terms[name]
            for name in list(out.aliases):
                if other.aliases.get(name) is not out.aliases[name]:
                    del out.aliases[name]
        return out


def _known(frame: Frame) -> tuple:
    """Everything a function's answer can depend on when it starts, in a form that can be compared."""
    def plain(value: object) -> object:
        if isinstance(value, (tuple, list)):
            return tuple(plain(v) for v in value)
        if isinstance(value, dict):
            return tuple((plain(k), plain(v)) for k, v in value.items())
        return (type(value).__name__, value) if isinstance(value, (str, int, float, bool, type(None))) else id(value)

    return (tuple((k, plain(v)) for k, v in frame.scope.local.items()), tuple(frame.origins.items()),
            tuple(frame.amounts.items()), tuple(frame.terms.items()), tuple(frame.models.items()))


def swallows(stmt: ast.With | ast.AsyncWith, scope: Scope) -> bool:
    """with contextlib.suppress(...): errors raised inside disappear."""
    for item in stmt.items:
        if isinstance(item.context_expr, ast.Call):
            target = scope.eval(item.context_expr.func)
            if isinstance(target, External) and target.name == "contextlib.suppress":
                return True
    return False


def rupees(paise: int) -> str:
    """Indian grouping: 5000000 paise -> Rs 50,000."""
    whole, rest = divmod(abs(paise), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if paise < 0 else "") + "Rs " + ",".join([*groups, tail]) + (f".{rest:02d}" if rest else "")


def dependencies(node: ast.FunctionDef | ast.AsyncFunctionDef, scope: Scope) -> list[tuple[str, ast.expr, Module]]:
    """[(parameter name, what it depends on, the file that says so)] in the order FastAPI resolves them."""
    args = node.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    found = []
    for arg, default in [*zip(positional, defaults), *zip(args.kwonlyargs, args.kw_defaults)]:
        options = [(default, scope)]
        note, place = arg.annotation, scope
        for _ in range(5):  # CurrentUser = Annotated[User, Depends(...)], perhaps in another file
            if not isinstance(note, ast.Name):
                break
            if not isinstance(named := place.code.lookup(place.module, note.id), tuple) \
                    or any(named[0].constants.get(n) is named[1] for n in named[0].changing):  # set twice: not trusted
                break
            place, note = Scope(place.code, named[0]), named[1]
        if isinstance(note, ast.Subscript) and isinstance(note.slice, ast.Tuple):
            options += [(option, place) for option in note.slice.elts[1:]]
        for option, where in options:
            if (target := depends_on(option, where)) is not None:
                found.append((arg.arg, target, where.module))
    return found


def depends_on(node: ast.expr | None, scope: Scope) -> ast.expr | None:
    if isinstance(node, ast.Name):
        found = scope.code.lookup(scope.module, node.id)
        node = found[1] if isinstance(found, tuple) else node
    if isinstance(node, ast.Call):
        target = scope.eval(node.func)
        if isinstance(target, External) and target.name.rsplit(".", 1)[-1] in ("Depends", "Security"):
            if node.args:
                return node.args[0]
            return next((k.value for k in node.keywords if k.arg == "dependency"), None)
    return None
