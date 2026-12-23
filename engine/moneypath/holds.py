"""Built-in approvals of agent libraries: does a person really have to say yes before a tool runs?

Two questions, and both answers must be good:

  1. Is the call held?    needs_approval=True holds every call, needs_approval=big only some, interrupt() where it is written.
  2. Who then says yes?   A person at the keyboard counts. A program that approves its own question, another AI, or one yes
                          that covers all later payments does not.

What cannot be seen is never called safe: it is "not proven".
"""
from __future__ import annotations

import ast
import re

from . import binding
from .guards import AMOUNT_NAME, Verdict
from .model import AMOUNT_LIMIT, APPROVAL, AUTHENTICATION, MAYBE, NO, YES, Loc
from .pycode import CONFIG, Code, External, Func, Module, Scope, hidden

OPENAI, LANG, PYDANTIC, ADK, AGNO = "agents", "langgraph", "pydantic_ai", "google", "agno"
# The setting that makes a library hold a tool.
SETTINGS = {OPENAI: "needs_approval", PYDANTIC: "requires_approval", ADK: "require_confirmation", AGNO: "requires_confirmation"}
ASKS = {"langgraph.types.interrupt": LANG}  # calls that stop, and give back what the person answered
PERSON = re.compile(r"^(click\.(confirm|prompt)|typer\.(confirm|prompt)|rich\.prompt\.\w+\.ask|questionary\.\w+|inquirer\.prompt)$")
RUNS = {"run", "run_sync", "run_streamed", "run_stream", "arun", "invoke", "ainvoke", "stream", "astream", "create", "parse", "complete", "generate", "generate_content", "predict", "kickoff"}
WAITING = {"interruptions", "interrupts", "approvals", "active_requirements", "tools_requiring_confirmation", "requirements"}
YES_WORDS = {"approve", "approved", "accept", "accepted", "yes", "y", "ok", "true", "confirm", "confirmed", "allow", "allowed"}
NO_WORDS = {"reject", "rejected", "deny", "denied", "no", "n", "false", "decline", "declined", "cancel", "cancelled", "respond", "ignore"}
PLAIN = {"lower", "upper", "strip", "casefold", "startswith", "endswith", "get", "to_state", "get_interruptions", "items", "values", "keys"}
ROUTES = {"get", "post", "put", "patch", "delete", "route", "api_route", "websocket"}
_TESTS = re.compile(r"(^|/)(tests?/|test_[^/]*$|[^/]*_test\.py$|conftest\.py$)")

SELF = "the program answers its own question, so nobody is asked"
STICKY = "one yes also covers every later payment, whatever its amount"
OTHER_AI = "another AI gives the answer, not a person"


def uses(module: Module, library: str) -> bool:
    roots = {source.split(".")[0] for source, _ in [*module.imports.values(), *module.inner_imports.values()]}
    return library in roots or library == LANG and "langchain" in roots


def both(level: int, reason: str = "", loc: Loc | None = None) -> dict[str, Verdict]:
    return {kind: Verdict(level, reason, loc) for kind in (AMOUNT_LIMIT, APPROVAL)}


def weaker(a: dict[str, Verdict], b: dict[str, Verdict]) -> dict[str, Verdict]:
    return {kind: min(a[kind], b[kind], key=lambda v: v.level) for kind in a}


class Holds:
    def __init__(self, code: Code, max_amount: int, tools: list[Func], login=lambda func: False):
        self.code, self.max_amount = code, max_amount
        self.tools = {id(t.node) for t in tools}
        self.login = login  # does this web address ask who is calling?
        self._answers: dict[str, Verdict] = {}
        self._above: dict[str, dict[int, ast.AST]] = {}

    # -- 1. is the call held? ----------------------------------------------
    def setting(self, library: str, value: ast.expr, module: Module) -> dict[str, Verdict] | None:
        """needs_approval=<value>. None when nothing is held."""
        loc = Loc(module.file, value.lineno)
        scope = Scope(self.code, module)
        rule = scope.eval(value)
        if isinstance(value, ast.Lambda) or isinstance(rule, Func):
            held = self._rule(value if isinstance(value, ast.Lambda) else rule.node, module if isinstance(value, ast.Lambda) else rule.module, loc)
        elif hidden(rule) or isinstance(rule, External) or not isinstance(rule, (bool, int, type(None))):
            outside = rule is CONFIG
            held = both(MAYBE, "a setting outside the project can switch the approval off" if outside else "Jagrith cannot tell when a person is asked", loc)
        else:
            if not rule:
                used = f"the setting {scope.used[-1].source} switches the approval off" if scope.used else "the approval of this tool is switched off"
                return both(NO, used, scope.used[-1].loc if scope.used else loc)
            held = both(YES, "", loc)
        return self.answered(library, held)

    def answered(self, library: str, held: dict[str, Verdict] | None) -> dict[str, Verdict] | None:
        if held is None or all(v.level == NO for v in held.values()):
            return held
        who = self.answers(library)
        return weaker(held, both(who.level, who.reason, who.loc)) if who.level < YES else held

    def _rule(self, func: ast.AST, module: Module, loc: Loc) -> dict[str, Verdict] | None:
        """A function that picks which calls a person must see. True means: ask."""
        returns = [func.body] if isinstance(func, ast.Lambda) else [n.value for n in ast.walk(func) if isinstance(n, ast.Return) and n.value is not None]
        scope = Scope(self.code, module)
        if not returns or all(scope.eval(r) in (False, None) for r in returns):
            return both(NO, "the rule that picks which payments need a person never picks one", loc)
        if all(scope.eval(r) is True for r in returns):
            return both(YES, "", loc)
        level = Verdict(MAYBE, "Jagrith cannot tell which payments are shown to a person", loc)
        if len(returns) == 1:
            level = self._over(returns[0], scope, loc) or level
        few = Verdict(NO if level.level == NO else MAYBE, level.reason or "payments up to the limit go without a person", loc)
        return {AMOUNT_LIMIT: level, APPROVAL: few}

    def _over(self, test: ast.expr, scope: Scope, loc: Loc) -> Verdict | None:
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):  # any one of them is enough to ask
            found = [v for part in test.values if (v := self._over(part, scope, loc))]
            return max(found, key=lambda v: v.level) if any(v.level == YES for v in found) else None
        if not (isinstance(test, ast.Compare) and len(test.ops) == 1):
            return None
        left, right, op = test.left, test.comparators[0], type(test.ops[0])
        if op in (ast.Lt, ast.LtE):
            left, right, op = right, left, {ast.Lt: ast.Gt, ast.LtE: ast.GtE}[op]
        if op not in (ast.Gt, ast.GtE) or not AMOUNT_NAME.search(_word(left)):
            return None
        limit = scope.eval(right)
        if type(limit) is not int:
            return Verdict(MAYBE, "the size of the limit cannot be read from the project", loc)
        return Verdict(YES, "", loc) if limit <= self.max_amount else Verdict(NO, "a person is asked only above a limit that is higher than the policy allows", loc)

    # -- 2. who says yes? --------------------------------------------------
    def answers(self, library: str) -> Verdict:
        """The weakest way in which this project says yes to an open question of this library."""
        if library not in self._answers:
            found = [Verdict(YES)]
            for module in self.code.modules.values():
                if uses(module, library) and not _TESTS.search(module.file):
                    for node, value in self._yeses(library, module):
                        found.append(self._who(node, value, module))
            self._answers[library] = min(found, key=lambda v: v.level)
        return self._answers[library]

    def _yeses(self, library: str, module: Module) -> list[tuple[ast.AST, ast.expr | None]]:
        """Every place that says yes: (where, the answer when it is a value)."""
        out: list[tuple[ast.AST, ast.expr | None]] = []
        for node in module.nodes:
            if isinstance(node, ast.Call):
                words = {k.arg: k.value for k in node.keywords}
                attr = node.func.attr if isinstance(node.func, ast.Attribute) else ""
                if library == OPENAI and attr == "approve" and node.args or library == AGNO and attr == "confirm" and not node.args:
                    out.append((node, None))
                elif library == LANG and "resume" in words and isinstance(kind := self._eval(node.func, module), External) and kind.name.endswith(".Command"):
                    out.append((node, words["resume"]))
                elif library == PYDANTIC and (attr == "build_results" or _word(node.func) == "deferredtoolresults"):
                    out += [(node, words[k]) for k in ("approve_all", "approvals") if k in words]
            elif isinstance(node, ast.Assign) and library in (PYDANTIC, AGNO):
                for target in node.targets:
                    if library == PYDANTIC and isinstance(target, ast.Subscript) and _word(target.value).endswith("approvals") \
                            or library == AGNO and isinstance(target, ast.Attribute) and target.attr == "confirmed":
                        out.append((node, node.value))
            elif isinstance(node, ast.Dict) and library == ADK and any(isinstance(n, ast.Constant) and n.value == "adk_request_confirmation" for n in module.nodes):
                out += [(node, v) for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == "confirmed"]
        return [(node, value) for node, value in out if value is None or not self._refuses(value)]

    @staticmethod
    def _refuses(value: ast.expr) -> bool:
        """Written out, and nothing in it says yes. An empty or passed-on collection is judged where it is filled."""
        if isinstance(value, ast.Name) and value.id.endswith("approvals") or isinstance(value, ast.Attribute) and value.attr == "approvals":
            return True
        said = [n.value for n in ast.walk(value) if isinstance(n, ast.Constant)]
        if any(isinstance(n, (ast.Name, ast.Attribute, ast.JoinedStr)) for n in ast.walk(value)) and not (
                isinstance(value, ast.Call) and _word(value.func) == "tooldenied"):
            return False
        if isinstance(value, ast.Dict) and not value.keys or isinstance(value, ast.Call) and _word(value.func) == "tooldenied":
            return True
        return bool(said) and (said == [False] or any(str(s).lower() in NO_WORDS for s in said)) and not any(str(s).lower() in YES_WORDS for s in said)

    def _eval(self, node: ast.expr, module: Module) -> object:
        if isinstance(node, ast.Name):
            found = self.code.lookup_inner(module, node.id)
            return Scope(self.code, found[0]).eval(found[1]) if isinstance(found, tuple) else found
        return Scope(self.code, module).eval(node)

    def _parents(self, module: Module) -> dict[int, ast.AST]:
        if module.file not in self._above:
            self._above[module.file] = {id(child): node for node in module.nodes for child in ast.iter_child_nodes(node)}
        return self._above[module.file]

    def _who(self, node: ast.AST, value: ast.expr | None, module: Module) -> Verdict:
        loc = Loc(module.file, getattr(node, "lineno", 1))
        above, tests, func, child = self._parents(module), [], None, node
        while (parent := above.get(id(child))) is not None:
            if isinstance(parent, (ast.If, ast.IfExp, ast.While)) and child is not parent.test:
                tests.append(parent.test)
            elif isinstance(parent, ast.Match):
                tests.append(parent.subject)
            for part in ("body", "orelse", "finalbody"):  # an earlier line that leaves is a decision too: if no: continue
                block = getattr(parent, part, None)
                if isinstance(block, list) and child in block:
                    tests += [s.test for s in block[:block.index(child)] if isinstance(s, ast.If) and s.body
                              and isinstance(s.body[-1], (ast.Continue, ast.Return, ast.Raise, ast.Break))]
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                func = parent
                break
            child = parent
        if isinstance(node, ast.Call) and any(k.arg == "always_approve" and not (isinstance(k.value, ast.Constant) and k.value.value is False)
                                              for k in node.keywords):
            return Verdict(NO, STICKY, loc)
        if func is not None and id(func) in self.tools:
            return Verdict(NO, "the AI has a tool that says yes, so it can approve its own payment", loc)
        names = self._names(func if func is not None else module.tree)
        kinds = {k for test in [*tests, *([value] if value is not None else [])] for k in self._kinds(test, names, func, module)}
        if "ai" in kinds:
            return Verdict(NO, OTHER_AI, loc)
        if "person" in kinds:
            return Verdict(YES, loc=loc)
        route = func is not None and any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ROUTES
                                         for d in getattr(func, "decorator_list", []))
        fresh = any(isinstance(n, ast.Attribute) and n.attr in RUNS and n.lineno < node.lineno for n in ast.walk(func)) if func is not None else True
        if route and not fresh:
            if self.login(Func(module, func, f"{module.file}:{func.name}")):
                return Verdict(YES, loc=loc)
            return Verdict(MAYBE, "Jagrith cannot confirm that the address which says yes asks who is calling", loc)
        if "other" in kinds or route:
            return Verdict(MAYBE, "Jagrith cannot see whether a person gives the answer", loc)
        given = {a.arg for a in [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs]} if func is not None else set()
        asked = node.args if isinstance(node, ast.Call) else []
        if not fresh and value is None and any(isinstance(n, ast.Name) and n.id in given for a in asked for n in ast.walk(a)):
            return Verdict(MAYBE, "Jagrith cannot see whether a person gives the answer", loc)
        return Verdict(NO, SELF, loc)

    @staticmethod
    def _names(body: ast.AST) -> dict[str, list[ast.expr]]:
        """Where the local names get their values."""
        out: dict[str, list[ast.expr]] = {}
        for node in ast.walk(body):
            pairs = [(t, node.value) for t in node.targets] if isinstance(node, ast.Assign) else \
                [(node.target, node.iter)] if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)) else \
                [(node.target, node.value)] if isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None else []
            for target, value in pairs:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                        out.setdefault(name.id, []).append(value)
        return out

    def _kinds(self, node: ast.AST, names: dict[str, list[ast.expr]], func: ast.AST | None, module: Module, seen: frozenset = frozenset(), depth: int = 0) -> set[str]:
        """What this expression depends on: a person, another AI, something else, or only the open question itself (nothing)."""
        if depth > 12:
            return {"other"}

        def more(part: ast.AST) -> set[str]:
            return self._kinds(part, names, func, module, seen, depth + 1)

        if isinstance(node, ast.Constant):
            return set()
        if isinstance(node, ast.Attribute):
            return set() if node.attr in WAITING or node.attr == "needs_confirmation" else more(node.value)
        if isinstance(node, ast.Name):
            if node.id in seen:
                return set()
            if node.id in names:
                inner = seen | {node.id}
                return set().union(*(self._kinds(v, names, func, module, inner, depth + 1) for v in names[node.id]))
            found = self.code.lookup_inner(module, node.id)
            if isinstance(found, Func):
                return self._inside(found, seen, depth)
            args = getattr(func, "args", None)
            if args is not None and node.id in {a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]}:
                return {"param"} if _word(node) in ("requests", "request", "ctx", "item", "call", "state") else {"other"}
            return set()
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else ""
            target = self._eval(node.func, module) if isinstance(node.func, (ast.Name, ast.Attribute)) else None
            if name == "input" and target is None or isinstance(target, External) and PERSON.match(target.name):
                return {"person"}
            if isinstance(node.func, ast.Attribute) and node.func.attr in RUNS:
                return {"ai"}
            out = set().union(*(more(a) for a in [*node.args, *(k.value for k in node.keywords)]), set())
            if isinstance(target, Func):
                return out | self._inside(target, seen, depth)
            if isinstance(node.func, ast.Attribute):
                return out | more(node.func.value) | (set() if node.func.attr in PLAIN else {"other"})
            if isinstance(target, External):
                return out | {"other"}
            return out
        return set().union(*(more(c) for c in ast.iter_child_nodes(node) if isinstance(c, (ast.expr, ast.comprehension))), set())

    def _inside(self, func: Func, seen: frozenset, depth: int) -> set[str]:
        """A helper of the project: what its answer depends on."""
        if func.id in seen or depth > 8:
            return {"other"}
        names, inner = self._names(func.node), seen | {func.id}
        found = [self._kinds(n.value, names, func.node, func.module, inner, depth + 1) for n in ast.walk(func.node) if isinstance(n, ast.Return) and n.value is not None]
        found += [self._kinds(n.test, names, func.node, func.module, inner, depth + 1) for n in ast.walk(func.node) if isinstance(n, ast.If)]
        return set().union(*found, set()) - {"param"} or {"other"}

    # -- questions asked inside a tool -------------------------------------
    def reply(self, kind: str, test: ast.expr, outcome: bool, frame, reader) -> Verdict | None:
        """if interrupt(...) != "approve": return. None: this test is about something else."""
        loc = Loc(frame.scope.module.file, getattr(test, "lineno", 1))
        subject, yes = test, outcome
        if isinstance(test, ast.Compare):
            if len(test.ops) != 1:
                return None
            sides = [test.left, test.comparators[0]]
            plain = (ast.Constant, ast.Tuple, ast.Set, ast.List)
            subject, fixed_side = sides if isinstance(sides[1], plain) else sides[::-1]
            fixed = [n.value for n in ast.walk(fixed_side) if isinstance(n, ast.Constant)] if isinstance(fixed_side, plain) else []
            same = isinstance(test.ops[0], (ast.Eq, ast.Is, ast.In)) is outcome
            words = {str(w).lower() for w in fixed}
            yes = same and bool(words) and words <= YES_WORDS
        found = self._question(subject, frame)
        if found is None:
            return None
        library, asked, whole = found
        if not yes or whole and library != LANG:
            return Verdict(NO, "a person is asked, and the payment does not depend on a yes", loc)
        who = Verdict(MAYBE, "the program that runs the agent gives the answer, and Jagrith cannot see it", loc) if library == "elicit" else self.answers(library)
        if who.level < YES:
            return who
        shown = self._shown(asked, frame) if library == LANG else frame.shown.get(0, {})
        if kind == AMOUNT_LIMIT:
            told = {name: term for name, term in shown.items() if AMOUNT_NAME.search(name)}
            if not told:
                return Verdict(NO, "the person is not told the amount", loc)
            for name, term in told.items():
                if term != frame.terms.get(name):
                    return Verdict(NO, "the amount is changed after the person has seen it", loc)
                if term is None:
                    return Verdict(MAYBE, "Jagrith cannot tell that the amount the person sees is the one that is paid", loc)
        elif any(term is not None and term != frame.terms.get(name) for name, term in shown.items() if name in frame.origins):
            return Verdict(NO, "the payment is changed after the person has seen it", loc)
        return Verdict(YES, loc=loc, about=tuple(shown.items()) if kind == APPROVAL else ())

    def remember(self, value: ast.expr, frame) -> None:
        """reply = interrupt({"amount": amount}): keep what amount was at this moment."""
        for call in ast.walk(value):
            if isinstance(call, ast.Call) and isinstance(target := frame.scope.eval(call.func), External) and target.name in ASKS:
                frame.shown[id(call)] = self._now(call, frame)

    def _shown(self, call: ast.Call, frame) -> dict[str, str | None]:
        return frame.shown.get(id(call)) or self._now(call, frame)

    @staticmethod
    def _now(call: ast.Call, frame) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for node in ast.walk(call):
            if isinstance(node, ast.Name) and node.id in frame.origins:
                out[node.id] = frame.terms.get(node.id)
            elif isinstance(node, (ast.Attribute, ast.Subscript)) and AMOUNT_NAME.search(_word(node)):
                out[_word(node)] = binding.term(node, frame)
        return out

    def _question(self, node: ast.expr, frame) -> tuple[str, ast.Call | None, bool] | None:
        """(library, the call that asks, is it the whole answer and not a field of it)"""
        whole = True
        for _ in range(12):
            if isinstance(node, ast.Await):
                node = node.value
            elif isinstance(node, ast.Name) and node.id in frame.aliases:
                node = frame.aliases[node.id]
            elif isinstance(node, ast.Subscript):
                node, whole = node.value, False
            elif isinstance(node, ast.Attribute):
                if node.attr == "tool_call_approved":
                    return PYDANTIC, None, False
                if node.attr == "tool_confirmation":
                    return ADK, None, whole
                if not whole or node.attr in ("payload", "hint"):
                    return None
                node, whole = node.value, False
            elif isinstance(node, ast.Call):
                target = frame.scope.eval(node.func)
                if isinstance(target, External) and target.name in ASKS:
                    return ASKS[target.name], node, whole
                if not isinstance(node.func, ast.Attribute):
                    return None
                if node.func.attr == "elicit":
                    return "elicit", node, False
                if node.func.attr not in ("lower", "strip", "upper", "casefold", "get"):
                    return None
                whole = whole and node.func.attr != "get"
                node = node.func.value
            else:
                return None
        return None

    def asks(self, node: ast.AST, frame) -> bool:
        return any(isinstance(n, (ast.Call, ast.Attribute, ast.Name)) and self._question(n, frame) is not None for n in ast.walk(node))


def _word(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr.lower()
    if isinstance(node, ast.Name):
        return node.id.lower()
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return str(node.slice.value).lower()
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant):
            return str(node.args[0].value).lower()
        if isinstance(node.func, ast.Name) and node.func.id in ("int", "float", "Decimal", "abs") and node.args:
            return _word(node.args[0])
        return _word(node.func)
    return ""


__all__ = ["Holds", "SETTINGS", "both", "weaker", "uses"]
