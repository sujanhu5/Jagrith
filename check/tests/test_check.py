"""The code here is our own. Only this file's own toy project is ever run, and only after it was repaired."""
import importlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneypath.project import Project
from moneypath_api.app import create_app
from moneypath_check.discover import discover
from moneypath_check.workspace import CheckError, Checks

ROOT = Path(__file__).resolve().parents[2]
SITE = {"X-MoneyPath": "1"}
SHOP = '''"""Größe: a small shop."""
from decimal import Decimal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()
ACCOUNTS = {"a": Decimal(1000), "b": Decimal(0)}
class Account: balance = Decimal(1000)


class Transfer(BaseModel):
    to: str
    amount: Decimal


@app.get("/health")
def health(): return {"ok": True}


@app.post(
    "/transfer", summary="Überweisung",  # two umlauts before the edit
    status_code=201,
)
def transfer_money(body: Transfer):
    Account.balance -= body.amount
    return {"left": str(Account.balance)}
'''


def make(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    return root


@pytest.fixture
def checks(tmp_path):
    return Checks(tmp_path / "work")


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(ROOT, tmp_path / "api" / "b.db"), headers=SITE)


def fixed(store, folder, **kw):
    check = store.from_folder(str(folder))
    store.repair(check, **kw)
    return check


# -- the whole journey ----------------------------------------------------
def test_a_repaired_app_really_refuses_and_really_pays(checks, tmp_path, monkeypatch):
    source = make(tmp_path / "shop", {"main.py": SHOP})
    check = fixed(checks, source)
    assert check.report["result"] == "UNSAFE" and check.doors[0]["missing"] == ["authentication", "amount_limit", "approval"]
    assert check.fix["result_after"] == "SAFE" and check.fix["after"] == 0
    assert "health" not in check.fix["files"][0]["patch"].replace("def health", "").replace("/health", "")
    checks.apply(check)

    login, key = "L" * 40, "K" * 40
    monkeypatch.chdir(source)
    monkeypatch.syspath_prepend(str(source))
    monkeypatch.setenv("MONEYPATH_APPROVAL_DB", str(tmp_path / "used.db"))
    for name in ("main", "moneypath_guards"):
        sys.modules.pop(name, None)
    shop = TestClient(importlib.import_module("main").app)
    body = json.dumps({"to": "b", "amount": 40}).encode()

    def approval(data: bytes, address: str = "/transfer") -> str:
        (tmp_path / "body.json").write_bytes(data)
        out = subprocess.run([sys.executable, "moneypath_guards.py", "post", address, str(tmp_path / "body.json")],
                             capture_output=True, text=True, check=True).stdout
        return out.strip().removeprefix("X-Approval: ")

    def send(data: bytes = body, token: str = login, yes: str = "") -> int:
        return shop.post("/transfer", content=data, headers={"Content-Type": "application/json", "X-Approval": yes,
                                                            "Authorization": f"Bearer {token}"}).status_code

    try:
        assert shop.get("/health").status_code == 200  # nothing else changed
        assert send() == 503  # closed until it is set up
        monkeypatch.setenv("MONEYPATH_LOGIN_TOKEN", login)
        monkeypatch.setenv("MONEYPATH_APPROVAL_KEY", key)
        assert send(token="wrong") == 401
        assert send() == 403
        yes = approval(body)
        assert send(json.dumps({"to": "b", "amount": 41}).encode(), yes=yes) == 403  # approved for another amount
        assert send(token="", yes=yes) == 401
        assert send(yes=yes) == 201
        assert send(yes=yes) == 409  # the same approval again
        assert send(yes=approval(body, "/other")) == 403
        for bad in (b'{"to":"b","amount":5000001}', b'{"to":"b","amount":-5}', b'{"to":"b","amount":"NaN"}', b'{"to":"b"}', b"[]", b"x"):
            assert send(bad, yes=approval(bad)) == 422
        late = approval(body).split(".")
        assert send(yes=f"{late[0]}.1.{late[2]}") == 403
    finally:
        for name in ("main", "moneypath_guards"):
            sys.modules.pop(name, None)


def test_apply_and_undo_leave_every_byte_as_it_was(checks, tmp_path):
    source = make(tmp_path / "shop", {"main.py": "\ufeff" + SHOP.replace("\n", "\r\n"), "notes.txt": "x"})
    before = {p.name: p.read_bytes() for p in source.iterdir()}
    check = fixed(checks, source)
    assert {p.name: p.read_bytes() for p in source.iterdir()} == before  # looking changes nothing
    checks.apply(check)
    new = (source / "main.py").read_bytes()
    assert new.startswith(b"\xef\xbb\xbf") and b"dependencies=[" in new and new.count(b"\n") == new.count(b"\r\n")
    with pytest.raises(CheckError):
        checks.apply(check)
    checks.undo(check)
    assert {p.name: p.read_bytes() for p in source.iterdir()} == before


def test_nothing_is_written_over_newer_work(checks, tmp_path):
    source = make(tmp_path / "shop", {"main.py": SHOP})
    check = fixed(checks, source)
    (source / "main.py").write_text(SHOP + "# newer\n", "utf-8")
    with pytest.raises(CheckError, match="changed since"):
        checks.apply(check)
    assert not (source / "moneypath_guards.py").exists()
    make(source, {"main.py": SHOP})
    checks.apply(check)
    edited = (source / "main.py").read_text("utf-8") + "# mine\n"
    (source / "main.py").write_text(edited, "utf-8", newline="\n")
    with pytest.raises(CheckError, match="edited after"):
        checks.undo(check)
    assert (source / "main.py").read_text("utf-8") == edited


def test_if_one_file_cannot_be_written_none_are(checks, tmp_path, monkeypatch):
    source = make(tmp_path / "shop", {"main.py": SHOP})
    check, real = fixed(checks, source), Checks._put

    def fail(path, data):
        if path.name == "moneypath_guards.py" and data is not None:
            raise PermissionError
        real(path, data)
    monkeypatch.setattr(Checks, "_put", staticmethod(fail))
    with pytest.raises(CheckError, match="put back"):
        checks.apply(check)
    assert (source / "main.py").read_bytes() == SHOP.encode() and [p.name for p in source.iterdir()] == ["main.py"]
    assert not check.applied


# -- fixes that must not break the system ---------------------------------
GATE = '''import httpx, hmac, os
from fastapi import Depends, FastAPI, Header, HTTPException
app = FastAPI()
USERS = {}
def current_user(authorization: str = Header("")):
    user = USERS.get(authorization)
    if user is None:
        raise HTTPException(401)
    return user
@app.get("/me", dependencies=[Depends(current_user)])
def me(): return {}
@app.post("/pay", dependencies=[Depends(current_user)])
def pay(data: dict):
    return httpx.post("http://bank:8000/move", json=data).json()
'''
BANK = '''from fastapi import FastAPI
app = FastAPI()
class Account: balance = 0
@app.post("/move")
def move(data: dict):
    Account.balance -= data["amount"]
'''
COMPOSE = '''services:
  gate:
    build: ./gate
    ports: ["8000:8000"]
  bank:
    build: ./bank
    ports:
      - "8001:8000"
'''


def test_a_service_that_others_call_is_closed_and_not_broken(checks, tmp_path):
    check = fixed(checks, make(tmp_path / "bank", {"gate/main.py": GATE, "bank/main.py": BANK, "docker-compose.yml": COMPOSE}))
    assert {d["address"]: d["missing"] for d in check.doors} == {
        "POST /move": ["authentication", "amount_limit", "approval"], "POST /pay": ["amount_limit", "approval"]}
    patches = {f["name"]: f["patch"] for f in check.fix["files"]}
    assert '+      - "127.0.0.1:8001:8000"' in patches["docker-compose.yml"]
    assert "moneypath_approval" not in patches["bank/main.py"] and "moneypath_login" not in patches["bank/main.py"]
    assert "Depends(current_user), Depends(moneypath_approval)" in patches["gate/main.py"]
    assert check.fix["result_after"] == "SAFE"


def test_when_the_port_cannot_be_closed_it_is_left_and_explained(checks, tmp_path):
    compose = COMPOSE.replace('    ports:\n      - "8001:8000"\n', "    network_mode: host\n")
    check = fixed(checks, make(tmp_path / "b", {"gate/main.py": GATE, "bank/main.py": BANK, "docker-compose.yml": compose}))
    assert "docker-compose.yml" not in {f["name"] for f in check.fix["files"]}
    assert any(x["door"] == "POST /move" and "would break" in x["why"] for x in check.fix["left"]) or check.doors[0]["address"] != "POST /move"


def test_people_choose_the_checks_and_the_addresses(checks, tmp_path):
    source = make(tmp_path / "shop", {"main.py": SHOP})
    check = fixed(checks, source, checks=["amount_limit"])
    text = "".join(f["patch"] for f in check.fix["files"] if "tests/" not in f["name"])
    assert "moneypath_amount_limit" in text and "moneypath_approval" not in text and check.fix["after"] == 1
    checks.repair(check, wanted=[])
    assert check.fix["files"] == [] and check.files == {}
    with pytest.raises(CheckError):
        checks.apply(check)


def test_the_projects_own_login_is_used(checks, tmp_path):
    code = SHOP.replace("app = FastAPI()", "app = FastAPI()\nfrom auth import current_user\n@app.get('/me')\n"
                        "def me(user=Depends(current_user)): return {}").replace("import FastAPI,", "import Depends, FastAPI,")
    auth = "from fastapi import Header, HTTPException\n" + GATE[GATE.index("USERS"):GATE.index('@app.get("/me"')]
    check = fixed(checks, make(tmp_path / "s", {"main.py": code, "auth.py": auth}))
    text = "".join(f["patch"] for f in check.fix["files"] if "tests/" not in f["name"])
    assert "Depends(current_user)" in text and "moneypath_login" not in text and check.fix["result_after"] == "SAFE"


@pytest.mark.parametrize("handler,ok", [
    ("def refund_order(order_id: int):\n    Account.balance -= PRICES[order_id]", False),  # no amount in the request
    ("def refund_order(order_id: int, amount: int):\n    Account.balance -= amount", True),
    ("def refund_order(order_id: int, data: dict):\n    Account.balance -= data['amount']", True),
    ("def refund_order(order_id: int, a: Transfer, b: Transfer):\n    Account.balance -= a.amount", False),  # which one?
])
def test_a_limit_is_added_only_when_the_amount_is_clear(checks, tmp_path, handler, ok):
    code = SHOP + f'\nPRICES = {{}}\n@app.post("/orders/{{order_id}}/refund")\n{handler}\n'
    check = fixed(checks, make(tmp_path / "s", {"main.py": code}))
    left = [x for x in check.fix["left"] if "refund" in x["door"]]
    assert (left == []) is ok
    after = next(d for d in check.fix["doors"] if "refund" in d["address"])
    assert after["after"] == ("SAFE" if ok else "UNSAFE")


# -- finding things -------------------------------------------------------
def test_what_counts_as_money_and_as_a_login(tmp_path):
    found = discover(Project(make(tmp_path / "p", {"main.py": SHOP + '''
def pay_out(client, amount): client.payouts.create(amount=amount)
def send_refund_email(amount): pass
def get_payment(amount): pass
def deposit(amount): Account.balance += amount
def require_user_exists(user):
    if user is None: raise HTTPException(404)
def require_user(token):
    if token not in ACCOUNTS: raise HTTPException(401)
def require_admin_key(key):
    if key not in ACCOUNTS: raise HTTPException(401)
def get_balance_page(): Account.balance = 0
'''})))
    assert {c.function for c in found.payouts if c.chosen} == {"transfer_money", "pay_out"}
    assert [c.function for c in found.payouts if not c.chosen] == ["deposit", "get_balance_page"]
    assert [c.function for c in found.guards] == ["require_user", "require_admin_key"]
    assert "treated as open to the internet" in found.notes[0]


@pytest.mark.parametrize("files,problem", [({"app.py": "from bottle import Bottle\napp = Bottle()\n"}, "no_app"),
                                           ({"main.py": "from fastapi import FastAPI\napp = FastAPI()\n"}, "no_payout")])
def test_projects_it_cannot_judge_get_no_verdict(checks, tmp_path, files, problem):
    check = checks.from_folder(str(make(tmp_path / "p", files)))
    assert check.found.problem == problem and check.report is None


# -- taking code in -------------------------------------------------------
def pack(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as store:
        for name, text in files.items():
            store.writestr(name, text)
    return out.getvalue()


def test_zip_journey_through_the_api(client):
    data = client.post("/api/check/zip?name=shop.zip", content=pack({"shop/main.py": SHOP, "shop/.env": "KEY=hunter2"})).json()
    assert data["name"] == "shop" and data["report"]["result"] == "UNSAFE" and data["can_apply"] is False
    base = f"/api/check/{data['id']}"
    code = client.get(f"{base}/code", params={"file": "main.py", "line": 20}).json()
    assert code["lines"][20 - code["first"]].startswith("@app.post")
    assert client.get(f"{base}/code", params={"file": ".env", "line": 1}).status_code == 404
    assert client.get(f"{base}/code", params={"file": "../../b.db", "line": 1}).status_code == 404
    fix = client.post(f"{base}/fix", json={}).json()["fix"]
    assert fix["result_after"] == "SAFE"
    store = zipfile.ZipFile(io.BytesIO(client.get(f"{base}/fixed.zip").content))
    assert sorted(store.namelist()) == ["main.py", "moneypath_guards.py", "tests/test_moneypath.py"]
    assert zipfile.ZipFile(io.BytesIO(client.get(f"{base}/proof.zip").content)).namelist() == ["tests/test_moneypath.py"]
    assert client.get(f"{base}/fixed.patch").text.startswith("--- a/main.py")
    assert client.post(f"{base}/apply").status_code == 409
    body = {"payouts": ["health"], "guards": {}, "limit": 5}
    again = client.post(f"{base}/scan", json=body).json()
    assert [d["address"] for d in again["doors"]] == ["GET /health"] and again["fix"] is None
    assert client.post(f"{base}/scan", json={**body, "payouts": ["x: y"]}).status_code == 422


@pytest.mark.parametrize("name", ["../evil.py", "/evil.py", "a/../../evil.py", "C:/evil.py", "..\\evil.py"])
def test_zip_paths_cannot_escape(checks, tmp_path, name):
    with pytest.raises(CheckError):
        checks.from_zip(pack({"main.py": SHOP, name: "x"}), "z")
    assert not list(tmp_path.rglob("evil.py"))


def test_bad_input_is_refused_in_plain_words(checks, tmp_path):
    for work, word in ((lambda: checks.from_zip(b"hello", "z"), "ZIP"), (lambda: checks.from_folder("shop"), "whole path"),
                       (lambda: checks.from_folder(str(tmp_path / "no")), "not found"),
                       (lambda: checks.from_folder(str(Path.home())), "one project"),
                       (lambda: checks.from_folder(tmp_path.anchor), "one project"),
                       (lambda: checks.from_github("https://example.com/a/b"), "github.com"),
                       (lambda: checks.from_github("https://github.com/a/b/tree/../../x"), "branch"),
                       (lambda: checks.from_zip(pack({"a.js": "x", "b.js": "y"}), "z"), "JavaScript")):
        with pytest.raises(CheckError, match=word):
            work()


def test_github_links_go_to_one_fixed_server(tmp_path):
    asked = []
    checks = Checks(tmp_path / "w", lambda url: asked.append(url) or pack({"shop-main/main.py": SHOP}))
    assert checks.from_github("https://github.com/ann/shop.git").name == "ann/shop"
    checks.from_github("github.com/ann/shop/tree/dev")
    assert asked == ["https://codeload.github.com/ann/shop/zip/HEAD", "https://codeload.github.com/ann/shop/zip/dev"]


def test_other_websites_cannot_use_it(client, tmp_path):
    make(tmp_path / "shop", {"main.py": SHOP})
    for path in ("folder", "github", "zip"):
        assert client.post(f"/api/check/{path}", json={"path": str(tmp_path / "shop")}, headers={"X-MoneyPath": ""}).status_code == 403


def test_old_copies_are_removed_and_scanned_code_is_never_run(checks, tmp_path):
    trap = tmp_path / "ran"
    source = make(tmp_path / "shop", {"main.py": SHOP + f"\nopen({str(trap)!r}, 'w').close()\n"})
    ids = [fixed(checks, source).id for _ in range(8)]
    assert not trap.exists()
    assert sorted(p.name for p in checks.folder.iterdir()) == sorted(ids[-6:])
    with pytest.raises(CheckError, match="no longer here"):
        checks.get(ids[0])


def test_money_in_other_words_and_in_mongodb(tmp_path):
    found = discover(Project(make(tmp_path / "p", {"main.py": '''from flask import Flask
app = Flask(__name__)
def realizar_transferencia(cuenta, monto): cuenta.saldo -= monto
def take(user, amount): db.wallets.update_one({"id": user}, {"$inc": {"balance": -amount}})
def give(user, amount): db.wallets.update_one({"id": user}, {"$inc": {"balance": amount}})
def serialize_refund(refund): return {"amount": refund.amount}
def query_transfer(cur): cur.execute("SELECT amount FROM transfers")
def withdraw_all(cur, ammount): cur.execute("UPDATE accounts SET balance = balance - %s", ammount)
'''})))
    assert {c.function for c in found.payouts if c.chosen} == {"realizar_transferencia", "take", "withdraw_all"}


def test_amounts_in_cents_and_things_that_only_try(tmp_path):
    found = discover(Project(make(tmp_path / "p", {"main.py": '''from fastapi import FastAPI
app = FastAPI()
def create_refund(charge, value_cents): api(charge, value_cents)
def bank_transfer(who, amount): return simulate_transfer(who, amount)
def simulate_transfer(who, amount): return amount
def _charge_row(charge): return charge["amount"]
def loan_plan(balance, rate):
    for month in range(9): balance -= rate
    return balance
'''})))
    assert {c.function for c in found.payouts if c.chosen} == {"create_refund"}
