"""The approval desk, and a repaired app that really asks it."""
import base64
import hashlib
import hmac
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
import uvicorn
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from moneypath_api.app import create_app
from moneypath_api.desk import Desk, DeskError, read_body
from moneypath_check import guards_file

ROOT = Path(__file__).resolve().parents[2]
PIN, PIN2 = "ravi-pin-1", "asha-pin-2"


class Clock:
    def __init__(self):
        self.shift = 0

    def __call__(self):
        return time.time_ns() // 1_000_000 + self.shift


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def desk(tmp_path, clock):
    desk = Desk(tmp_path / "desk", clock)
    desk.add_person("Ravi", PIN)
    desk.add_person("Asha", PIN2, "Ravi", PIN)
    return desk


def question(app: dict, body: dict | bytes, method="POST", address="/pay", at=None) -> tuple[bytes, str]:
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    raw = json.dumps({"service": app["id"], "at": int(time.time()) if at is None else at, "method": method, "address": address,
                      "body": base64.b64encode(data).decode()}).encode()
    return raw, hmac.new(app["key"].encode(), b"ask\n" + raw, hashlib.sha256).hexdigest()


def ask(desk, app, body, **kw):
    return desk.ask(*question(app, body, **kw))


def test_a_repaired_app_and_the_desk_over_a_real_connection(tmp_path, monkeypatch):
    """Two programs talk over HTTP, and the payment needs no change on the caller's side."""
    api = create_app(ROOT, tmp_path / "b.db")
    server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        page = TestClient(api, headers={"X-MoneyPath": "1"})
        assert page.post("/api/desk/people", json={"name": "Ravi", "pin": PIN}).status_code == 200
        made = page.post("/api/desk/apps", json={"name": "Shop", "unit": "rupees", "mode": "always", "by": "Ravi", "by_pin": PIN}).json()
        checks: dict = {"__name__": "moneypath_guards"}
        exec(guards_file.write(False, True, {}, 1), checks)
        for name, value in {"MONEYPATH_DESK": f"127.0.0.1:{port}", "MONEYPATH_DESK_APP": made["id"], "MONEYPATH_APPROVAL_KEY": made["key"],
                            "MONEYPATH_APPROVAL_DB": str(tmp_path / "used.db")}.items():
            monkeypatch.setenv(name, value)
        shop, paid = FastAPI(), []

        @shop.post("/withdraw", dependencies=[Depends(checks["moneypath_approval"])])
        def withdraw(body: dict):
            paid.append(body)
        user = TestClient(shop)
        body = {"account": "Asha", "amount": 250}
        first = user.post("/withdraw", json=body)
        assert first.status_code == 403 and "waiting for approval" in first.json()["detail"] and not paid
        waiting, = page.get("/api/desk").json()["waiting"]
        assert (waiting["app"], waiting["who"], waiting["amount_paise"]) == ("Shop", "Asha", 25_000)
        yes = {"name": "Ravi", "pin": PIN, "approve": True}
        assert page.post(f"/api/desk/payments/{waiting['id']}", json=yes).json()["state"] == "approved"
        assert user.post("/withdraw", json={**body, "amount": 251}).status_code == 403  # another amount is another payment
        assert user.post("/withdraw", json=body).status_code == 200 and paid == [body]
        assert user.post("/withdraw", json=body).status_code == 403 and len(paid) == 1  # once only
        monkeypatch.setenv("MONEYPATH_APPROVAL_KEY", "x" * 64)
        assert user.post("/withdraw", json=body).status_code == 503
        monkeypatch.setenv("MONEYPATH_DESK", "127.0.0.1:1")
        assert user.post("/withdraw", json=body).status_code == 503 and len(paid) == 1  # no desk, no money
    finally:
        server.should_exit = True
        thread.join(10)


def test_ordinary_payments_pass_and_unusual_ones_wait(desk):
    app = desk.add_service("Shop", "paise", "unusual", "Ravi", PIN)
    desk.brake.reset(app["id"], [("Asha Traders", 600_000)])
    assert ask(desk, app, {"recipient": "Asha Traders", "amount": 100_000})["state"] == "approved"
    assert ask(desk, app, {"recipient": "Stranger", "amount": 900_000})["state"] == "waiting"
    assert ask(desk, app, {"recipient": "Asha Traders", "amount": 3_000_000})["state"] == "waiting"
    assert ask(desk, app, {"order": 7})["state"] == "waiting"  # it does not say who or how much
    rows = {r["id"]: r for r in desk.state()["waiting"]}
    assert [rows[i]["needed"] for i in sorted(rows)] == [1, 2, 1]
    assert "no trusted payout history" in rows[2]["reasons"][0]


def test_two_people_for_large_amounts(desk):
    app = desk.add_service("Shop", "rupees", "always", "Ravi", PIN)
    body = {"to": "Meera", "amount": "25000"}
    number = ask(desk, app, body)["number"]
    assert desk.decide(number, "ravi", PIN, True)["state"] == "waiting"
    with pytest.raises(DeskError, match="second person"):
        desk.decide(number, "Ravi", PIN, True)
    assert ask(desk, app, body)["state"] == "waiting"
    assert desk.decide(number, "Asha", PIN2, True)["state"] == "approved"
    assert ask(desk, app, body)["state"] == "approved"
    assert ask(desk, app, body)["number"] == number + 1  # used: the same payment again is a new question


def test_one_no_is_enough_and_time_runs_out(desk, clock):
    app = desk.add_service("Shop", "paise", "always", "Ravi", PIN)
    first = ask(desk, app, {"to": "A", "amount": 5})["number"]
    assert ask(desk, app, {"to": "A", "amount": 5})["number"] == first
    desk.decide(first, "Asha", PIN2, False)
    assert ask(desk, app, {"to": "A", "amount": 5})["state"] == "rejected"
    second = ask(desk, app, {"to": "B", "amount": 5})["number"]
    desk.decide(second, "Asha", PIN2, True)
    clock.shift = 11 * 60_000
    now = int(time.time()) + 11 * 60
    assert ask(desk, app, {"to": "B", "amount": 5}, at=now)["state"] == "waiting"  # a yes that nobody used in time is gone
    clock.shift = 25 * 3_600_000
    with pytest.raises(DeskError, match="no longer waiting"):
        desk.decide(second + 1, "Asha", PIN2, True)


def test_many_equal_requests_at_once_get_one_yes(desk):
    app = desk.add_service("Shop", "paise", "always", "Ravi", PIN)
    body = {"to": "A", "amount": 5}
    desk.decide(ask(desk, app, body)["number"], "Ravi", PIN, True)
    with ThreadPoolExecutor(12) as pool:
        states = [r["state"] for r in pool.map(lambda _: ask(desk, app, body), range(24))]
    assert states.count("approved") == 1 and states.count("waiting") == 23


def test_only_connected_apps_can_ask(desk):
    app, other = (desk.add_service(n, "paise", "always", "Ravi", PIN) for n in ("One", "Two"))
    raw, proof = question(app, {"to": "A", "amount": 5})
    for bad in ((raw, ""), (raw, "0" * 64), (raw + b" ", proof), question({**app, "key": other["key"]}, {}), question({"id": "nobody", "key": ""}, {}),
                question(app, {}, at=1), (b"[]", proof), (b"{", proof), question(app, {}, method="po st")):
        with pytest.raises(DeskError):
            desk.ask(*bad)
    assert desk.state()["waiting"] == []


def test_wrong_pins_lock_the_name(desk, clock):
    app = desk.add_service("Shop", "paise", "always", "Ravi", PIN)
    number = ask(desk, app, {"to": "A", "amount": 5})["number"]
    for _ in range(5):
        with pytest.raises(DeskError, match="do not match"):
            desk.decide(number, "Ravi", "wrong-pin", True)
    with pytest.raises(DeskError, match="Wait a minute"):
        desk.decide(number, "Ravi", PIN, True)
    clock.shift = 61_000
    assert desk.decide(number, "Ravi", PIN, True)["state"] == "approved"
    with pytest.raises(DeskError):
        desk.add_person("Thief", "thief-pin", "", "")


@pytest.mark.parametrize("body,unit,amount,who", [
    ({"recipient": " Asha ", "amount": 12.5}, "rupees", 1250, "Asha"), ({"to": "A", "amount": "10.005"}, "rupees", None, "A"),
    ({"to": "A", "amount": True}, "paise", None, "A"), ({"to": "A", "amount": "NaN"}, "paise", None, "A"), ({"to": "A", "amount": -5}, "paise", None, "A"),
    ({"to": "A", "amount": 5, "fee_amount": 1}, "paise", None, "A"), ({"from_account": "Me", "to_account": "You", "amount": 5}, "paise", 5, "You"),
    ({"to": "A", "payee": "B", "amount": 5}, "paise", 5, None), ([1], "paise", None, None)])
def test_what_the_desk_understands(body, unit, amount, who):
    assert read_body(json.dumps(body).encode(), unit)[:2] == (amount, who)


def test_the_log_shows_edits_and_no_secret_leaves(tmp_path):
    api = TestClient(create_app(ROOT, tmp_path / "b.db"), headers={"X-MoneyPath": "1"})
    api.post("/api/desk/people", json={"name": "Ravi", "pin": PIN})
    made = api.post("/api/desk/apps", json={"name": "Shop", "unit": "paise", "mode": "always", "by": "Ravi", "by_pin": PIN}).json()
    shown = api.get("/api/desk").text
    assert made["key"] not in shown and PIN not in shown and api.get("/api/desk").json()["log_intact"]
    import sqlite3
    with closing(sqlite3.connect(tmp_path / "desk" / "desk-log.db")) as db:
        db.execute("UPDATE log SET event = replace(event, 'Ravi', 'Asha') WHERE id = 1")
        db.commit()
    assert api.get("/api/desk").json()["log_intact"] is False
    assert api.post("/api/desk/people", json={"name": "X", "pin": PIN}, headers={"X-MoneyPath": ""}).status_code == 403


def test_the_test_shop_uses_the_real_checks(tmp_path):
    api = TestClient(create_app(ROOT, tmp_path / "b.db"), headers={"X-MoneyPath": "1"})
    pay = lambda who, amount: api.post("/api/desk/try", json={"recipient": who, "amount_paise": amount}).json()  # noqa: E731
    before = api.get("/api/desk").json()["test_balance_paise"]
    assert pay("Asha Traders", 180_000)["paid"] and pay("Stranger", 900_000)["paid"] is False
    now = api.get("/api/desk").json()
    assert before - now["test_balance_paise"] == 180_000 and len(now["waiting"]) == 1 and now["done"][0]["by_rule"]
    api.post("/api/desk/people", json={"name": "Ravi", "pin": PIN})
    api.post(f"/api/desk/payments/{now['waiting'][0]['id']}", json={"name": "Ravi", "pin": PIN, "approve": True})
    assert pay("Stranger", 900_000)["paid"]
    assert pay("Stranger", 900_001)["paid"]  # a person trusted this name, so another payment is ordinary
    assert pay("Stranger", 900_000)["paid"] is False  # but the very same one again may be a double click
    assert "went through" in api.get("/api/desk").json()["waiting"][0]["reasons"][0]
