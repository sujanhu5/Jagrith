import os

from bank import send_money
from guards import check_amount, check_approval

APPROVALS_ON = os.environ.get("APPROVALS_ON", "yes") == "yes"


def complete_payout(payout_id: str, recipient: str, amount_paise: int) -> str:
    check_amount(amount_paise)
    if APPROVALS_ON:
        check_approval(payout_id)
    return send_money(recipient, amount_paise)
