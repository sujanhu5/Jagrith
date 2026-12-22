from fastapi import APIRouter, Depends

from guards import current_user
from payments import complete_payout

router = APIRouter(prefix="/payouts")


@router.post("")
def create(payout_id: str, recipient: str, amount_paise: int, user: str = Depends(current_user)):
    return complete_payout(payout_id, recipient, amount_paise)


@router.get("/{payout_id}")
def show(payout_id: str, user: str = Depends(current_user)):
    return {"payout_id": payout_id}
