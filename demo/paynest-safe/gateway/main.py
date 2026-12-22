"""PayNest public gateway (fictional). The one approved way to pay out."""
import os

import httpx
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from checks import enforce_amount_limit, require_approval, require_merchant

app = FastAPI(title="PayNest gateway (fictional)")

PAYOUT_URL = os.environ["PAYOUT_URL"]
PAYOUT_KEY = os.environ["PAYOUT_KEY"]
REQUIRE_APPROVAL = os.environ.get("REQUIRE_APPROVAL", "true").lower() == "true"


class PayoutRequest(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/payouts")
def create_payout(body: PayoutRequest, merchant: str = Depends(require_merchant)):
    enforce_amount_limit(body.amount_paise)
    if REQUIRE_APPROVAL:
        require_approval(body.payout_id, body.recipient, body.amount_paise)
    reply = httpx.post(
        f"{PAYOUT_URL}/internal/payouts",
        json=body.model_dump(),
        headers={"x-service-key": PAYOUT_KEY},
    )
    reply.raise_for_status()
    return reply.json()
