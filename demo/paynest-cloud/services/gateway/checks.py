import os

import httpx
from fastapi import Header, HTTPException

MAX_PAYOUT_PAISE = int(os.environ["MAX_PAYOUT_PAISE"])
MERCHANTS = {"demo-merchant-token": "merchant_demo"}  # fake login for local use


def signed_in_merchant(authorization: str = Header(default="")) -> str:
    merchant = MERCHANTS.get(authorization.removeprefix("Bearer "))
    if merchant is None:
        raise HTTPException(401, "Please log in")
    return merchant


def within_limit(amount_paise: int) -> None:
    if not 0 < amount_paise <= MAX_PAYOUT_PAISE:
        raise HTTPException(422, "Amount is outside the allowed range")


def approved_payout(payout_id: str, recipient: str, amount_paise: int) -> None:
    """Asks about this exact payout, so an approval cannot be moved to another one."""
    reply = httpx.get(f"{os.environ['APPROVALS_URL']}/approvals/{payout_id}",
                      params={"recipient": recipient, "amount_paise": amount_paise})
    if reply.status_code != 200 or reply.json()["status"] != "approved":
        raise HTTPException(403, "This payout has not been approved")
