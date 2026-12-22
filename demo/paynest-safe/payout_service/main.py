"""PayNest payout service (fictional). Runs twice: once live, once as a sandbox."""
import hmac
import os

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="PayNest payout service (fictional)")

BANK_MODE = os.environ.get("BANK_MODE", "sandbox")
PAYOUT_KEY = os.environ["PAYOUT_KEY"]
LEDGER_URL = os.environ["LEDGER_URL"]


class Payout(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int


def require_service_key(x_service_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_service_key, PAYOUT_KEY):
        raise HTTPException(401, "Unknown service")


def send_money(payout: Payout) -> dict:
    """The point of no return. Here it only writes to a fake ledger."""
    entry = {**payout.model_dump(), "mode": BANK_MODE}
    httpx.post(f"{LEDGER_URL}/entries", json=entry).raise_for_status()
    return {"payout_id": payout.payout_id, "mode": BANK_MODE, "status": "sent"}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/internal/payouts", dependencies=[Depends(require_service_key)])
def pay(payout: Payout):
    return send_money(payout)
