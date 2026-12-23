"""Tools of an AI agent are doors to the money. Text from a stranger can open them."""
import pytest

from moneypath.scan import diff, scan

RULES = """version: 1
payouts: [{function: send_money}]
max_amount_paise: 1000
guards:
  - {function: current_user, type: authentication}
  - {function: check_limit, type: amount_limit}
  - {function: need_approval, type: approval}
"""
COMPOSE = "services:\n  bot:\n    build: .\n"
HEAD = '''import asyncio, os
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("shop")
def send_money(who, amount): bank(who, amount)
def check_limit(amount):
    if amount > 1000: raise ValueError("too much")
def need_approval(payment_id):
    record = APPROVALS.get(payment_id)
    if record is None or record["status"] != "approved": raise PermissionError()
'''
PAY = "    check_limit(amount)\n    need_approval(payment_id)\n    send_money(who, amount)\n"
ARGS = "(who: str, amount: int, payment_id: str)"


def project(folder, code, compose=COMPOSE, **files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in {"moneypath.yaml": RULES, "docker-compose.yml": compose, "main.py": code, **{k + ".py": v for k, v in files.items()}}.items():
        (folder / name).write_text(text, "utf-8")
    return folder


def doors(result):
    return {s.node.label: r.status for r in (*result.routes, *result.protected) for s in r.steps if s.node.kind == "endpoint"}


@pytest.mark.parametrize("head,line", [
    (HEAD, "@mcp.tool()"), (HEAD, "@mcp.tool"), (HEAD, '@mcp.tool(name="pay", description="Pay somebody")'), (HEAD, '@mcp.tool("pay")'),
    (HEAD.replace("mcp.server.fastmcp", "fastmcp"), "@mcp.tool"),
    (HEAD.replace("from mcp.server.fastmcp import FastMCP", "from mcp.server.mcpserver import MCPServer").replace("FastMCP(", "MCPServer("), "@mcp.tool()"),
    (HEAD.replace("from mcp.server.fastmcp import FastMCP\nmcp = FastMCP(\"shop\")", "from agents import function_tool"), "@function_tool"),
    (HEAD.replace("from mcp.server.fastmcp import FastMCP\nmcp = FastMCP(\"shop\")", "from langchain_core.tools import tool"), "@tool"),
    (HEAD.replace("from mcp.server.fastmcp import FastMCP\nmcp = FastMCP(\"shop\")", "from langchain_core.tools import tool"), '@tool("pay")')])
def test_a_tool_is_a_door(tmp_path, head, line):
    bad = scan(project(tmp_path / "a", f"{head}\n{line}\ndef pay{ARGS}:\n    send_money(who, amount)\n"))
    assert doors(bad) == {"TOOL pay": "UNSAFE"} and bad.routes[0].missing == ("amount_limit", "approval")
    assert doors(scan(project(tmp_path / "b", f"{head}\n{line}\ndef pay{ARGS}:\n{PAY}"))) == {"TOOL pay": "SAFE"}


@pytest.mark.parametrize("code", [
    f"def pay{ARGS}:\n    send_money(who, amount)\nmcp.add_tool(pay)\n", f"def pay{ARGS}:\n    send_money(who, amount)\nmcp.tool()(pay)\n",
    f"def pay{ARGS}:\n    send_money(who, amount)\nmcp.tool(pay)\n",
    f"def register(server):\n    @server.tool()\n    def pay{ARGS}:\n        send_money(who, amount)\nregister(mcp)\n",
    f"class Bot:\n    def __init__(self):\n        self.mcp = mcp\n        @self.mcp.tool()\n        def pay{ARGS}: send_money(who, amount)\n"])
def test_other_ways_to_hand_over_a_tool(tmp_path, code):
    assert doors(scan(project(tmp_path, HEAD + code))) == {"TOOL pay": "UNSAFE"}


def test_one_function_that_answers_for_every_tool(tmp_path):
    code = HEAD.replace("fastmcp import FastMCP", "lowlevel import Server").replace("FastMCP(", "Server(") + '''
@mcp.call_tool()
async def handle(name, arguments):
    if name == "look": return look()
    if name == "pay": send_money(arguments["who"], arguments["amount"])
'''
    assert doors(scan(project(tmp_path, code))) == {"TOOL handle": "UNSAFE"}


def test_a_tool_that_cannot_be_named_is_not_called_safe(tmp_path):
    code = HEAD + f"@mcp.tool()\ndef pay{ARGS}:\n{PAY}\nmcp.add_tool(pick())\n"
    assert scan(project(tmp_path, code)).status == "UNKNOWN"


@pytest.mark.parametrize("code", ["thing = Board()\n@thing.tool()\ndef pay(who, amount): send_money(who, amount)\n",
                                  "@mcp.resource('x://y')\ndef pay(who, amount): return 1\n", "@mcp.tool()\ndef look(x): return x\n"])
def test_things_that_are_not_ways_to_the_money(tmp_path, code):
    result = scan(project(tmp_path, HEAD + code))
    assert result.status == "UNKNOWN" and not result.routes  # nothing leads to the money, which is never called SAFE


CHECK = '''
def wrap(tool):
    @wraps(tool)
    async def checked(*args, **kwargs):
        LINE
        return await tool(*args, **kwargs)
    return checked
'''


@pytest.mark.parametrize("order,line,status", [
    ("@mcp.tool()\n@need_approval", "check_it(kwargs)", "yes"), ("@need_approval\n@mcp.tool()", "check_it(kwargs)", "no"),
    ("@mcp.tool()\n@need_approval", "await asyncio.to_thread(check_it, kwargs)", "yes"),
    ("@mcp.tool()\n@need_approval", "asyncio.to_thread(check_it, kwargs)", "no"),  # never awaited, so it never runs
    ("@mcp.tool()\n@need_approval", "pass", "no")])
def test_checks_written_around_a_tool(tmp_path, order, line, status):
    code = HEAD.replace("def need_approval(payment_id):", "def check_it(kwargs):").replace("APPROVALS.get(payment_id)", "APPROVALS.get(kwargs['payment_id'])") \
        + "from functools import wraps" + CHECK.replace("wrap(", "need_approval(").replace("LINE", line) \
        + f"{order}\nasync def pay{ARGS}:\n    check_limit(amount)\n    send_money(who, amount)\n"
    route, = [*(r := scan(project(tmp_path, code))).routes, *r.protected]
    assert ("approval" not in (*route.missing, *route.unconfirmed)) is (status == "yes")


@pytest.mark.parametrize("server,ports,login", [
    ('mcp.run()', True, True), ('mcp.run(transport="http", host="0.0.0.0")', True, False), ('mcp.run(transport="http", host="0.0.0.0")', False, True),
    ('mcp.run(transport="http", host="127.0.0.1")', True, True), ("app = mcp.streamable_http_app()", True, False),
    ("app = mcp.streamable_http_app()  # AUTH", True, True)])
def test_a_login_matters_only_when_strangers_can_call_the_tools(tmp_path, server, ports, login):
    head = HEAD.replace('FastMCP("shop")', 'FastMCP("shop", auth=Tokens())') if "AUTH" in server else HEAD
    compose = COMPOSE + ('    ports: ["80:80"]\n' if ports else "")
    route, = scan(project(tmp_path, f"{head}\n@mcp.tool()\ndef pay{ARGS}: send_money(who, amount)\n{server}\n", compose)).routes
    assert ("authentication" not in route.missing) is login


def test_a_web_call_never_lands_on_a_tool(tmp_path):
    code = HEAD.replace("import asyncio, os", "import asyncio, os, requests\nfrom fastapi import FastAPI\napp = FastAPI()") \
        + f'@mcp.tool()\ndef pay{ARGS}:\n{PAY}\n@app.get("/x")\ndef x(u): requests.request("POST", u)\n'
    result = scan(project(tmp_path, code, COMPOSE + '    ports: ["80:80"]\n'))
    assert not any(s.edge and s.edge.label == "calls" and "TOOL" in s.node.id for r in (*result.routes, *result.protected) for s in r.steps)


def test_a_change_that_gives_the_ai_a_payout_is_new(tmp_path):
    old = project(tmp_path / "old", HEAD + "@mcp.tool()\ndef look(x): return x\n")
    result = diff(old, project(tmp_path / "new", HEAD + f"@mcp.tool()\ndef look(x): return x\n@mcp.tool()\ndef pay{ARGS}:\n    send_money(who, amount)\n"))
    route, = result.new_routes
    assert route.status == "UNSAFE" and route.steps[1].node.label == "AI agent"


# -- first met in other people's projects ---------------------------------
SERVICE = '''
class Service:
    def send_money(self, who, amount):
        BODY
        self.bank.push(who, amount)
service = Service()
@mcp.tool()
def pay(who: str, amount: int): return service.send_money(who, amount)
'''


@pytest.mark.parametrize("body,limit,approval", [
    ("if amount > self.config.max_refund: raise Denied()", "unsure", "no"),
    ("if amount > self.policy.auto_limit: return self.hold(Status.PENDING_APPROVAL)", "unsure", "unsure"),
    ("if judge(amount, self.policy) == 'needs_approval': return 'held'", "unsure", "unsure"),
    ("if amount > self.balance: raise Denied()", "unsure", "no"), ("log('this needs approval, limit is 5')", "no", "no"),
    ("if self.tries > self.max_attempts: raise Denied()", "no", "no")])
def test_a_check_that_cannot_be_proven_is_not_called_missing_and_never_safe(tmp_path, body, limit, approval):
    code = HEAD.replace("def send_money(who, amount): bank(who, amount)\n", "") + SERVICE.replace("BODY", body) \
        + "def judge(amount, policy):\n    if amount > policy.limit: return 'needs_approval'\n    return 'ok'\n"
    result = scan(project(tmp_path, code))
    assert result.status != "SAFE"
    route = result.routes[0]
    say = {k: "no" if g in route.missing else "unsure" if g in route.unconfirmed else "yes" for k, g in (("limit", "amount_limit"), ("approval", "approval"))}
    assert say == {"limit": limit, "approval": approval}


@pytest.mark.parametrize("helper", ["def give():\n    def wrap(fn):\n        if OFF: return fn\n        return mcp.tool()(fn)\n    return wrap\n",
                                    "def give():\n    def wrap(fn):\n        mcp.add_tool(fn=fn, name=fn.__name__)\n        return fn\n    return wrap\n"])
def test_a_decorator_of_the_projects_own(tmp_path, helper):
    result = scan(project(tmp_path, HEAD + helper + "@give()\ndef pay(who: str, amount: int): send_money(who, amount)\n"))
    assert doors(result) == {"TOOL pay": "UNSAFE"} and not result.issues


def test_tools_from_a_table_are_not_called_safe(tmp_path):
    code = HEAD + f"@mcp.tool()\ndef pay{ARGS}:\n{PAY}\nfor one in TABLE: mcp.add_tool(fn=make(one), name=one)\n"
    assert scan(project(tmp_path, code)).status == "UNKNOWN"
