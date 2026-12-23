"""Built-in approvals of agent libraries. A line that looks like an approval is only one if a person really answers."""
import pytest

from moneypath.scan import scan

RULES = """version: 1
payouts: [{function: send_money}]
max_amount_paise: 500000
guards: [{function: current_user, type: authentication}]
"""
BANK = "import httpx\ndef send_money(to, amount): httpx.post('https://bank.example/pay', json={'to': to, 'amount': amount})\n"
PAY = "def pay(to: str, amount: int):\n    send_money(to, amount)\n"
OAI = "from agents import Agent, Runner, RunState, function_tool\nfrom bank import send_money\n@function_tool(needs_approval=True)\n" + PAY + "bot = Agent(name='x', tools=[pay])\n"
LOOP = OAI + "def answer(text):\n    r = Runner.run_sync(bot, text)\n    state = r.to_state()\n    for item in r.interruptions:\n        BODY\n    return Runner.run_sync(bot, state)\n"
GRAPH = "from langchain.agents import create_agent\nfrom langchain.agents.middleware import HumanInTheLoopMiddleware\nfrom langchain.tools import tool\nfrom langgraph.types import Command, interrupt\nfrom bank import send_money\n@tool\n"


def look(folder, code, env=None):
    compose = "services:\n  bot:\n    build: .\n" + ("    environment: {%s}\n" % env if env else "")
    for name, text in {"moneypath.yaml": RULES, "docker-compose.yml": compose, "bank.py": BANK, "main.py": code}.items():
        (folder / name).write_text(text, "utf-8")
    result = scan(folder)
    return result.status, " ".join(n.reason for r in result.routes for s in r.steps if s.edge for n in s.edge.notes)


@pytest.mark.parametrize("body,status", [
    ("if input('ok?') == 'y': state.approve(item)", "SAFE"), ("state.approve(item) if input('ok?') == 'y' else state.reject(item)", "SAFE"),
    ("state.approve(item)", "UNSAFE"), ("if r.interruptions: state.approve(item)", "UNSAFE"), ("if item.name != 'delete': state.approve(item)", "UNSAFE"),
    ("if input('ok?') == 'y': state.approve(item, always_approve=STICKY)", "UNSAFE"),
    ("if input('ok?') == 'y': state.approve(item, always_approve=False)", "SAFE"),
    ("if policy.allows(item): state.approve(item)", "UNKNOWN"), ("if ask_slack(item): state.approve(item)", "UNKNOWN"),
    ("input('Press enter')\n        state.approve(item)", "UNSAFE"), ("state.reject(item)", "SAFE")])
def test_who_says_yes(tmp_path, body, status):
    head = "STICKY = True\n" if "STICKY" in body else ""
    head += "import slack\nfrom rules import policy\ndef ask_slack(item): return slack.wait(item)\n"
    assert look(tmp_path, LOOP.replace("BODY", head and body).replace("def answer", head + "def answer"))[0] == status


@pytest.mark.parametrize("line,extra,status", [
    ("@app.post('/yes')", "user=Depends(current_user)", "SAFE"), ("@app.post('/yes')", "user=1", "UNKNOWN"),
    ("@app.post('/yes')", "user=Depends(get_database)", "UNKNOWN"), ("@function_tool", "user=1", "UNSAFE")])
def test_a_web_address_that_says_yes(tmp_path, line, extra, status):
    code = "import jwt\nfrom fastapi import Depends, FastAPI, Header, HTTPException\n" + OAI + f'''app = FastAPI()
def get_database(): return 1
def current_user(token: str = Header()):
    user = jwt.decode(token, KEY, algorithms=["HS256"])
    return user
{line}
def say_yes(number: str, {extra}):
    state = RunState.from_json(bot, STORE[number])
    state.approve(state.get_interruptions()[0])
    STORE[number] = state.to_json()
'''
    assert look(tmp_path, code)[0] == status


@pytest.mark.parametrize("rule,status", [
    ("lambda ctx, p, i: p['amount'] > 1000", "UNKNOWN"), ("lambda ctx, p, i: p['amount'] > 900000", "UNSAFE"),
    ("lambda ctx, p, i: True", "SAFE"), ("lambda ctx, p, i: False", "UNSAFE"), ("lambda ctx, p, i: p['to'] in NEW", "UNKNOWN"),
    ("ASK", "SAFE"), ("os.environ.get('ASK') == 'yes'", "SAFE"), ("os.environ.get('OTHER') == 'yes'", "UNKNOWN")])
def test_which_calls_are_held(tmp_path, rule, status):
    code = "import os\nASK = True\n" + OAI.replace("needs_approval=True", f"needs_approval={rule}")
    assert look(tmp_path, code, "ASK: 'yes'")[0] == status


@pytest.mark.parametrize("body,status", [
    ("if interrupt({'to': to, 'amount': amount}) == 'approve': send_money(to, amount)", "SAFE"),
    ("if interrupt({'to': to, 'amount': amount}) in ('yes', 'approve'): send_money(to, amount)", "SAFE"),
    ("if interrupt({'to': to, 'amount': amount}) != 'approve': send_money(to, amount)", "UNSAFE"),
    ("if interrupt({'to': to, 'amount': amount}) == 'reject': return 0\n    send_money(to, amount)", "UNSAFE"),
    ("if interrupt('Go on?') == 'approve': send_money(to, amount)", "UNSAFE"),  # the person never hears the amount
    ("said = interrupt({'to': to, 'amount': amount})\n    if said['type'] == 'approve': send_money(to, amount)", "SAFE"),
    ("said = interrupt({'to': to, 'amount': amount})\n    if said['type'] == 'approve': send_money(to, said['amount'])", "SAFE"),  # the person wrote it
    ("said = interrupt({'to': to, 'amount': amount})\n    amount = amount * 100\n    if said == 'approve': send_money(to, amount)", "UNSAFE"),
    ("said = interrupt({'to': to, 'amount': amount})\n    to = OTHER.pop()\n    if said == 'approve': send_money(to, amount)", "UNSAFE"),
    ("to_all = {'x': to}\n    said = interrupt({'to': to, 'amount': amount})\n    amount = later\n    if said == 'approve': send_money(to, amount)", "UNSAFE"),
    ("if amount > 1000 and interrupt({'to': to, 'amount': amount}) != 'approve': return 0\n    send_money(to, amount)", "UNKNOWN"),
    ("interrupt({'to': to, 'amount': amount})\n    send_money(to, amount)", "UNSAFE")])
def test_questions_inside_a_tool(tmp_path, body, status):
    assert look(tmp_path, GRAPH + f"def pay(to: str, amount: int, later: int = 0):\n    {body}\nbot = create_agent('m', tools=[pay])\n")[0] == status


@pytest.mark.parametrize("agent,status", [
    ("create_agent('m', tools=[pay], middleware=[HumanInTheLoopMiddleware(interrupt_on={'pay': True})])", "SAFE"),
    ("create_agent('m', tools=[pay], middleware=WATCH)", "SAFE"), ("create_agent('m', tools=TOOLS, middleware=[HumanInTheLoopMiddleware(ON)])", "SAFE"),
    ("create_agent('m', tools=[pay], middleware=[HumanInTheLoopMiddleware(interrupt_on=load())])", "UNKNOWN"),
    ("create_agent('m', tools=[pay], middleware=make())", "UNKNOWN"), ("create_agent('m', tools=[pay], interrupt_before=['tools'])", "UNKNOWN"),
    ("create_agent('m', tools=[pay], middleware=WATCH), create_agent('m', tools=pick())", "UNKNOWN"),
    ("create_agent('m', tools=[pay], middleware=WATCH), model.bind_tools([pay])", "UNSAFE")])
def test_a_watcher_belongs_to_one_agent(tmp_path, agent, status):
    code = GRAPH + PAY + f"ON = {{'pay': True}}\nTOOLS = [pay]\nWATCH = [HumanInTheLoopMiddleware(interrupt_on=ON)]\nbot = {agent}\n"
    assert look(tmp_path, code)[0] == status


ADK = "from google.adk.agents import Agent\nfrom google.adk.tools import FunctionTool\nfrom bank import send_money\n" + PAY


@pytest.mark.parametrize("code,status", [
    (ADK + "a = Agent(tools=[FunctionTool(func=pay, require_confirmation=True)])", "SAFE"), (ADK + "a = Agent(tools=[pay, FunctionTool(pay, require_confirmation=True)])", "UNSAFE"),
    (ADK + "a = Agent(tools=[FunctionTool(pay, require_confirmation=True)])\nb = Agent(tools=[pay])", "UNSAFE"), (ADK + "a = Agent(tools=choose())", "UNKNOWN"),
    (ADK + "a = Agent(tools=[FunctionTool(pay, require_confirmation=True)])\nANSWER = {'name': 'adk_request_confirmation', 'response': {'confirmed': True}}", "UNSAFE"),
    ("from pydantic_ai import Agent, FunctionToolset\nfrom bank import send_money\nbox = FunctionToolset(requires_approval=True)\n@box.tool\n" + PAY, "SAFE"),
    ("from pydantic_ai import Agent, FunctionToolset\nfrom bank import send_money\nbox = FunctionToolset(requires_approval=True)\n@box.tool(requires_approval=False)\n" + PAY, "UNSAFE"),
    ("from crewai.tools import BaseTool\nfrom bank import send_money\nclass Pay(BaseTool):\n    name: str = 'pay'\n    def _run(self, to: str, amount: int): send_money(to, amount)\n", "UNSAFE"),
    ("from mcp.server.fastmcp import FastMCP\nfrom bank import send_money\nmcp = FastMCP('x')\n@mcp.tool(needs_approval=True)\n" + PAY, "UNSAFE"),  # not a word this library knows
    ("from mcp.server.fastmcp import FastMCP\nfrom bank import send_money\nmcp = FastMCP('x')\n@mcp.tool()\nasync def pay(to: str, amount: int, ctx):\n    said = await ctx.elicit('Pay?', Yes)\n    if said.action != 'accept': return\n    send_money(to, amount)\n", "UNKNOWN"),
    ("from mcp.server.fastmcp import FastMCP\nfrom bank import send_money\nmcp = FastMCP('x')\n" + PAY + "for name, f in [('refund', pay)]: mcp.add_tool(f, name=name)\n", "UNSAFE"),
    ("from mcp.server.fastmcp import FastMCP\nfrom bank import send_money\nmcp = FastMCP('x')\n" + PAY + "for f in load(): mcp.add_tool(f)\n", "UNKNOWN")])
def test_other_libraries(tmp_path, code, status):
    assert look(tmp_path, code)[0] == status


def test_tools_behind_one_door(tmp_path):
    code = "from mcp.server.fastmcp import FastMCP\nfrom bank import send_money\nclass Inner:\n    def call(self, name, args):\n        f = getattr(self, f'_tool_{name}', None)\n        return f(args)\n" \
           "    def _tool_pay(self, args): send_money(args['to'], args['amount'])\n    def _tool_look(self, args): return 1\n" \
           "def make(name, inner):\n    def go(**kw): return inner.call(name, kw)\n    return go\nmcp = FastMCP('x')\nfor t in TABLE:\n    go = make(t['name'], Inner())\n    mcp.add_tool(fn=go, name=t['name'])\n"
    assert look(tmp_path, code)[0] == "UNSAFE"


@pytest.mark.parametrize("body,status", [
    ("said = interrupt({'to': to, 'amount': amount})\n    if said != 'approve': return 0\n    stripe.Refund.create(to, amount)", "SAFE"),
    ("said = interrupt({'to': to, 'amount': amount})\n    stripe.Refund.create(to, amount)", "UNSAFE"),
    ("stripe.Refund.create(to, amount)\n    said = interrupt({'to': to, 'amount': amount})\n    if said != 'approve': return 0", "UNSAFE"),
    ("said = interrupt({'to': to, 'amount': amount})\n    stripe.Refund.create(to, amount)\n    if said != 'approve': return 0", "UNSAFE")])
def test_a_tool_that_moves_the_money_itself(tmp_path, body, status):
    code = "import stripe\n" + GRAPH.replace("from bank import send_money\n", "") + f"def send_money(to: str, amount: int):\n    {body}\nbot = create_agent('m', tools=[send_money])\n"
    assert look(tmp_path, code)[0] == status


def test_it_says_what_is_wrong(tmp_path):
    assert "nobody is asked" in look(tmp_path, LOOP.replace("BODY", "state.approve(item)"))[1]


def test_answers_in_the_projects_own_tests_do_not_count(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_bot.py").write_text("from agents import RunState\ndef test(state, item): state.approve(item)\n", "utf-8")
    assert look(tmp_path, OAI)[0] == "SAFE"
