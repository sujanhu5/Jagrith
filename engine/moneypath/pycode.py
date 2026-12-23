"""Reads FastAPI source code with Python's ast module. The code is never run."""
from __future__ import annotations

import ast
import operator
import posixpath
import re
from dataclasses import dataclass, field

from .model import Loc, ToolError
from .project import Project
from .services import Service, Setting


class Hidden:
    """A value that cannot be known by reading the files."""

    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return self.name


class Declared(Hidden):
    """An object handed in while running, of which only the declared class is known.

    Its methods can be followed, but another class may stand in for it, so nothing is proven by them.
    """

    def __init__(self, instance: "Instance"):
        super().__init__(f"DECLARED {instance.id}")
        self.instance = instance

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Declared) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


class Incoming(Hidden):
    """The web request itself. Only its method is known, because the address fixes it."""

    def __init__(self, method: str):
        super().__init__(f"REQUEST {method}")
        self.method = method

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Incoming) and other.method == self.method

    def __hash__(self) -> int:
        return hash(self.name)


RUNTIME = Hidden("RUNTIME")  # differs per request
CONFIG = Hidden("CONFIG")  # decided by a setting outside the project
HOLE, CONFIG_HOLE = "\x00", "\x01"  # the same two ideas inside a partly known string


@dataclass(frozen=True)
class Func:
    module: "Module" = field(compare=False)
    node: ast.FunctionDef | ast.AsyncFunctionDef = field(compare=False)
    id: str = ""
    owner: "Instance | None" = field(default=None, compare=False)  # set for methods

    @property
    def name(self) -> str:
        return self.node.name

    @property
    def loc(self) -> Loc:
        return Loc(self.module.file, self.node.lineno)


@dataclass(frozen=True)
class External:
    """Something imported that is not part of the project's source."""

    name: str


@dataclass(frozen=True)
class Client:
    base_url: object = ""


@dataclass(frozen=True)
class Instance:
    cls: ast.ClassDef = field(compare=False)
    module: "Module" = field(compare=False)
    id: str = ""
    declared: bool = field(default=False, compare=False)  # known only from a type annotation


_TYPE_PARAMS = re.compile(r"^([ \t]*(?:async[ \t]+def|def|class)[ \t]+\w+)(\[)", re.M)


def _older_syntax(text: str) -> str:
    """Blanks out Python 3.12 type parameters, def f[T](...), which older Pythons cannot parse.

    They never change what the code does. Every other character keeps its line and column.
    """
    out = list(text)
    for match in _TYPE_PARAMS.finditer(text):
        depth = 0
        for i in range(match.start(2), len(text)):
            depth += {"[": 1, "]": -1}.get(text[i], 0)
            if text[i] != "\n":
                out[i] = " "
            if depth == 0:
                break
    return "".join(out)


_THREADS = ("asyncio.to_thread", "to_thread", "run_in_threadpool", "concurrency.run_in_threadpool", "to_thread.run_sync", "anyio.to_thread.run_sync")


def _without_threads(tree: ast.Module) -> ast.Module:
    """await asyncio.to_thread(check, body) runs check(body). Without await it does not, so that stays as it is."""
    for node in ast.walk(tree):
        call = node.value if isinstance(node, ast.Await) else None
        if isinstance(call, ast.Call) and ast.unparse(call.func) in _THREADS and call.args and isinstance(call.args[0], (ast.Name, ast.Attribute)):
            call.func, call.args = call.args[0], call.args[1:]
            call.keywords = [k for k in call.keywords if k.arg not in ("limiter", "abandon_on_cancel", "cancellable")]
    return tree


class Module:
    def __init__(self, file: str, tree: ast.Module, dotted: str):
        self.file, self.tree, self.dotted = file, tree, dotted
        self.nodes = list(ast.walk(tree))  # read many times and never changed
        self.functions: dict[str, Func] = {}
        self.classes: dict[str, ast.ClassDef] = {}
        self.constants: dict[str, ast.expr] = {}
        self.changing: set[str] = set()
        self.replaced: dict[str, Loc] = {}  # names that other code swaps out while running
        self.imports: dict[str, tuple[str, str | None]] = {}
        for stmt in tree.body:
            self._add(stmt)
        self.inner_imports: dict[str, tuple[str, str | None]] = {}  # written inside functions, as in create_app()
        for node in self.nodes:
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in tree.body:
                shadow = object.__new__(Module)
                shadow.dotted, shadow.imports = dotted, {}
                shadow._add(node)
                self.inner_imports.update(shadow.imports)
            if isinstance(node, ast.Global):
                self.changing.update(node.names)

    def _add(self, stmt: ast.stmt, nested: bool = False) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name in self.functions and nested:
                self.changing.add(stmt.name)
            self.functions[stmt.name] = Func(self, stmt, f"{self.file}:{stmt.name}")
        elif isinstance(stmt, ast.ClassDef):
            self.classes[stmt.name] = stmt
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                if isinstance(target, ast.Name) and stmt.value is not None:
                    if target.id in self.constants or nested:
                        self.changing.add(target.id)
                    self.constants[target.id] = stmt.value
        elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
            self.changing.add(stmt.target.id)
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                self.imports[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0], None)
        elif isinstance(stmt, ast.ImportFrom):
            package = self.dotted.split(".")
            prefix = package[: len(package) - stmt.level] if stmt.level else []
            base = ".".join(prefix + ([stmt.module] if stmt.module else []))
            for alias in stmt.names:
                self.imports[alias.asname or alias.name] = (base, alias.name)
        elif isinstance(stmt, (ast.If, ast.Try, ast.With)):
            for group in ("body", "orelse", "finalbody"):
                for child in getattr(stmt, group, []):
                    self._add(child, True)
            for handler in getattr(stmt, "handlers", []):
                for child in handler.body:
                    self._add(child, True)


class Code:
    """All Python source of one service, read with that service's settings."""

    def __init__(self, project: Project, service: Service):
        self.service = service
        self.modules: dict[str, Module] = {}
        self.issues: set[tuple[str, Loc]] = set()
        self.request: tuple[str, str] | None = None  # (method, path) of the Flask address being followed
        self._absent: set[str] = set()  # libraries, so that the disk is asked only once
        self.project = project
        self.overrides: dict[str, tuple[ast.expr, Module, Loc]] = {}  # FastAPI dependency_overrides
        folder = service.code or ""
        for file in project.find(folder, ".py"):
            self._load(file, posixpath.relpath(file, folder))

    def _load(self, file: str, inner: str) -> Module | None:
        dotted = inner[:-3].replace("/", ".")
        dotted = dotted.removesuffix(".__init__") if dotted != "__init__" else ""
        try:
            text = self.project.read(file)
            try:
                tree = ast.parse(text, file)
            except SyntaxError:
                tree = ast.parse(_older_syntax(text), file)
        except (SyntaxError, ValueError, RecursionError) as error:
            self.issues.add(("This Python file could not be read", Loc(file, getattr(error, "lineno", 1) or 1)))
            return None
        except ToolError as error:
            self.issues.add((str(error), Loc(file, 1)))
            return None
        self.modules[dotted] = Module(file, _without_threads(tree), dotted + (".__init__" if inner.endswith("__init__.py") else ""))
        return self.modules[dotted]

    def module(self, dotted: str) -> Module | None:
        if dotted in self.modules:
            return self.modules[dotted]
        if dotted in self._absent:
            return None
        # Code shared between services lives beside them, under the project root.
        base = dotted.replace(".", "/")
        for file in (f"{base}.py", f"{base}/__init__.py"):
            if dotted and self.project.exists(file):
                return self._load(file, file)
        self._absent.add(dotted)
        return None

    def lookup_inner(self, module: Module, name: str) -> object:
        """Like lookup, for a name that a function imports by itself."""
        if name not in module.inner_imports or name in module.imports:
            return self.lookup(module, name)
        source, member = module.inner_imports[name]
        if member is None:
            return self.module(source) or External(source)
        target = self.module(source)
        found = self.lookup(target, member) if target is not None else None
        return found if found is not None else self.module(f"{source}.{member}" if source else member) or External(f"{source}.{member}")

    def lookup(self, module: Module, name: str, seen: frozenset = frozenset()) -> object:
        """What a module-level name means: Func, ClassDef pair, Module, constant or External."""
        if (module.file, name) in seen:
            return None
        seen = seen | {(module.file, name)}
        if name in module.replaced:
            return None
        if name in module.functions and name not in module.changing:
            return module.functions[name]
        if name in module.classes:
            return Instance(module.classes[name], module, f"{module.file}:{name}:class")
        if name in module.constants:
            return (module, module.constants[name])
        if name in module.imports:
            source, member = module.imports[name]
            if member is None:
                return self.module(source) or External(source)
            target = self.module(source)
            if target is not None:
                found = self.lookup(target, member, seen)
                if found is not None:
                    return found
            return self.module(f"{source}.{member}" if source else member) or External(f"{source}.{member}")
        return None


_COMPARE = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge, ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b, ast.Is: lambda a, b: a is b, ast.IsNot: lambda a, b: a is not b,
}
_MATH = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.FloorDiv: operator.floordiv}
_TEXT = {"lower", "upper", "strip", "rstrip", "lstrip", "removeprefix", "removesuffix", "replace", "casefold"}


def hidden(value: object) -> bool:
    return isinstance(value, Hidden) or (isinstance(value, str) and (HOLE in value or CONFIG_HOLE in value))


def weakest(*values: object) -> Hidden:
    """RUNTIME wins over CONFIG: if any part changes per request, so does the whole."""
    for value in values:
        if value is RUNTIME or isinstance(value, (Declared, Incoming)) or (isinstance(value, str) and HOLE in value):
            return RUNTIME
        if not hidden(value):
            continue
    return CONFIG


class Scope:
    """Evaluates expressions using constants and the service's settings."""

    def __init__(self, code: Code, module: Module, local: dict[str, object] | None = None,
                 used: list[Setting] | None = None):
        self.code, self.module = code, module
        self.local = {} if local is None else local
        self.used = [] if used is None else used
        self._busy: set[tuple[str, str]] = set()
        self._depth = 0

    # -- settings ---------------------------------------------------------
    def setting(self, name: str, default: object) -> object:
        service = self.code.service
        found = service.env.get(name)
        if found is None:
            return CONFIG if service.env_incomplete or default is None else default
        self.used.append(found)
        return CONFIG if found.value is None else found.value

    def _env_name(self, node: ast.expr) -> bool:
        """Is this expression os.environ?"""
        if isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name):
            return self.code.lookup(self.module, node.value.id) == External("os")
        return isinstance(node, ast.Name) and self.code.lookup(self.module, node.id) == External("os.environ")

    def _app_config(self, node: ast.expr) -> bool:
        """Is this expression Flask's app.config?"""
        return isinstance(node, ast.Attribute) and node.attr == "config" and self.eval(node) == External("flask.current_app.config")

    def _config_value(self, key: object) -> object:
        """A setting of the Flask app, if the project writes it in one place only. Otherwise it counts as unknown."""
        found = []
        for module in self.code.modules.values():
            for node in module.nodes:
                if isinstance(node, ast.Assign):
                    found += [(module, node.value) for t in node.targets if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                              and t.slice.value == key and isinstance(t.value, ast.Attribute) and t.value.attr == "config"]
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Attribute) \
                        and node.func.value.attr == "config":
                    if node.func.attr.startswith("from_") and node.func.attr != "from_mapping" or node.func.attr == "update" and node.args:
                        return CONFIG
                    found += [(module, k.value) for k in node.keywords if k.arg == key]
        return Scope(self.code, found[0][0], {}, self.used).eval(found[0][1]) if len(found) == 1 else CONFIG

    # -- names ------------------------------------------------------------
    def constant(self, module: Module, name: str, expr: ast.expr) -> object:
        key = (module.file, name)
        if name in module.changing or key in self._busy:
            return RUNTIME
        self._busy.add(key)
        try:
            inner = Scope(self.code, module, {}, self.used)
            inner._busy, inner._depth = self._busy, self._depth
            return inner.eval(expr)
        finally:
            self._busy.discard(key)

    def name(self, name: str) -> object:
        if name in self.local:
            return self.local[name]
        found = self.code.lookup(self.module, name)
        if isinstance(found, tuple):
            module, expr = found
            value = self.constant(module, name if module is self.module else self._origin(name), expr)
            # Containers can be filled while running, so their contents are not trusted
            # unless they are written out in full and only looked up by key.
            return value
        return RUNTIME if found is None else found

    def _origin(self, name: str) -> str:
        return (self.module.imports.get(name) or ("", name))[1] or name

    def attribute(self, base: object, attr: str, owner: "Instance | None" = None) -> object:
        if isinstance(base, Module):
            found = self.code.lookup(base, attr)
            if isinstance(found, tuple):
                return self.constant(found[0], attr, found[1])
            return RUNTIME if found is None else found
        if isinstance(base, External):
            if base.name == "flask.request" and attr in ("path", "method") and self.code.request:
                return self.code.request[attr == "path"]
            return External(f"{base.name}.{attr}")
        if isinstance(base, Incoming):
            return base.method if attr == "method" else RUNTIME
        if isinstance(base, Declared):  # its fields hold anything; only its methods are known
            found = self.attribute(base.instance, attr)
            return found if isinstance(found, Func) else RUNTIME
        if isinstance(base, Instance):
            for stmt in base.cls.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == attr:
                    return Func(base.module, stmt, f"{base.module.file}:{base.cls.name}.{attr}",
                                base if owner is None else owner)
                target = stmt.targets[0] if isinstance(stmt, ast.Assign) else getattr(stmt, "target", None)
                if isinstance(target, ast.Name) and target.id == attr:
                    default = None
                    if getattr(stmt, "value", None) is not None:
                        default = self.constant(base.module, f"{base.cls.name}.{attr}", stmt.value)
                    if any(ast.unparse(b).endswith("BaseSettings") for b in base.cls.bases):
                        for name in (attr.upper(), attr):
                            if name in self.code.service.env:
                                return self.setting(name, default)
                        return self.setting(attr.upper(), default)
                    return RUNTIME if default is None else default
            for parent in base.cls.bases if self._depth < 60 else ():
                self._depth += 1
                try:
                    found = Scope(self.code, base.module).eval(parent)
                    if isinstance(found, Instance) and found.cls is not base.cls:
                        value = self.attribute(found, attr, owner or base)
                        if value is not RUNTIME:
                            return value
                finally:
                    self._depth -= 1
        return RUNTIME

    def declared(self, annotation: ast.expr | None, depth: int = 0) -> "Declared | None":
        """The project class named by an annotation: Service, "Service", Annotated[Service, ...], Inject[Service]."""
        if annotation is None or depth > 5:
            return None
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            try:
                annotation = ast.parse(annotation.value, mode="eval").body
            except (SyntaxError, ValueError):
                return None
        if isinstance(annotation, ast.BinOp):  # Service | None
            return self.declared(annotation.left, depth + 1) or self.declared(annotation.right, depth + 1)
        if isinstance(annotation, ast.Subscript):
            wrapper = self.eval(annotation.value)
            inner = annotation.slice.elts[0] if isinstance(annotation.slice, ast.Tuple) and annotation.slice.elts \
                else annotation.slice
            # list[Service] is not a Service. Wrappers from injection libraries are.
            name = wrapper.name.rsplit(".", 1)[-1] if isinstance(wrapper, External) else ""
            if name in ("Annotated", "Optional") or re.search(r"From|Inject|Provide|Depends", name):
                return self.declared(inner, depth + 1)
            return None
        if isinstance(annotation, (ast.Name, ast.Attribute)):
            found = self.code.lookup(self.module, annotation.id) if isinstance(annotation, ast.Name) \
                else self.eval(annotation)
            if isinstance(found, tuple):  # CurrentService = Annotated[Service, ...]
                return Scope(self.code, found[0]).declared(found[1], depth + 1)
            if isinstance(found, Instance) and found.id.endswith(":class"):
                return Declared(Instance(found.cls, found.module, found.id.removesuffix(":class"), True))
        return None

    # -- expressions ------------------------------------------------------
    def eval(self, node: ast.expr | None) -> object:
        if node is None:
            return None
        if self._depth > 60:
            return RUNTIME
        self._depth += 1
        try:
            return self._eval(node)
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError,
                ZeroDivisionError, MemoryError):
            return RUNTIME
        finally:
            self._depth -= 1

    def truth(self, node: ast.expr) -> object:
        """True, False, CONFIG or RUNTIME."""
        value = self.eval(node)
        if hidden(value):
            return value if isinstance(value, Hidden) else weakest(value)
        if value is None or isinstance(value, (bool, int, float, str)):
            return bool(value)
        return RUNTIME

    def _eval(self, node: ast.expr) -> object:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self.name(node.id)
        if isinstance(node, ast.Await):
            return self.eval(node.value)
        if isinstance(node, ast.NamedExpr):
            return self.eval(node.value)
        if isinstance(node, ast.Attribute):
            if self._env_name(node):
                return External("os.environ")
            return self.attribute(self.eval(node.value), node.attr)
        if isinstance(node, ast.JoinedStr):
            return "".join(self._part(v) for v in node.values)
        if isinstance(node, ast.BinOp):
            left, right = self.eval(node.left), self.eval(node.right)
            if isinstance(node.op, ast.Add) and (isinstance(left, str) or isinstance(right, str)):
                return self._hole(left) + self._hole(right)
            if hidden(left) or hidden(right):
                return weakest(left, right)
            if type(node.op) in _MATH and type(left) is int and type(right) is int:
                return _MATH[type(node.op)](left, right)
            return RUNTIME
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                value = self.truth(node.operand)
                return value if hidden(value) else not value
            value = self.eval(node.operand)
            return -value if isinstance(node.op, ast.USub) and type(value) is int else RUNTIME
        if isinstance(node, ast.BoolOp):
            stop = isinstance(node.op, ast.Or)
            unsure = []
            for part in node.values:
                value = self.truth(part)
                if hidden(value):
                    unsure.append(value)
                elif value is stop:
                    return self.eval(part) if not unsure else stop
            return weakest(*unsure) if unsure else self.eval(node.values[-1])
        if isinstance(node, ast.IfExp):
            test = self.truth(node.test)
            if hidden(test):
                return test
            return self.eval(node.body if test else node.orelse)
        if isinstance(node, ast.Compare):
            left, result = self.eval(node.left), True
            for op, right_node in zip(node.ops, node.comparators):
                right = self.eval(right_node)
                if hidden(left) or hidden(right):
                    return weakest(left, right)
                plain = (bool, int, float, str, type(None))
                if not isinstance(left, plain) or not isinstance(right, plain + (tuple, dict)):
                    return RUNTIME
                if isinstance(right, (tuple, dict)) and any(hidden(v) for v in right):
                    return weakest(*[v for v in right if hidden(v)])
                result, left = result and _COMPARE[type(op)](left, right), right
            return result
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return tuple(self.eval(v) for v in node.elts)
        if isinstance(node, ast.Dict):
            if any(k is None for k in node.keys):
                return RUNTIME
            return {self.eval(k): self.eval(v) for k, v in zip(node.keys, node.values)}
        if isinstance(node, ast.Subscript):
            if self._app_config(node.value):
                return self._config_value(self.eval(node.slice))
            if self._env_name(node.value):
                key = self.eval(node.slice)
                return RUNTIME if hidden(key) else self.setting(str(key), None)
            return self._pick(self.eval(node.value), self.eval(node.slice), RUNTIME)
        if isinstance(node, ast.Call):
            return self._call(node)
        return RUNTIME

    def _pick(self, table: object, key: object, default: object) -> object:
        if isinstance(table, dict) and table:
            if hidden(key):
                options = [v for v in table.values() if isinstance(v, Func)]
                return tuple(options) if options else weakest(key)
            return table.get(key, default)
        if isinstance(table, tuple) and type(key) is int:
            return table[key]
        return RUNTIME

    @staticmethod
    def _hole(value: object) -> str:
        if value is CONFIG:
            return CONFIG_HOLE
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return str(value)
        return HOLE

    def _part(self, node: ast.expr) -> str:
        return self._hole(self.eval(node.value if isinstance(node, ast.FormattedValue) else node))

    def _call(self, node: ast.Call) -> object:
        func = node.func
        args = node.args
        if isinstance(func, ast.Attribute) and func.attr == "get" and args and self._app_config(func.value):
            return self._config_value(self.eval(args[0]))
        if isinstance(func, ast.Attribute) and func.attr == "get" and self._env_name(func.value):
            return self._getenv(args)
        if isinstance(func, ast.Attribute) and func.attr in _TEXT:
            base = self.eval(func.value)
            if isinstance(base, str):
                values = [self.eval(a) for a in args]
                if all(isinstance(v, str) for v in values):
                    return getattr(base, func.attr)(*values)
                return RUNTIME
            if isinstance(base, Hidden):
                return base
        if isinstance(func, ast.Attribute) and func.attr in ("startswith", "endswith") and len(args) == 1:
            text, part = self.eval(func.value), self.eval(args[0])
            parts = part if isinstance(part, tuple) else (part,)
            if isinstance(text, str) and parts and all(isinstance(p, str) and not hidden(p) for p in parts):
                # Only the part before (or after) the first unknown piece is certain.
                pieces = re.split(f"[{HOLE}{CONFIG_HOLE}]", text)
                known = pieces[0] if func.attr == "startswith" else pieces[-1]
                if len(pieces) == 1 or any(getattr(known, func.attr)(p) for p in parts):
                    return getattr(known, func.attr)(parts)
                if not any(p.startswith(known) if func.attr == "startswith" else p.endswith(known) for p in parts):
                    return False
            return weakest(text) if hidden(text) else RUNTIME
        if isinstance(func, ast.Attribute) and func.attr in ("read", "read_text"):
            for inner in ast.walk(func.value):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                    if inner.value.startswith("/run/secrets/"):
                        return self._secret(inner.value)
                elif isinstance(inner, (ast.Name, ast.Subscript, ast.Call)) and inner is not func.value:
                    path = self.eval(inner)
                    if isinstance(path, str) and path.startswith("/run/secrets/"):
                        return self._secret(path)
            return RUNTIME
        if isinstance(func, ast.Attribute) and func.attr == "get":
            table = self.eval(func.value)
            if isinstance(table, dict) and args:
                return self._pick(table, self.eval(args[0]), self.eval(args[1]) if len(args) > 1 else None)
        if isinstance(func, ast.Name) and func.id in ("int", "str", "bool", "float", "len") and args \
                and func.id not in self.local:
            value = self.eval(args[0])
            if hidden(value):
                return value if isinstance(value, Hidden) else (value if func.id == "str" else weakest(value))
            if func.id == "len":
                return RUNTIME
            return {"int": int, "str": str, "bool": bool, "float": float}[func.id](value)
        target = self.eval(func)
        if isinstance(target, External):
            if target.name == "os.getenv":
                return self._getenv(args)
            if target.name in ("httpx.Client", "httpx.AsyncClient", "requests.Session", "aiohttp.ClientSession"):
                base = next((k.value for k in node.keywords if k.arg == "base_url"), None)
                return Client(self.eval(base) if base is not None else "")
        if isinstance(target, Instance) and target.id.endswith(":class"):
            return Instance(target.cls, target.module, target.id.removesuffix(":class"))
        if isinstance(target, Func) and not isinstance(target.node, ast.AsyncFunctionDef):
            body = [s for s in target.node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return):
                names = [a.arg for a in target.node.args.posonlyargs + target.node.args.args]
                local: dict[str, object] = dict.fromkeys(names, RUNTIME)
                local.update(zip(names, (self.eval(a) for a in args)))
                local.update({k.arg: self.eval(k.value) for k in node.keywords if k.arg})
                inner = Scope(self.code, target.module, local, self.used)
                inner._depth, inner._busy = self._depth, self._busy
                return inner.eval(body[0].value)
        return RUNTIME

    def _getenv(self, args: list[ast.expr]) -> object:
        if not args:
            return RUNTIME
        key = self.eval(args[0])
        if hidden(key):
            return RUNTIME
        if len(args) > 1:
            return self.setting(str(key), self.eval(args[1]))
        # Not set anywhere we can see: os.getenv gives None, unless it is set outside.
        return self.setting(str(key), None)

    def _secret(self, path: str) -> object:
        found = self.code.service.secrets.get(path.rsplit("/", 1)[-1])
        if found:
            self.used.append(found)
        return CONFIG
