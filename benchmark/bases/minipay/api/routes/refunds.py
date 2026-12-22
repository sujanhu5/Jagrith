from fastapi import APIRouter, Depends

from bank import send_money
from guards import check_amount, check_approval, current_user

router = APIRouter(prefix="/refunds", dependencies=[Depends(current_user)])


@router.post("")
def refund(refund_id: str, recipient: str, amount_paise: int):
    check_amount(amount_paise)
    check_approval(refund_id)
    return send_money(recipient, amount_paise)
