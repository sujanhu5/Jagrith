"""An approval must be about the payout that is sent, not just any payout."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import AMOUNT, USER, check, missing  # noqa: E402

from moneypath import report  # noqa: E402

APPROVAL = """
from pydantic import BaseModel
class Req(BaseModel):
    payout_id: str
    recipient: str
    amount: int
    other_id: str = ""
    fee: int = 0
    final_amount: int = 0
def send_money(recipient, amount): print(recipient, amount)
def require_approval(payout_id, recipient, amount):
    record = APPROVALS.get((payout_id, recipient, amount))
    if record is None or record["status"] != "approved":
        raise HTTPException(403)
"""
HEAD = '\n@app.post("/pay")\ndef pay(body: Req, user=Depends(require_user)):\n    enforce_limit(body.amount)\n'
GOOD = "    require_approval(body.payout_id, body.recipient, body.amount)\n"
PAY = "    send_money(body.recipient, body.amount)\n"


def run(tmp_path, body, approval=APPROVAL):
    return check(tmp_path, USER + AMOUNT + approval + HEAD + body)


def test_tied_approval(tmp_path):
    result = run(tmp_path, GOOD + PAY)
    assert result.status == "SAFE"
    assert result.protected[0].ties == {"amount": "tied", "recipient": "tied"}
    assert report.to_dict(result)["weak_approvals"] == []


@pytest.mark.parametrize("body,guard", [
    ('    require_approval(body.payout_id, "shop", body.amount)\n' + PAY, "approval"),
    ("    require_approval(body.payout_id, body.recipient, body.fee)\n" + PAY, "approval"),
    (GOOD + "    send_money(body.other_id, body.amount)\n", "approval"),
    (GOOD + "    send_money(body.recipient, body.final_amount)\n", "amount_limit"),
])
def test_check_about_something_else_does_not_count(tmp_path, body, guard):
    result = run(tmp_path, body)
    assert result.status == "UNSAFE" and guard in missing(result)
    assert "different" in result.routes[0].notes[0].reason


@pytest.mark.parametrize("body", [
    "    who, how_much = body.recipient, body.amount\n    require_approval(body.payout_id, who, how_much)\n" + PAY,
    GOOD + "    data = body.model_dump()\n    send_money(data['recipient'], data['amount'])\n",
    "    finish(body)\n",
    GOOD + "    send_money(amount=body.amount, recipient=str(body.recipient))\n",
])
def test_same_value_by_another_name(tmp_path, body):
    helper = "\ndef finish(b):\n    require_approval(b.payout_id, b.recipient, b.amount)\n    send_money(b.recipient, b.amount)\n"
    result = run(tmp_path, body, APPROVAL + helper)
    assert result.status == "SAFE" and set(result.protected[0].ties.values()) == {"tied"}


def test_second_check_about_the_right_payout_is_enough(tmp_path):
    assert run(tmp_path, '    require_approval("x", "shop", body.amount)\n' + GOOD + PAY).status == "SAFE"


def test_approval_by_id_only_passes_with_a_warning(tmp_path):
    weak = APPROVAL.replace("(payout_id, recipient, amount):", "(payout_id):").replace("((payout_id, recipient, amount))", "(payout_id)")
    result = run(tmp_path, "    require_approval(body.payout_id)\n" + PAY, weak)
    assert result.status == "SAFE"
    text = report.to_dict(result)["weak_approvals"]
    assert len(text) == 1 and "amount and recipient" in text[0]


def test_ignored_argument_is_not_tied(tmp_path):
    lazy = APPROVAL.replace("((payout_id, recipient, amount))", "((payout_id, recipient))")
    result = run(tmp_path, GOOD + PAY, lazy)
    assert result.protected[0].ties == {"amount": "loose", "recipient": "tied"}


def test_values_loaded_from_storage_are_loose_not_wrong(tmp_path):
    body = "    saved = SESSIONS.get(body.payout_id)\n" + GOOD + "    send_money(saved.recipient, body.amount)\n"
    result = run(tmp_path, body)
    assert result.status == "SAFE" and result.protected[0].ties["recipient"] == "loose"
