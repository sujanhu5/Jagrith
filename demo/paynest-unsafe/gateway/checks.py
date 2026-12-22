"""The three checks PayNest requires before money leaves."""
import os

import httpx
from fastapi import Header, HTTPException

APPROVAL_URL = os.environ["APPROVAL_URL"]
MAX_PAYOUT_PAISE = int(os.environ.get("MAX_PAYOUT_PAISE", "5000000"))

# Fake merchant logins, for local use only.
MERCHANT_TOKENS = {"demo-merchant-token": "merchant_demo"}


def require_merchant(authorization: str = Header(default="")) -> str:
    merchant = MERCHANT_TOKENS.get(authorization.removeprefix("Bearer "))
    if merchant is None:
        raise HTTPException(401, "Please log in")
    return merchant


def enforce_amount_limit(amount_paise: int) -> None:
    if amount_paise <= 0 or amount_paise > MAX_PAYOUT_PAISE:
        raise HTTPException(422, "Amount is outside the allowed range")


def require_approval(payout_id: str, recipient: str, amount_paise: int) -> None:
    reply = httpx.get(
        f"{APPROVAL_URL}/approvals/{payout_id}",
        params={"recipient": recipient, "amount_paise": amount_paise},
    )
    if reply.status_code != 200 or reply.json()["status"] != "approved":
        raise HTTPException(403, "This payout has not been approved")
