"""Finding, fixing and proving the tools of an AI agent, without any setup file."""
import ast
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # the shared helpers live beside this file

from moneypath_check import comment, tool_guards
from moneypath_check.review import review_files
from moneypath_check.workspace import Checks
from test_check import make

SERVER = '''"""A shop."""
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("shop")
SHOP = {"balance": 9000}
def send_refund(customer: str, amount: int): SHOP["balance"] -= amount
@mcp.tool()
def refund_customer(customer: str, amount: int) -> str:
    """Give money back."""
    send_refund(customer, amount)
    return "done"
'''


def fixed(tmp_path, code, **files):
    checks = Checks(tmp_path / "w")
    check = checks.from_folder(str(make(tmp_path / "p", {"server.py": code, **files})))
    checks.repair(check)
    return check


@pytest.mark.parametrize("word", ["def", "async def"])
def test_a_tool_is_found_fixed_and_proven_closed(tmp_path, word):
    check = fixed(tmp_path, SERVER.replace("def refund_customer", f"{word} refund_customer"))
    door, = check.doors
    assert door["address"] == "TOOL refund_customer" and door["missing"] == ["amount_limit", "approval"]
    assert check.fix["result_after"] == "SAFE" and check.fix["left"] == []
    text = check.files["server.py"].decode()
    assert text.index("@mcp.tool()") < text.index("@moneypath_amount_limit_tool") < text.index("@moneypath_approval_tool") < text.index(f"{word} refund_customer")
    assert set(check.files) == {"server.py", "moneypath_tools.py", "tests/test_moneypath_tools.py"}


def test_what_cannot_be_fixed_is_said(tmp_path):
    check = fixed(tmp_path, SERVER.replace("amount: int) -> str", "order: int) -> str").replace("send_refund(customer, amount)", "send_refund(customer, price(order))"))
    assert [(x["check"]) for x in check.fix["left"]] == ["amount limit"] and check.fix["result_after"] != "SAFE"
    check = fixed(tmp_path / "2", SERVER + 'mcp.run(transport="http", host="0.0.0.0")\n')
    assert [x["check"] for x in check.fix["left"]] == ["login"]


def test_a_web_app_and_ai_tools_in_one_folder(tmp_path):
    web = '\nfrom fastapi import FastAPI\nfrom pydantic import BaseModel\napp = FastAPI()\nclass Pay(BaseModel):\n    customer: str\n    amount: int\n' \
          '@app.post("/refund")\ndef refund(body: Pay): send_refund(body.customer, body.amount)\n'
    check = fixed(tmp_path, SERVER + web)
    assert {d["address"] for d in check.doors} == {"POST /refund", "TOOL refund_customer"} and check.fix["result_after"] == "SAFE"
    assert {"moneypath_guards.py", "moneypath_tools.py"} <= set(check.files) and len(check.proof) == 2


def test_a_pull_request_that_hands_a_payout_to_the_ai_is_blocked():
    old = SERVER.replace("@mcp.tool()\ndef refund_customer", "def refund_customer") + "@mcp.tool()\ndef look(x: int): return x\n"
    found = review_files({"server.py": old.encode()}, {"server.py": SERVER.encode()})
    assert found.verdict == "blocked" and "TOOL refund" in comment.markdown(found) and "::error file=server.py" in comment.marks(found)


# -- the generated checks, really run -------------------------------------
KEY = "k" * 40


@pytest.fixture
def guards(tmp_path, monkeypatch):
    (tmp_path / "g.py").write_text(tool_guards.write({False}, {"limit": ("amount", False)}, 500), "utf-8")
    spec = importlib.util.spec_from_file_location("g", tmp_path / "g.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name, value in {"MONEYPATH_DESK": "desk", "MONEYPATH_APPROVAL_KEY": KEY, "MONEYPATH_APPROVAL_DB": str(tmp_path / "u.db")}.items():
        monkeypatch.setenv(name, value)
    paid = []

    @module.limit
    @module.moneypath_approval_tool
    def pay(who: str, amount: int, note: str = "none"):
        paid.append((who, amount))
    return module, pay, paid


def signed(module, body, number="n1", until=None):
    until = str(until or int(time.time()) + 60)
    return f"{number}.{until}.{module._sign('TOOL', 'pay', body, number, until)}"


def test_only_the_exact_approved_payment_goes_through_and_once(guards):
    module, pay, paid = guards
    seen = []
    module._ask_desk = lambda method, address, body: seen.append(json.loads(body)) or signed(module, body)
    pay("asha", 100)
    assert paid == [("asha", 100)] and seen == [{"who": "asha", "amount": 100, "note": "none"}]  # the default is shown to the approver too
    with pytest.raises(module.PaymentRefused, match="already used"):
        pay("asha", 100)
    other = json.dumps({"amount": 100, "note": "none", "who": "asha"}, sort_keys=True).encode()
    module._ask_desk = lambda method, address, body: signed(module, other, "n2")
    for args in (("mallory", 100), ("asha", 101)):
        with pytest.raises(module.PaymentRefused, match="not for this payment"):
            pay(*args)
    module._ask_desk = lambda method, address, body: signed(module, body, "n3", 1)
    with pytest.raises(module.PaymentRefused, match="expired"):
        pay("asha", 100)
    assert len(paid) == 1


@pytest.mark.parametrize("amount", [501, "9e9", 0, -5, "NaN", "Infinity", None, True, "x"])
def test_amounts_that_are_refused(guards, amount):
    module, pay, paid = guards
    module._ask_desk = lambda method, address, body: signed(module, body)
    with pytest.raises(module.PaymentRefused):
        pay("asha", amount)
    assert paid == []


def test_it_stays_shut_without_the_desk_or_its_key(guards, monkeypatch):
    module, pay, paid = guards
    monkeypatch.setenv("MONEYPATH_APPROVAL_KEY", "short")
    with pytest.raises(module.PaymentRefused):
        pay("asha", 100)
    monkeypatch.delenv("MONEYPATH_DESK")
    with pytest.raises(module.PaymentRefused, match="not connected"):
        pay("asha", 100)
    assert paid == []


def test_something_a_person_could_not_read_is_refused(guards):
    module, pay, paid = guards
    module._ask_desk = lambda method, address, body: signed(module, body)
    with pytest.raises(module.PaymentRefused, match="could not read"):
        pay(object(), 100)


@pytest.mark.parametrize("approvals,limits", [(set(), {"limit": ("amount", True)}), ({True, False}, {}), ({True}, {"a": ("x", False)})])
def test_the_file_is_always_valid(approvals, limits):
    text = tool_guards.write(approvals, limits, 5)
    tree = ast.parse(text)
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names = {(a.asname or a.name).split(".")[0] for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert names <= used and hashlib


@pytest.mark.parametrize("name", ["Jagrith", "MoneyPath"])
def test_files_from_before_the_new_name_are_still_ours(tmp_path, name):
    """The product was called MoneyPath. A project that was fixed then can be fixed again now."""
    old = fixed(tmp_path / "a", SERVER).files["moneypath_tools.py"].decode().replace("Jagrith", name)
    again = fixed(tmp_path / "b", SERVER, **{"moneypath_tools.py": old, "tests/test_moneypath_tools.py": f'"""Proof, written by {name}."""\n'})
    assert again.fix["result_after"] == "SAFE" and again.proof


def test_somebody_elses_file_is_never_overwritten(tmp_path):
    from moneypath.model import ToolError
    with pytest.raises(ToolError, match="not written by Jagrith"):
        fixed(tmp_path, SERVER, **{"moneypath_tools.py": '"""My own file."""\n'})


@pytest.mark.parametrize("code", [
    "from google.adk.agents import Agent\nfrom bank import send_money\ndef look(n): return n\ndef pay(to: str, amount: int):\n    send_money(to, amount)\nroot = Agent(tools=[look, pay])\n",
    "from pydantic_ai import Agent\nfrom bank import send_money\nbot = Agent('m')\n@bot.tool_plain\ndef pay(to: str, amount: int):\n    send_money(to, amount)\n",
    "from fastmcp import FastMCP\nfrom bank import send_money\nmcp = FastMCP('x')\ndef look(n): return n\ndef pay(to: str, amount: int):\n    send_money(to, amount)\n"
    "for f in [look, pay]: mcp.add_tool(f)\n"])
def test_tools_from_lists_and_other_libraries_are_found_and_fixed(tmp_path, code):
    source = tmp_path / "source"
    source.mkdir()
    (source / "bank.py").write_text("import httpx\ndef send_money(to, amount): httpx.post('https://bank.example/pay', json={'to': to, 'amount': amount})\n", "utf-8")
    (source / "main.py").write_text(code, "utf-8")
    checks = Checks(tmp_path / "work")
    check = checks.from_folder(str(source))
    assert [d["address"] for d in check.doors if d["status"] == "UNSAFE"] == ["TOOL pay"]
    checks.repair(check)
    assert check.fix["result_after"] == "SAFE"
