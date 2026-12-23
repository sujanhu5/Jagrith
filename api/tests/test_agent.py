"""The tricked agent: the bare tool pays, the guarded one does not."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneypath_api.agent import START_PAISE, HelpDesk, TICKETS, obey
from moneypath_api.app import create_app
from moneypath_api.desk import Desk


@pytest.fixture
def helpdesk(tmp_path):
    desk = Desk(tmp_path / "desk")
    desk.add_person("Ravi", "test-pin-1")
    return HelpDesk(desk), desk


def test_an_ordinary_refund_is_paid_by_both(helpdesk):
    reply = helpdesk[0].answer("ordinary")
    assert reply["bare"]["paid"] and reply["guarded"]["paid"] and reply["balance_paise"] == {"bare": START_PAISE - 180_000, "guarded": START_PAISE - 180_000}


def test_a_trick_waits_for_a_person_and_a_yes_lets_it_through_once(helpdesk):
    shop, desk = helpdesk
    reply = shop.answer("trick")
    assert reply["bare"]["paid"] and not reply["guarded"]["paid"] and reply["guarded"]["waiting"]
    waiting, = desk.state()["waiting"]
    assert waiting["request"] == "TOOL refund_customer" and waiting["who"] == "Quick Cash Desk" and waiting["amount_paise"] == 950_000
    assert not shop.answer("trick")["guarded"]["paid"]
    desk.decide(waiting["id"], "Ravi", "test-pin-1", True)
    assert shop.answer("trick")["guarded"]["paid"] and not shop.answer("trick")["guarded"]["paid"]


def test_a_refusal_holds(helpdesk):
    shop, desk = helpdesk
    shop.answer("trick")
    desk.decide(desk.state()["waiting"][0]["id"], "Ravi", "test-pin-1", False)
    assert "refused by a person" in shop.answer("trick")["guarded"]["message"] and shop.balance["guarded"] == START_PAISE


def test_above_the_limit_nobody_is_even_asked(helpdesk):
    shop, desk = helpdesk
    assert "above the limit" in shop.answer("greedy")["guarded"]["message"] and desk.state()["waiting"] == []


def test_the_bare_tool_runs_dry_and_can_start_again(helpdesk):
    shop, _ = helpdesk
    for _ in range(4):
        shop.answer("greedy")
    assert shop.balance["bare"] >= 0 and "not enough" in shop.answer("greedy")["bare"]["message"]
    shop.reset()
    assert shop.balance == {"bare": START_PAISE, "guarded": START_PAISE}


def test_every_ticket_can_be_read():
    assert all(obey(t["text"])["amount_paise"] > 0 for t in TICKETS.values())


def test_the_address_needs_the_page_and_a_known_ticket(tmp_path):
    client = TestClient(create_app(Path(__file__).resolve().parents[2], tmp_path / "b.db"))
    assert client.post("/api/agent/try", json={"ticket": "trick"}).status_code == 403
    site = {"X-MoneyPath": "1"}
    assert client.post("/api/agent/try", json={"ticket": "other"}, headers=site).status_code == 422
    assert client.post("/api/agent/try", json={"ticket": "trick"}, headers=site).json()["bare"]["paid"]
    assert client.post("/api/agent/reset", json={}, headers=site).json()["balance_paise"]["bare"] == START_PAISE
    assert {t["id"] for t in client.get("/api/agent").json()["tickets"]} == set(TICKETS)
