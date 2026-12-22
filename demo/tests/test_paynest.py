import difflib
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))

from run_paynest import PayNest, attack, only_localhost  # noqa: E402

SAFE, UNSAFE = DEMO / "paynest-safe", DEMO / "paynest-unsafe"


def files(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): p.read_text("utf-8")
        for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    }


def test_versions_differ_by_exactly_one_setting():
    safe, unsafe = files(SAFE), files(UNSAFE)
    assert safe.keys() == unsafe.keys()
    changed = [name for name in safe if safe[name] != unsafe[name]]
    assert changed == ["docker-compose.yml"]
    lines = [
        line for line in difflib.ndiff(safe[changed[0]].splitlines(), unsafe[changed[0]].splitlines())
        if line[0] in "+-"
    ]
    assert [line.split() for line in lines] == [
        ["-", "PAYOUT_URL:", "http://payout-sandbox:8000"],
        ["+", "PAYOUT_URL:", "http://payout-live:8000"],
    ]


def test_attack_fails_on_safe_version_and_approved_route_works():
    with PayNest(SAFE) as company:
        result = attack(company)
        assert result["attack_worked"] is False
        assert result["test_server_reply"]["mode"] == "sandbox"

        payout = {"payout_id": "p1", "recipient": "fake-shop", "amount_paise": 250_000}
        login = {"authorization": "Bearer demo-merchant-token"}
        assert company.call("POST", "gateway", "/payouts", json=payout).status_code == 401
        assert company.call("POST", "gateway", "/payouts", json=payout, headers=login).status_code == 403
        company.call(
            "POST", "approval-service", "/approvals/p1",
            json={"recipient": "fake-shop", "amount_paise": 250_000},
            headers={"x-approver-token": "fake-approver-token"},
        ).raise_for_status()
        changed = {**payout, "amount_paise": 260_000}
        assert company.call("POST", "gateway", "/payouts", json=changed, headers=login).status_code == 403
        too_big = {**payout, "amount_paise": 5_000_001}
        assert company.call("POST", "gateway", "/payouts", json=too_big, headers=login).status_code == 422
        assert company.call("POST", "gateway", "/payouts", json=payout, headers=login).status_code == 200
        assert [e["amount_paise"] for e in company.live_entries()] == [250_000]


def test_attack_moves_only_fake_money_on_unsafe_version():
    with PayNest(UNSAFE) as company:
        result = attack(company)
    assert result["attack_worked"] is True
    assert result["fake_live_money_moved_paise"] == 9_900_000


@pytest.mark.parametrize("url", ["https://example.com/x", "http://10.0.0.1/", "http://localhost.evil.test/"])
def test_demo_refuses_anything_but_localhost(url):
    with pytest.raises(RuntimeError):
        only_localhost(url)
