"""PayNest merchant dashboard (fictional). Passes the merchant's own login on."""
import os

import httpx
from fastapi import FastAPI, Header
from pydantic import BaseModel

app = FastAPI(title="PayNest dashboard (fictional)")

GATEWAY_URL = os.environ["GATEWAY_URL"]


class PayoutForm(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int


@app.get("/")
def home():
    return {"page": "PayNest merchant dashboard (fictional)"}


@app.post("/send")
def send(form: PayoutForm, authorization: str = Header(default="")):
    reply = httpx.post(
        f"{GATEWAY_URL}/payouts",
        json=form.model_dump(),
        headers={"authorization": authorization},
    )
    return {"status": reply.status_code, "body": reply.json()}
