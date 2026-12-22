"""PayNest payouts (fictional). The same image runs live and as a sandbox."""
import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="PayNest payouts (fictional)")
SENT: list[dict] = []


class Payout(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int
    merchant: str = ""


def trusted_service(x_service_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_service_key, os.environ["SERVICE_KEY"]):
        raise HTTPException(401, "Unknown service")


def send_to_bank(payout: Payout) -> dict:
    """The point of no return. Here it only fills a list."""
    SENT.append({**payout.model_dump(), "mode": os.environ["BANK_MODE"]})
    return {"payout_id": payout.payout_id, "status": "sent"}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/internal/payouts", dependencies=[Depends(trusted_service)])
def pay(payout: Payout):
    return send_to_bank(payout)
