"""PayNest test server (fictional). Open to the internet so partners can try things.

It has no login. That is fine while it only talks to the sandbox.
"""
import os

import httpx
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PayNest test server (fictional)")

PAYOUT_URL = os.environ["PAYOUT_URL"]
PAYOUT_KEY = os.environ["PAYOUT_KEY"]


class TestPayout(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/try-payout")
def try_payout(body: TestPayout):
    reply = httpx.post(
        f"{PAYOUT_URL}/internal/payouts",
        json=body.model_dump(),
        headers={"x-service-key": PAYOUT_KEY},
    )
    return reply.json()
