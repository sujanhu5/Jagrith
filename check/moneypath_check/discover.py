"""Guesses which functions move money and which ones check the caller, with a reason for each.

A guess is only a starting point: people can change it on screen, and a check is never trusted for its
name, because the engine still has to confirm it in the code. The code is read and never run.
"""
from __future__ import annotations

import ast
import re
import warnings
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

from moneypath import agents, builder, yamlload
from moneypath.model import ToolError
from moneypath.project import SKIP_DIRS, Project
from moneypath.pycode import _older_syntax

MONEY = re.compile(r"(^|_)(pay|payout|payouts|payment|transfer|withdraw|withdrawal|refund|disburse|disbursement|remit|"
                   r"payoff|cashout|charge|send_money|send_funds|debit|deduct|redeem|"
                   # the same words in Spanish, Portuguese, French and German
                   r"transferencia|transferir|retiro|retirar|pago|pagar|reembolso|reembolsar|saque|sacar|pagamento|virement|retrait|"
                   r"paiement|payer|rembourser|remboursement|ueberweisung|ueberweisen|auszahlung|auszahlen|zahlung)(_|$)")
AMOUNT = re.compile(r"amount|ammount|monto|importe|montant|betrag|quantia|(?<!balance)_(cents|minor|centavos|paise)$", re.I)
PAYS = re.compile(r"^(refund|reverse|settle|withdraw|payout|transfer|disburse|remit|pay)(_|$)")
NOT_MONEY = re.compile(r"^_*(from|to|screen|open|serialize|serialise|dump|convert|hash|queue|dispatch|enqueue|sync|query|select|load|view|get|list|show|read|fetch|find|is|has|can|check|validate|verify|require|format|calculate|"
                       r"preview|test|notify|email|log|parse|render|build|count|search|export|simulate|handle|on|"
                       r"cancel|reject|init|initiate|ensure|assert)_|_(qr|email|alert|notification|status|history|intent|payload|schema|"
                       r"response|request|url|link|webhook|handler|exception|error|fee|row|rows|info|header|headers|code|label|config|method|schedule|report|summary|service|provider|repository|schema|model)s?$")
# A login proves who is asking. require_user_exists or require_not_blocked do not, whatever they refuse.
LOGIN = re.compile(r"current_(active_|verified_)?(user|admin|account|merchant|app|customer|staff|superuser|principal)|"
                   r"^_*(require|verify|check|validate|authenticate|ensure|need|get|decode)_(\w+_)?"
                   r"(user|auth|authenticated|authentication|login|token|(\w*_)?key|admin|supervisor|jwt|credentials?|merchant|"
                   r"employee|staff|role|pin|password|bearer)$|^(authenticate|authorize|auth|protected)$|"
                   r"(login|auth|token|admin|role|roles|user|jwt|key|session|permission)_required$|^(needs|requires?)_(login|auth|admin|role)|"
                   r"^(check|load|before)_?(logged_in_user|login|auth|request_auth)$")
NOT_LOGIN = re.compile(r"exist|blocked|found|active_token|refresh|not_|reset|hash|create|new_|confirm")
LIMIT = re.compile(r"(limit|max|cap|ceiling).*(amount|payout|transfer)|(amount|payout|transfer).*(limit|max|cap)")
APPROVAL = re.compile(r"(require|check|verify|ensure|enforce|assert|need).*(approv|permit|second_person|maker_checker|four_eyes)")
PROVIDER = re.compile(r"\.(payouts?|refunds?|transfers?|disbursements?|fund_accounts?)\.(create|send|initiate|execute)$|"
                      r"^stripe\.(Refund|Payout|Transfer)\.create(_async)?$", re.I)
BALANCE = re.compile(r"(^|_)(balance|saldo|solde|guthaben|kontostand)(s|_minor|_paise|_cents)?$|^(available|current|account|wallet)_balance", re.I)
GENERIC = {"create", "update", "execute", "run", "post", "send", "process", "save", "add", "handle", "call", "submit",
           "status", "perform", "do", "apply", "main", "__init__", "__call__", "commit", "get", "put", "patch", "delete"}
LANGUAGES = {".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".jsx": "JavaScript",
             ".java": "Java", ".kt": "Kotlin", ".go": "Go", ".rb": "Ruby", ".php": "PHP", ".cs": "C#", ".rs": "Rust",
             ".scala": "Scala"}
FRAMEWORKS = {"fastapi": "FastAPI", "flask": "Flask", "django": "Django", "starlette": "Starlette", "aiohttp": "aiohttp",
              "tornado": "Tornado", "mcp": "MCP", "fastmcp": "MCP", "agents": "OpenAI Agents", "langchain": "LangChain",
              "langchain_core": "LangChain", "crewai": "CrewAI", "langgraph": "LangGraph", "pydantic_ai": "Pydantic AI", "agno": "Agno", "sanic": "Sanic", "litestar": "Litestar"}
COMPOSE = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
MOST = 40


@dataclass
class Candidate:
    function: str
    file: str
    line: int
    reasons: list[str]
    chosen: bool
    kind: str = "payout"  # payout | authentication | amount_limit | approval


@dataclass
class Found:
    payouts: list[Candidate] = field(default_factory=list)
    guards: list[Candidate] = field(default_factory=list)
    code: dict[str, str] = field(default_factory=dict)  # service name: folder its code is imported from
    homes: dict[str, list[str]] = field(default_factory=dict)  # function: the only services where it moves money
    extra: dict[str, str] = field(default_factory=dict)  # Compose text to add beside the project's own files
    notes: list[str] = field(default_factory=list)
    languages: dict[str, int] = field(default_factory=dict)
    frameworks: list[str] = field(default_factory=list)
    services: list[str] = field(default_factory=list)
    problem: str = ""
    flask: bool = False
    tools: bool = False  # it gives functions to an AI agent

    def to_dict(self) -> dict:
        out = asdict(self)
        del out["code"], out["extra"], out["homes"]
        return out


def parse(text: str) -> ast.Module | None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for attempt in (text, _older_syntax(text)):
            try:
                return ast.parse(attempt)
            except (SyntaxError, ValueError, RecursionError):
                continue
    return None


def _trees(project: Project) -> dict[str, ast.Module]:
    out = {}
    for file in project.find(".", ".py"):
        name = PurePosixPath(file).name
        if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
            continue
        try:
            if (tree := parse(project.read(file))) is not None:
                out[file] = tree
        except ToolError:
            continue
    return out


def _functions(tree: ast.Module):
    """Top-level functions and methods. Helpers written inside a function belong to that function."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node
        elif isinstance(node, ast.ClassDef):
            yield from (n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
        elif isinstance(node, (ast.If, ast.Try)):
            yield from (n for n in ast.walk(node) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def _word(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _balance_change(func: ast.AST) -> str:
    """'out', 'in' or 'some' when this function writes a balance, else ''."""
    seen = set()
    kept = any(isinstance(n, ast.Global) for n in ast.walk(func)) or any(re.search(r"execut|commit|save|update|write|store|put|set", c) for c in _calls(func))
    values: dict[str, list[ast.expr]] = {}
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    values.setdefault(target.id, []).append(node.value)
    for node in ast.walk(func):
        place = node.target.slice if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Subscript) else None
        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and not kept:
            continue  # a sum worked out on the way, such as in a loan calculator
        if isinstance(node, ast.AugAssign) and BALANCE.search(str(place.value) if isinstance(place, ast.Constant) else _word(node.target)):
            seen.add("out" if isinstance(node.op, ast.Sub) else "in" if isinstance(node.op, ast.Add) else "some")
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and BALANCE.search(t.attr) for t in node.targets):
            parts = [node.value, *(v for n in ast.walk(node.value) if isinstance(n, ast.Name) for v in values.get(n.id, []))]
            ops = {type(n.op) for part in parts for n in ast.walk(part) if isinstance(n, ast.BinOp)}
            seen.add("out" if ast.Sub in ops else "in" if ast.Add in ops else "some")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and re.search(r"\bupdate\b.*\bset\b.*(balance|saldo|solde)", node.value, re.I | re.S):
            seen.add("out" if re.search(r"(balance|saldo|solde)\s*-", node.value) else "in" if re.search(r"(balance|saldo|solde)\s*\+", node.value) else "some")
    for node in ast.walk(func):  # MongoDB: {"$inc": {"balance": -amount}}
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value in ("$inc", "$set") and isinstance(value, ast.Dict):
                    for inner, change in zip(value.keys, value.values):
                        if isinstance(inner, ast.Constant) and BALANCE.search(str(inner.value)):
                            minus = isinstance(change, ast.UnaryOp) and isinstance(change.op, ast.USub)
                            seen.add("some" if key.value == "$set" else "out" if minus else "in")
    return next((kind for kind in ("out", "some", "in") if kind in seen), "")


def _calls(func: ast.AST) -> set[str]:
    """Names called in the body. @app.post("/x") above a function is not a call that the function makes."""
    return {_word(n.func) for part in getattr(func, "body", []) for n in ast.walk(part) if isinstance(n, ast.Call)}


def _raises(func: ast.AST) -> bool:
    """Can it refuse: raise an error, or in Flask call abort() or answer 401 or 403?"""
    return any(isinstance(n, ast.Raise) or isinstance(n, ast.Call) and _word(n.func) in ("abort", "redirect")
               or isinstance(n, ast.Constant) and n.value in (401, 403) and not isinstance(n.value, bool) for n in ast.walk(func))


def _forwards(tree: ast.Module, func: ast.AST, services: set[str]) -> str:
    """The service in this same project that a function sends its work to, or ''."""
    used = {n.id for n in ast.walk(func) if isinstance(n, ast.Name)}
    texts = [n.value for part in [func, *(s.value for s in tree.body if isinstance(s, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id in used for t in s.targets))] for n in ast.walk(part)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    return next((m[1] for t in texts for m in re.finditer(r"://([\w.-]+)", t) if m[1] in services), "")


RECEIVER = re.compile(r"^(to|account|iban|vpa|upi|payee|recipient|receiver|beneficiary|destination|customer|rider|driver|seller|vendor|employee)(_?(id|no|number|account|vpa|iban|name))?$|"
                      r"^(to|bank|target|destination|beneficiary|payee|receiver)_?(account|user|wallet)?(_?(id|no|number))?$", re.I)


def _sends_money_out(tree: ast.Module, func: ast.AST, services: set[str]) -> str:
    """The outside computer that gets an amount together with a receiver: httpx.post("https://bank.example/pay", json={...})."""
    fixed = {t.id: s.value for s in [*tree.body, *(n for n in ast.walk(func) if isinstance(n, ast.Assign))] if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}
    for call in ast.walk(func):
        if not (isinstance(call, ast.Call) and _word(call.func) in ("post", "put", "request") and (call.args or call.keywords)):
            continue
        spots = [*call.args[:2], *(k.value for k in call.keywords if k.arg in ("url", "json", "data"))]
        parts = [n for s in spots for n in (s, *(fixed[m.id] for m in ast.walk(s) if isinstance(m, ast.Name) and m.id in fixed))]
        text = " ".join(str(n.value) for part in parts for n in ast.walk(part) if isinstance(n, ast.Constant) and isinstance(n.value, str))
        host = next((m[1] for m in re.finditer(r"https?://([\w.-]+)", text) if "." in m[1] and m[1] not in services and not re.match(r"(127\.|0\.0|localhost)", m[1])), "")
        keys = {str(k.value) for part in parts for d in ast.walk(part) if isinstance(d, ast.Dict) for k in d.keys if isinstance(k, ast.Constant)}
        if host and any(AMOUNT.search(k) for k in keys) and any(RECEIVER.search(k) for k in keys):
            return host
    return ""


def _payouts(trees: dict[str, ast.Module], services: set[str]) -> tuple[list[Candidate], dict[str, set[str]]]:
    """The candidates, and for each name the files where that name really looks like a payout."""
    places: dict[str, dict[int, set[str]]] = {}
    found: dict[str, tuple[Candidate, bool, set[str]]] = {}
    callers: dict[str, list[tuple[str, ast.AST]]] = {}
    for file, tree in trees.items():
        for func in _functions(tree):
            for name in _calls(func):
                callers.setdefault(name, []).append((file, func))

    def add(name: str, file: str, func: ast.AST, reasons: list[str], strong: bool, chosen: bool) -> None:
        rank = 2 if strong else 1 if "amount" in reasons[-1] else 0
        ranks = places.setdefault(name, {})
        better = not ranks or rank > max(ranks)
        ranks.setdefault(rank, set()).add(file)
        if not better:
            return
        found[name] = Candidate(name, file, func.lineno, reasons, chosen), strong, _calls(func)

    for file, tree in trees.items():
        for func in _functions(tree):
            name, reasons = func.name, []
            provider = next((ast.unparse(n.func) for n in ast.walk(func)
                             if isinstance(n, ast.Call) and PROVIDER.search(ast.unparse(n.func))), "")
            change = _balance_change(func)
            outside = "" if provider or NOT_MONEY.search(name.lower()) else _sends_money_out(tree, func, services)
            if outside:
                reasons.append(f"It sends an amount and a receiver to {outside}.")
            if provider:
                reasons.append(f"It calls {provider}, which asks a payment provider to move money.")
            if change:
                reasons.append({"out": "It takes money off a balance.", "in": "It adds money to a balance.",
                                "some": "It writes a new balance."}[change])
            handles = {_word(n).lower() for n in ast.walk(func)} | {a.arg.lower() for a in ast.walk(func) if isinstance(a, ast.arg)} \
                | {str(n.value).lower() for n in ast.walk(func) if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 40}
            named = bool(MONEY.search(name.lower())) and not NOT_MONEY.search(name.lower())
            if named and any(AMOUNT.search(word) for word in handles):
                reasons.append("Its name is about paying, and it handles an amount.")
            elif named and PAYS.search(name.lower()) and _calls(func):
                reasons.append("Its name says that it pays.")
            if named and not provider and not change and any(re.match(r"_*(simulate|dry_run|preview)", c) for c in _calls(func)):
                continue  # a try-out: it asks another function what would happen
            reads = bool(re.match(r"_*(get|list|show|read|fetch|find|count)_", name))
            strong = bool(provider or outside) or change == "out" or change == "some" and not reads
            passes_on = "" if strong or not reasons else _forwards(tree, func, services)
            if passes_on:  # Jagrith follows the call, and finds the payout where it really happens
                add(name, file, func, [*reasons, f"It only passes the request on to {passes_on}."], False, False)
                continue
            if not reasons:
                continue
            if name in GENERIC:  # a rule for "create" would match every create in the project, so name its callers
                named_callers = [(w, c) for w, c in callers.get(name, []) if c.name not in GENERIC] if strong else []
                for where, caller in named_callers[:3]:
                    add(caller.name, where, caller, [f"It calls {name} in {file}, which moves money."], False, True)
                owner = next((c.name for c in tree.body if isinstance(c, ast.ClassDef) and func in c.body), "")
                if strong and owner and not named_callers and name != "__init__":
                    add(f"{owner}.{name}", file, func, reasons, True, True)
                continue
            add(name, file, func, reasons, strong, strong or named)

    chosen = {n for n, (c, _, _) in found.items() if c.chosen}
    solid = {n for n in chosen if found[n][1]}
    for name, (candidate, strong, calls) in found.items():
        if not candidate.chosen or strong:
            continue
        inner = sorted((calls & solid) - {name})
        users = {f.name for _, f in callers.get(name, [])} - {name}
        if inner:  # only passes the work on: the inner function is the payout
            candidate.chosen = False
            candidate.reasons.append(f"It hands over to {inner[0]}, which is already checked.")
        elif users and users <= chosen and not any(found[n][2] & solid for n in users):
            candidate.chosen = False
            candidate.reasons.append(f"It is only used by {sorted(users)[0]}, which is already checked.")
    order = sorted((c for c, _, _ in found.values()), key=lambda c: (not c.chosen, c.file, c.line))
    return order[:MOST], {name: ranks[max(ranks)] for name, ranks in places.items()}


def _acts_like(func: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """What kind of check this is by what it does, whatever it is called. Only a proposal: the engine reads it again and has to confirm it."""
    if not _raises(func) or MONEY.search(func.name.lower()) and PAYS.search(func.name.lower()):
        return ""
    if any(isinstance(n, ast.Call) and PROVIDER.search(ast.unparse(n.func)) for n in ast.walk(func)):
        return ""
    # Code inside a decorator belongs to the function that makes it.
    codes = {n.value for r in ast.walk(func) if isinstance(r, (ast.Raise, ast.Call)) for n in ast.walk(r) if isinstance(n, ast.Constant) and n.value in (401, 403)}
    text = ast.unparse(func)
    for node in ast.walk(func):
        if not (isinstance(node, ast.If) and any(isinstance(n, (ast.Raise, ast.Call, ast.Return)) for s in node.body for n in ast.walk(s))):
            continue
        for test in ast.walk(node.test):
            if isinstance(test, ast.Compare):
                sides = [test.left, *test.comparators]
                if any(isinstance(n, ast.Constant) and str(n.value).lower() in ("approved", "granted") for s in sides for n in ast.walk(s)):
                    return "approval"
                if isinstance(test.ops[0], (ast.Gt, ast.GtE, ast.Lt, ast.LtE)) and any(AMOUNT.search(_word(s)) for s in sides) \
                        and not any(BALANCE.search(_word(s)) for s in sides) and not codes:
                    return "amount_limit"
    if codes and re.search(r"session|authorization|token|api_?key|cookie|credential|jwt|bearer|password", text, re.I):
        return "authentication"
    return ""


def _guards(trees: dict[str, ast.Module]) -> list[Candidate]:
    used: Counter[str] = Counter()
    hooks: set[str] = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _word(node.func) in ("Depends", "Security") and node.args:
                used[_word(node.args[0])] += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for item in node.decorator_list:
                    name = _word(item.func if isinstance(item, ast.Call) else item)
                    used[name] += 1
                    if name in ("before_request", "before_app_request"):
                        hooks.add(node.name)
    found: dict[str, Candidate] = {}
    for file, tree in trees.items():
        for func in _functions(tree):
            name = func.name.lower()
            asks = func.name in hooks and re.search(r"session|user|token|login|auth", ast.unparse(func), re.I)
            kind = "approval" if APPROVAL.search(name) else "amount_limit" if LIMIT.search(name) \
                else "authentication" if LOGIN.search(name) or asks else ""
            seems = "" if kind else _acts_like(func)
            if kind == "authentication" and (NOT_LOGIN.search(name) or not used[func.name] and not re.match(
                    r"_*(require|verify|check|validate|authenticate|authorize|ensure|need)", name)):
                continue
            kind = kind or seems
            if not kind or func.name in found or not (_raises(func) or used[func.name]):
                continue
            times = used[func.name]
            why = "It runs before every request." if func.name in hooks else \
                f"Used {times} time{'s' if times != 1 else ''} in front of other functions." if times \
                else "It refuses in the way such a check does." if seems else "Its name says it is a check, and it can refuse."
            found[func.name] = Candidate(func.name, file, func.lineno, [why], True, kind)
    return sorted(found.values(), key=lambda c: (c.kind, c.file, c.line))[:MOST]


def import_root(project: Project, file: str, tree: ast.Module) -> str:
    """The folder Python must start from so that this file's own imports are found."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
    parents = [str(p) for p in PurePosixPath(file).parents]
    if any(isinstance(n, ast.ImportFrom) and n.level for n in ast.walk(tree)) and len(parents) > 1:
        parents = parents[1:]  # relative imports: this file is inside a package

    def hits(folder: str) -> int:
        base = "" if folder == "." else folder + "/"
        return sum(project.exists(f"{base}{n.replace('.', '/')}.py") or project.is_dir(f"{base}{n.replace('.', '/')}")
                   for n in names)

    return max(parents, key=lambda p: (hits(p), -parents.index(p)))


def _inside(path: str, folder: str) -> bool:
    return folder in (".", "") or path == folder or path.startswith(folder + "/")


def _has_tools(tree: ast.Module) -> bool:
    """Does this file hand functions to an AI agent?"""
    imported = {a.asname or a.name: f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level for a in n.names}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _word(node.func) in agents.SERVERS:
            return True
        for item in getattr(node, "decorator_list", []):
            item = item.func if isinstance(item, ast.Call) else item
            if isinstance(item, ast.Name) and imported.get(item.id) in agents.HANDERS or isinstance(item, ast.Attribute) and (
                    item.attr == "call_tool" or item.attr in ("tool", "tool_plain") and any(v.startswith("pydantic_ai.") for v in imported.values())):
                return True
        if isinstance(node, ast.Call):  # Agent(tools=[pay]), FunctionTool(pay), StructuredTool.from_function(pay)
            made = ast.unparse(node.func)
            name = imported.get(made.split(".")[0], "") + made[len(made.split(".")[0]):]
            if name in agents.WRAPPERS or name in agents.TAKERS and (name in agents.OWNERS or any(k.arg == "tools" for k in node.keywords)):
                return True
        if isinstance(node, ast.ClassDef) and any(isinstance(b, ast.Name) and imported.get(b.id) in agents.BASES for b in node.bases):
            return True
    return False


def _served(tree: ast.Module) -> bool:
    """Are these tools offered to other computers, and not only to a program on this one?"""
    return any(isinstance(n, ast.Attribute) and n.attr in agents.OVER_HTTP or isinstance(n, ast.keyword) and n.arg == "host"
               and isinstance(n.value, ast.Constant) and n.value.value in ("0.0.0.0", "::") for n in ast.walk(tree))


def _setup(project: Project, trees: dict[str, ast.Module], found: Found) -> dict[str, str]:
    """Which service runs which app, and who can reach it. Anything assumed is said out loud."""
    if not any(project.exists(name) for name in COMPOSE):
        others = []
        for suffix in (".yml", ".yaml"):
            for file in project.find(".", suffix):
                if "/" not in file:
                    try:
                        data = yamlload.load(project.read(file), file)
                    except ToolError:
                        continue
                    if isinstance(data, dict) and isinstance(data.get("services"), dict):
                        others.append(file)
        if others:
            pick = min(others, key=lambda f: ("prod" not in f, f))
            found.extra["docker-compose.yml"] = project.read(pick)
            (project.root / "docker-compose.yml").write_text(found.extra["docker-compose.yml"], "utf-8", newline="\n")
            found.notes.append(f"Read {pick} as the Docker Compose file.")
    try:
        services, _, _ = builder._services(project)
    except ToolError as error:
        services = {}
        if "no services were found" not in str(error):
            found.notes.append(f"The setup files could not be read: {error}.")
            for name in COMPOSE:  # set it aside in the copy, so that the code can still be checked
                (project.root / name).unlink(missing_ok=True)
    apps, inside = [], set()  # inside: files with AI tools and no web app, which listen to nobody on the internet
    for file, tree in trees.items():
        web = any(isinstance(n, ast.Call) and _word(n.func) in ("FastAPI", "Flask") for n in ast.walk(tree))
        if web or _has_tools(tree):
            found.tools |= _has_tools(tree)
            inside |= set() if web or _served(tree) else {file}
            apps.append((file, import_root(project, file, tree)))
            found.flask |= any(isinstance(n, ast.Call) and _word(n.func) == "Flask" for n in ast.walk(tree))
    lonely, roots = [], {}
    for file, root in apps:
        homes = [s for s in services.values() if s.code is not None and _inside(file, s.code)]
        if homes:
            nearest = max(len(s.code) for s in homes)
            for service in homes:
                if len(service.code) == nearest:
                    roots.setdefault(service.name, set()).add(root)
            continue
        parts = set(PurePosixPath(file).parts)
        twin = next((s for s in services.values() if s.code is None and (
            s.name in parts or s.image.rsplit("/", 1)[-1].split(":")[0] in parts)), None)
        if twin:
            found.code[twin.name] = root
        else:
            lonely.append((file, root))
    for name, seen in roots.items():
        if len(seen) == 1 and (root := next(iter(seen))) != services[name].code:  # apps that disagree: keep the whole folder
            found.code[name] = root
    if lonely:
        folders_open = {root for file, root in lonely if file not in inside}
        kept: dict[str, tuple[str, str]] = {}
        for file, root in lonely:  # tools spread over several files of one program are one service
            if file in inside:
                if root not in folders_open:
                    kept.setdefault(root, (file, root))
            else:
                kept[file] = (file, root)
        lonely = list(kept.values())
        lines, names = ["# Added by Jagrith to its own copy: an app with no setup file is assumed to be public.", "services:"], set()
        for file, root in lonely:
            path = PurePosixPath(file)
            base = re.sub(r"[^a-z0-9]+", "-", (path.parent.name if path.parent.name not in ("", "app", "src") else
                                               (PurePosixPath(root).name or "app")).lower()).strip("-") or "app"
            name, n = base, 2
            while name in names or name in services:
                name, n = f"{base}-{n}", n + 1
            names.add(name)
            lines += [f"  {name}:", f"    build: ./{root}" if root != "." else "    build: ."]
            if file in inside:
                found.notes.append(f"{file} gives tools to an AI agent. Jagrith assumes that this AI also reads text written by strangers, such as emails or tickets.")
                continue
            lines += ["    ports:", '      - "8000:8000"']
            found.notes.append(f"No setup file says how {file} is run, so it is treated as open to the internet.")
        has = next((n for n in COMPOSE if project.exists(n)), None)
        target = "docker-compose.yml"
        if has:
            stem = has.rsplit(".", 1)[0]
            target = next((f for f in (f"{stem}.override.yml", f"{stem}.override.yaml") if not project.exists(f)), "")
        if target:
            found.extra[target] = "\n".join(lines) + "\n"
            (project.root / target).write_text(found.extra[target], "utf-8", newline="\n")
    found.services = sorted({*services, *(names if lonely else ())})
    if not apps:
        found.problem = "no_app"
    folders = {s.name: found.code.get(s.name, s.code) for s in services.values() if s.code or s.name in found.code}
    return folders


def discover(project: Project, languages: dict[str, int] | None = None) -> Found:
    """Reads the copy of a project. Adds setup files to that copy when they are missing."""
    found = Found(languages=languages or {})
    trees = _trees(project)
    imports = {a.name.split(".")[0] for t in trees.values() for n in ast.walk(t) if isinstance(n, ast.Import) for a in n.names} \
        | {n.module.split(".")[0] for t in trees.values() for n in ast.walk(t) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    found.frameworks = sorted(FRAMEWORKS[n] for n in imports if n in FRAMEWORKS)
    folders = _setup(project, trees, found)
    found.payouts, places = _payouts(trees, set(found.services))
    paying = {c.function for c in found.payouts if c.chosen}
    found.guards = [g for g in _guards(trees) if g.function not in paying]  # what pays is not its own check
    defined: dict[str, set[str]] = {}
    for file, tree in trees.items():
        for func in _functions(tree):
            defined.setdefault(func.name, set()).add(file)
    for candidate in found.payouts:
        name = candidate.function
        if defined.get(name, set()) - places[name]:  # another function has the same name, and is not a payout
            own = sorted(s for s, folder in folders.items() if any(_inside(f, folder) for f in places[name]))
            if own and len(own) < len(folders):
                found.homes[name] = own
    if not found.problem and not found.payouts:
        found.problem = "no_payout"
    return found


__all__ = ["Candidate", "Found", "discover", "import_root", "parse", "LANGUAGES", "SKIP_DIRS"]
