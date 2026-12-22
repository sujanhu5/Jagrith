"""PayNest public API (fictional)."""
import os

import httpx
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from checks import approved_payout, signed_in_merchant, within_limit

app = FastAPI(title="PayNest API (fictional)")
PAYOUTS = httpx.Client(base_url=os.environ["PAYOUTS_URL"], headers={"x-service-key": os.environ["SERVICE_KEY"]})


class PayoutRequest(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int
    note: str = ""


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/v1/payouts")
def create_payout(body: PayoutRequest, merchant: str = Depends(signed_in_merchant)):
    within_limit(body.amount_paise)
    approved_payout(body.payout_id, body.recipient, body.amount_paise)
    reply = PAYOUTS.post("/internal/payouts", json={
        "payout_id": body.payout_id,
        "recipient": body.recipient,
        "amount_paise": body.amount_paise,
        "merchant": merchant,
    })
    reply.raise_for_status()
    return reply.json()
