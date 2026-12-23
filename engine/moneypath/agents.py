"""AI tools: functions that an AI agent may call by itself, for example through an MCP server.

An agent reads text that strangers wrote, such as an email or a ticket, and that text can talk it into
calling a tool. So a tool is a door to the money, like a web address. The agent already holds the access
it needs, which is why a login does not help here, while a limit and an approval of the exact payment do.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass

from .model import NO, YES, Loc
from .pycode import Code, External, Func, Module, Scope

METHOD = "TOOL"
SERVERS = ("FastMCP", "MCPServer")
# Decorators that hand a function to an agent, by the name they are imported under.
HANDERS = {"agents.function_tool", "agents.tool.function_tool", "langchain_core.tools.tool", "langchain.tools.tool", "langchain.agents.tool",
           "crewai.tools.tool", "crewai_tools.tool", "anthropic.beta_tool", "anthropic.beta_async_tool", "strands.tool", "smolagents.tool",
           "llama_index.core.tools.tool", "google.adk.tools.tool", "claude_agent_sdk.tool", "agno.tools.tool"}
OVER_HTTP = ("streamable_http_app", "sse_app", "http_app")


@dataclass
class Tool:
    name: str
    func: Func
    loc: Loc
    below: list[ast.expr]  # decorators between the tool line and the function: they run on every call
    late: list[ast.expr]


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


def find(code: Code) -> tuple[list[Tool], set[tuple[str, Loc]]]:
    tools: list[Tool] = []
    issues: set[tuple[str, Loc]] = set()
    uses_mcp = any(_sources(m) & {"mcp", "fastmcp"} for m in code.modules.values())
    for module in list(code.modules.values()):
        scope = Scope(code, module)
        # Lines of a helper that hands over whatever function it is given. The tools are where the helper is used.
        inside = {id(n) for f in module.nodes if isinstance(f, ast.FunctionDef) and _registers(Func(module, f, "")) for n in ast.walk(f)}

        def hands_over(node: ast.expr) -> bool:
            call = node.func if isinstance(node, ast.Call) else node
            if uses_mcp and isinstance(call, ast.Name) and isinstance(helper := scope.eval(call), Func) and _registers(helper):
                return True
            if uses_mcp and isinstance(call, ast.Attribute) and call.attr in ("tool", "call_tool"):
                return _is_server(call.value, code, module)
            found = scope.eval(call)
            return isinstance(found, External) and found.name in HANDERS

        for node in module.nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines = [d for d in node.decorator_list if hands_over(d)]
                if lines:
                    at = node.decorator_list.index(lines[0])
                    tools.append(Tool(_named(lines[0], node.name, scope), Func(module, node, f"{module.file}:{node.name}:{node.lineno}"),
                                      Loc(module.file, lines[0].lineno), [d for d in node.decorator_list[at + 1:] if d not in lines],
                                      node.decorator_list[:at]))
                continue
            # mcp.add_tool(pay), mcp.tool(pay) and mcp.tool()(pay)
            if not (uses_mcp and isinstance(node, ast.Call)):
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
            if isinstance(found, Func):
                holder = node.func if isinstance(node.func, ast.Call) else ast.Call(node.func, [], node.keywords)
                tools.append(Tool(_named(holder, found.node.name, scope), found, Loc(module.file, node.lineno), list(found.node.decorator_list), []))
            else:
                issues.add(("MoneyPath cannot tell which function this AI tool runs", Loc(module.file, node.lineno)))
    if not tools and not issues:
        for module in code.modules.values():
            for node in module.nodes:
                if isinstance(node, ast.Call) and isinstance(kind := Scope(code, module).eval(node.func), External) \
                        and kind.name.rsplit(".", 1)[-1] in SERVERS and "mcp" in kind.name:
                    issues.add(("This server is made for AI agents, and MoneyPath cannot see which tools it offers", Loc(module.file, node.lineno)))
    return tools, issues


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
