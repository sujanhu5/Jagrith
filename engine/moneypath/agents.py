"""AI tools: functions that an AI agent may call by itself, for example through an MCP server.

An agent reads text that strangers wrote, such as an email or a ticket, and that text can talk it into
calling a tool. So a tool is a door to the money, like a web address. The agent already holds the access
it needs, which is why a login does not help here, while a limit and an approval of the exact payment do.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from .holds import LANG, PYDANTIC, SETTINGS, Holds, both, uses, weaker
from .guards import Verdict
from .model import MAYBE, NO, YES, Loc
from .pycode import Code, External, Func, Instance, Module, Scope

METHOD = "TOOL"
SERVERS = ("FastMCP", "MCPServer")
# Decorators that hand a function to an agent, by the name they are imported under.
HANDERS = {"agents.function_tool", "agents.tool.function_tool", "agents.decorators.tool", "langchain_core.tools.tool", "langchain.tools.tool", "langchain.agents.tool",
           "crewai.tools.tool", "crewai_tools.tool", "anthropic.beta_tool", "anthropic.beta_async_tool", "strands.tool", "smolagents.tool",
           "llama_index.core.tools.tool", "google.adk.tools.tool", "claude_agent_sdk.tool", "agno.tools.tool"}
# Objects that hand over a function by a line above it: @bot.tool
OWNERS = {"pydantic_ai.Agent", "pydantic_ai.agent.Agent", "pydantic_ai.FunctionToolset", "pydantic_ai.toolsets.FunctionToolset"}
# Calls that turn a function into a tool.
WRAPPERS = {"google.adk.tools.FunctionTool", "google.adk.tools.function_tool.FunctionTool", "google.adk.tools.LongRunningFunctionTool",
            "pydantic_ai.Tool", "pydantic_ai.tools.Tool", "langchain_core.tools.StructuredTool.from_function", "langchain.tools.StructuredTool.from_function",
            "langchain_core.tools.Tool", "langchain.tools.Tool", "langchain.agents.Tool", "langchain_core.tools.StructuredTool", "langchain.tools.StructuredTool",
            "llama_index.core.tools.FunctionTool.from_defaults"}
# Agents that take plain functions in tools=[...].
TAKERS = OWNERS | {"google.adk.agents.Agent", "google.adk.agents.LlmAgent", "google.adk.Agent", "google.adk.agents.llm_agent.Agent", "google.adk.agents.llm_agent.LlmAgent",
                   "agno.agent.Agent", "langchain.agents.create_agent", "langgraph.prebuilt.create_react_agent", "langgraph.prebuilt.ToolNode"}
BASES = ("langchain_core.tools.BaseTool", "langchain.tools.BaseTool", "crewai.tools.BaseTool", "crewai_tools.BaseTool")
LIBRARIES = ("agents", "pydantic_ai", "agno", "crewai", "langgraph", "strands", "smolagents", "google.adk", "langchain.agents")
OVER_HTTP = ("streamable_http_app", "sse_app", "http_app")


@dataclass
class Tool:
    name: str
    func: Func
    loc: Loc
    below: list[ast.expr]  # decorators between the tool line and the function: they run on every call
    late: list[ast.expr]
    asks: list[tuple[str, ast.expr, Module]] = field(default_factory=list)  # (library, its approval setting, where it is written)
    agents: list[tuple[ast.Call, Module, bool]] = field(default_factory=list)  # LangChain agents that have it: (call, file, sure)


def _sources(module: Module) -> set[str]:
    return {source.split(".")[0] for source, _ in [*module.imports.values(), *module.inner_imports.values()]}


def _is_server(node: ast.expr, code: Code, module: Module) -> bool:
    """Is this the server object of an MCP library? Names that arrive as an argument count too: def register(mcp)."""
    if isinstance(node, ast.Name):
        found = code.lookup_inner(module, node.id)
        if isinstance(found, tuple):
            if not isinstance(found[1], ast.Call):
                return False
            kind = Scope(code, found[0]).eval(found[1].func)
            return isinstance(kind, External) and kind.name.rsplit(".", 1)[-1] in (*SERVERS, "Server") and "mcp" in kind.name
        made = [n.value for n in module.nodes if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)]
        if made:
            return any(isinstance(v, ast.Call) and ast.unparse(v.func).rsplit(".", 1)[-1] in SERVERS for v in made)
        return found is None
    return isinstance(node, ast.Attribute)  # self.mcp, app.mcp


def _registers(helper: Func) -> bool:
    """def tool(): def wrap(fn): return mcp.tool()(fn): a decorator of the project's own that hands functions over."""
    for part in ast.walk(helper.node):
        if isinstance(part, ast.FunctionDef) and part.args.args:
            mine = part.args.args[0].arg
            for call in ast.walk(part):
                if isinstance(call, ast.Call) and any(isinstance(a, ast.Name) and a.id == mine for a in [*call.args, *(k.value for k in call.keywords)]):
                    name = call.func.func if isinstance(call.func, ast.Call) else call.func
                    if isinstance(name, ast.Attribute) and name.attr in ("tool", "add_tool"):
                        return True
    return False


def _named(call: ast.expr, func: str, scope: Scope) -> str:
    if isinstance(call, ast.Call):
        given = next((k.value for k in call.keywords if k.arg in ("name", "name_override")), None)
        if given is None and call.args and isinstance(call.args[0], ast.Constant):
            given = call.args[0]
        if given is not None and isinstance(value := scope.eval(given), str) and value.isprintable() and " " not in value and value:
            return value
    return func


def _value(node: ast.expr | None, code: Code, module: Module) -> tuple[ast.expr | None, Module]:
    """Follows a name to the expression that it stands for, at the top of a file or inside a function."""
    for _ in range(5):
        if not isinstance(node, ast.Name):
            break
        found = code.lookup_inner(module, node.id)
        if isinstance(found, tuple):
            module, node = found
            continue
        made = [n.value for n in module.nodes if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)]
        if found is not None or len(made) != 1:
            break
        node = made[0]
    return node, module


def _items(node: ast.expr | None, code: Code, module: Module) -> tuple[list[tuple[ast.expr, Module]], bool]:
    """The parts of a written-out list, and whether that is all of them."""
    node, module = _value(node, code, module)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        out, sure = [], True
        for one in node.elts:
            inner, complete = _items(one.value, code, module) if isinstance(one, ast.Starred) else ([(one, module)], True)
            out, sure = out + inner, sure and complete
        return out, sure
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        (a, x), (b, y) = _items(node.left, code, module), _items(node.right, code, module)
        return a + b, x and y
    return [], node is None


def _kind(node: ast.expr, code: Code, module: Module) -> str:
    if isinstance(node, ast.Name) and isinstance(found := code.lookup_inner(module, node.id), External):
        return found.name
    found = Scope(code, module).eval(node)
    return found.name if isinstance(found, External) else ""


def _library(name: str) -> str:
    root = name.split(".")[0]
    return LANG if root.startswith("langchain") else root


def _keywords(call: ast.expr) -> dict[str, ast.expr]:
    return {k.arg: k.value for k in call.keywords if k.arg} if isinstance(call, ast.Call) else {}


def _asks(name: str, call: ast.expr, module: Module) -> list[tuple[str, ast.expr, Module]]:
    """needs_approval=... and the like, when the library really knows that word."""
    library = _library(name)
    given = _keywords(call).get(SETTINGS.get(library, ""))
    return [(library, given, module)] if given is not None else []


def _owner(node: ast.expr, code: Code, module: Module) -> ast.Call | None:
    """bot in @bot.tool: the call that made it."""
    made, where = _value(node, code, module)
    return made if isinstance(made, ast.Call) and _kind(made.func, code, where) in OWNERS else None


def _from_table(given: ast.expr, node: ast.Call, code: Code, module: Module) -> list[tuple[str, ast.expr, Module]]:
    """for name, fn in TOOLS.items(): mcp.add_tool(fn, name=name) -> every (name, function) of the table."""
    if not isinstance(given, ast.Name):
        return []
    for loop in module.nodes:
        if not (isinstance(loop, (ast.For, ast.comprehension)) and (isinstance(loop, ast.comprehension) or any(n is node for n in ast.walk(loop)))):
            continue
        names = [n.id for n in ast.walk(loop.target) if isinstance(n, ast.Name)]
        if given.id not in names:
            continue
        table, part = loop.iter, ""
        if isinstance(table, ast.Call) and isinstance(table.func, ast.Attribute) and table.func.attr in ("items", "values") and not table.args:
            table, part = table.func.value, table.func.attr
        made, where = _value(table, code, module)
        if isinstance(made, ast.Dict) and part and None not in made.keys:
            if part == "items" and (len(names) != 2 or names[1] != given.id):
                return []
            return [(k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else "", v, where) for k, v in zip(made.keys, made.values)]
        rows, sure = _items(table, code, module) if not part else ([], False)
        if not sure:
            return []
        if len(names) == 1:
            return [("", one, place) for one, place in rows]
        at = names.index(given.id)
        if all(isinstance(one, (ast.Tuple, ast.List)) and len(one.elts) == len(names) for one, _ in rows):
            return [(next((e.value for e in one.elts if isinstance(e, ast.Constant) and isinstance(e.value, str) and " " not in e.value), ""), one.elts[at], place)
                    for one, place in rows]
    return []


def _dispatched(code: Code) -> list[tuple[str, Func]]:
    """getattr(self, f"_tool_{name}"): every method that starts like this answers for the tool of that name."""
    out = []
    for module in code.modules.values():
        for cls in [n for n in module.nodes if isinstance(n, ast.ClassDef)]:
            for call in ast.walk(cls):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "getattr" and len(call.args) > 1 \
                        and isinstance(call.args[0], ast.Name) and call.args[0].id == "self" and isinstance(call.args[1], ast.JoinedStr) \
                        and len(call.args[1].values) == 2 and isinstance(start := call.args[1].values[0], ast.Constant) and len(str(start.value)) > 2:
                    owner = Instance(cls, module, f"{module.file}:{cls.name}")
                    out += [(item.name.removeprefix(start.value), Func(module, item, f"{module.file}:{cls.name}.{item.name}", owner))
                            for item in cls.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith(start.value)]
    return out


def find(code: Code) -> tuple[list[Tool], set[tuple[str, Loc]]]:
    tools: list[Tool] = []
    issues: set[tuple[str, Loc]] = set()
    uses_mcp = any(_sources(m) & {"mcp", "fastmcp"} for m in code.modules.values())
    lists: list[tuple[ast.Call, str, Module]] = []

    def add(name: str, given: ast.expr | None, place: Module, asks: list, loc: Loc | None = None) -> Tool | None:
        """Without a line of its own, such as a tool from a list, a tool is shown where its function is written."""
        found = Scope(code, place).eval(given)
        if not isinstance(found, Func):
            return None
        tools.append(Tool(name or found.node.name, found, loc or found.loc, list(found.node.decorator_list), [], asks))
        return tools[-1]

    for module in list(code.modules.values()):
        scope = Scope(code, module)
        # Lines of a helper that hands over whatever function it is given. The tools are where the helper is used.
        inside = {id(n) for f in module.nodes if isinstance(f, ast.FunctionDef) and _registers(Func(module, f, "")) for n in ast.walk(f)}

        def hands_over(node: ast.expr) -> list | None:
            """None if this line hands over nothing. Otherwise the approval settings written there."""
            call = node.func if isinstance(node, ast.Call) else node
            if uses_mcp and isinstance(call, ast.Name) and isinstance(helper := scope.eval(call), Func) and _registers(helper):
                return []
            if isinstance(call, ast.Attribute) and call.attr in ("tool", "tool_plain") and uses(module, PYDANTIC):
                owner = _owner(call.value, code, module)
                if owner is not None or isinstance(call.value, ast.Name) and code.lookup_inner(module, call.value.id) is None:
                    own = _asks(PYDANTIC, node, module)
                    return own or (_asks(PYDANTIC, owner, module) if owner is not None else [])
            if uses_mcp and isinstance(call, ast.Attribute) and call.attr in ("tool", "call_tool"):
                return [] if _is_server(call.value, code, module) else None
            name = _kind(call, code, module)
            return _asks(name, node, module) if name in HANDERS else None

        for node in module.nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines = [d for d in node.decorator_list if hands_over(d) is not None]
                if lines:
                    at = node.decorator_list.index(lines[0])
                    tools.append(Tool(_named(lines[0], node.name, scope), Func(module, node, f"{module.file}:{node.name}:{node.lineno}"),
                                      Loc(module.file, lines[0].lineno), [d for d in node.decorator_list[at + 1:] if d not in lines],
                                      node.decorator_list[:at], hands_over(lines[0])))
                continue
            if isinstance(node, ast.ClassDef) and any(_kind(b, code, module) in BASES for b in node.bases):
                owner = Instance(node, module, f"{module.file}:{node.name}")
                body = next((m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name in ("_run", "_arun")), None)
                title = next((s.value.value for s in node.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Constant)
                              and ast.unparse(s.targets[0] if isinstance(s, ast.Assign) else s.target) == "name"), node.name)
                if body is not None:
                    tools.append(Tool(str(title).replace(" ", "_"), Func(module, body, f"{module.file}:{node.name}.{body.name}", owner),
                                      Loc(module.file, node.lineno), [], []))
                continue
            if not isinstance(node, ast.Call):
                continue
            kind = _kind(node.func, code, module)
            if kind in WRAPPERS:  # FunctionTool(pay, require_confirmation=True)
                words = _keywords(node)
                given = next((words[w] for w in ("func", "function", "fn", "coroutine", "async_fn") if w in words), None) or next(
                    (a for a in node.args if isinstance(scope.eval(a), Func)), None)
                named = words.get("name")
                if given is not None and add(scope.eval(named) if isinstance(named, ast.Constant) else "", given, module, _asks(kind, node, module), Loc(module.file, node.lineno)):
                    continue
                issues.add(("Jagrith cannot tell which function this AI tool runs", Loc(module.file, node.lineno)))
                continue
            if kind in TAKERS or isinstance(node.func, ast.Attribute) and node.func.attr == "bind_tools":
                lists.append((node, kind, module))
                continue
            # mcp.add_tool(pay), mcp.tool(pay) and mcp.tool()(pay)
            if not uses_mcp:
                continue
            given = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "fn"), None)
            if given is None or id(node) in inside:
                continue
            inner = node.func.func if isinstance(node.func, ast.Call) else node.func
            wanted = ("tool",) if isinstance(node.func, ast.Call) else ("add_tool", "tool")
            if not (isinstance(inner, ast.Attribute) and inner.attr in wanted and _is_server(inner.value, code, module)):
                continue
            if isinstance(given, ast.Constant):
                continue
            if isinstance(given, ast.Call) and ast.unparse(given.func).endswith("from_function") and given.args:
                given = given.args[0]
            found = scope.eval(given)
            loc = Loc(module.file, node.lineno)
            if isinstance(found, Func):
                holder = node.func if isinstance(node.func, ast.Call) else ast.Call(node.func, [], node.keywords)
                tools.append(Tool(_named(holder, found.node.name, scope), found, loc, list(found.node.decorator_list), []))
                continue
            rows = _from_table(given, node, code, module)
            if rows and all([add(name, one, place, []) for name, one, place in rows]):
                continue
            made = _value(given, code, module)[0]
            builder = scope.eval(made.func) if isinstance(made, ast.Call) else None
            called = {n.func.attr for n in ast.walk(builder.node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)} if isinstance(builder, Func) else set()
            behind = [(name, func) for name, func in _dispatched(code) if any(
                isinstance(m, ast.FunctionDef) and m.name in called and "getattr" in ast.unparse(m) for m in func.owner.cls.body)]
            if behind:  # one function stands in for all tools, and passes the call on by name
                tools += [Tool(name, func, func.loc, [], []) for name, func in behind]
            else:
                issues.add(("Jagrith cannot tell which function this AI tool runs", loc))

    known = {id(t.func.node) for t in tools if t.func.node.decorator_list and t.loc.line < t.func.node.lineno}  # made into tools by a line above them
    for call, kind, module in lists:
        words = _keywords(call)
        listed = words.get("tools", next(iter(call.args), None) if kind.endswith(("FunctionToolset", "ToolNode")) or not kind else
                           call.args[1] if kind.startswith("langgraph") and len(call.args) > 1 else None)
        rows, sure = _items(listed, code, module)
        here = {id(f.node) for one, place in rows if isinstance(f := Scope(code, place).eval(one), Func)}
        if kind:
            for one, place in rows:
                found = Scope(code, place).eval(one)
                if isinstance(found, Func) and id(found.node) not in known:
                    add("", one, place, _asks(kind, call, module) if kind in OWNERS else [])
            if not sure and not kind.startswith("lang"):
                issues.add(("Jagrith cannot tell which tools this AI agent has", Loc(module.file, call.lineno)))
        if kind.startswith("lang") or not kind:
            wrapped = {ast.unparse(one) for one, _ in rows}
            for tool in tools:
                holder = next((ast.unparse(t) for n in tool.func.module.nodes if isinstance(n, ast.Assign) and n.lineno == tool.loc.line for t in n.targets), None)
                if id(tool.func.node) in here or holder in wrapped or not sure:
                    tool.agents.append((call, module, sure))

    if not tools and not issues:
        for module in code.modules.values():
            for node in module.nodes:
                if isinstance(node, ast.Call) and (name := _kind(node.func, code, module)):
                    last, loc = name.rsplit(".", 1)[-1], Loc(module.file, node.lineno)
                    if last in SERVERS and "mcp" in name:
                        issues.add(("This server is made for AI agents, and Jagrith cannot see which tools it offers", loc))
                    elif name.startswith(LIBRARIES) and re.search(r"Agent$|^create_\w*agent$", last) and "tools" in _keywords(node):
                        issues.add(("Jagrith cannot tell which tools this AI agent has", loc))
    return tools, issues


def held(tool: Tool, holds: Holds) -> dict[str, Verdict] | None:
    """What the library itself does before it runs this tool."""
    found = [v for library, value, module in tool.asks if (v := holds.setting(library, value, module))]
    result = found[0] if found else None
    if tool.agents:
        each = [_watched(tool, call, module, sure, holds) for call, module, sure in tool.agents]
        worst = each[0]
        for one in each[1:]:
            worst = weaker(worst, one)
        result = worst
    return result


def _watched(tool: Tool, call: ast.Call, module: Module, sure: bool, holds: Holds) -> dict[str, Verdict]:
    """LangChain asks a person through a middleware of the agent, so each agent that has the tool needs it."""
    loc = Loc(module.file, call.lineno)
    words = _keywords(call)
    parts, complete = _items(words.get("middleware"), holds.code, module)
    for one, place in parts:
        one, place = _value(one, holds.code, place)
        if not (isinstance(one, ast.Call) and _kind(one.func, holds.code, place).endswith(".HumanInTheLoopMiddleware")):
            continue
        table, where = _value(_keywords(one).get("interrupt_on", next(iter(one.args), None)), holds.code, place)
        if not isinstance(table, ast.Dict) or None in table.keys or not all(isinstance(k, ast.Constant) for k in table.keys):
            return both(MAYBE, "Jagrith cannot tell which tools need a person", loc)
        value = next((v for k, v in zip(table.keys, table.values) if k.value == tool.name), None)
        if value is None:
            continue
        value, where = _value(value, holds.code, where)
        if isinstance(value, ast.Dict):  # {"allowed_decisions": [...], "when": rule}
            when = next((v for k, v in zip(value.keys, value.values) if isinstance(k, ast.Constant) and k.value == "when"), None)
            return holds.setting(LANG, when if when is not None else ast.copy_location(ast.Constant(True), value), where)
        return holds.setting(LANG, value, where)
    if not complete:
        return both(MAYBE, "Jagrith cannot read everything that watches this agent", loc)
    if "interrupt_before" in words:
        return both(MAYBE, "this agent stops before its tools, and Jagrith cannot see who lets it go on", loc)
    return both(NO if sure else MAYBE, "this AI agent runs the tool without asking a person" if sure else "Jagrith cannot tell which tools this AI agent has", loc)


def login(code: Code) -> int:
    """NO when these tools are served to other computers and nothing asks who is calling."""
    remote = guarded = False
    for module in code.modules.values():
        if not _sources(module) & {"mcp", "fastmcp"}:
            continue
        for node in module.nodes:
            if isinstance(node, ast.Attribute) and node.attr in OVER_HTTP:
                remote = True
            elif isinstance(node, ast.Call):
                words = {k.arg: k.value for k in node.keywords}
                name = ast.unparse(node.func).rsplit(".", 1)[-1]
                host = words.get("host")
                if name in ("run", "run_async", "run_http_async", "run_streamable_http_async", "run_sse_async", *SERVERS) and host is not None \
                        and Scope(code, module).eval(host) not in ("127.0.0.1", "localhost", "::1"):
                    remote = True
                if name in SERVERS and any(k in words and not (isinstance(words[k], ast.Constant) and words[k].value is None)
                                           for k in ("auth", "auth_server_provider", "token_verifier")):
                    guarded = True  # the library itself then refuses callers without a valid token
    return NO if remote and not guarded else YES
