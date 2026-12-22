"""PayNest partner sandbox (fictional). Public, no login: fine while it only reaches the sandbox."""
import os

import httpx
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PayNest partner sandbox (fictional)")
PAYOUTS = httpx.Client(base_url=os.environ["PAYOUTS_URL"], headers={"x-service-key": os.environ["SERVICE_KEY"]})


class TryPayout(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int


@app.post("/v1/try")
def try_payout(body: TryPayout):
    return PAYOUTS.post("/internal/payouts", json=body.model_dump()).json()
