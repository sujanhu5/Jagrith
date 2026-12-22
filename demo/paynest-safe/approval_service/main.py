"""PayNest approval service (fictional). A person approves one exact payout."""
import hmac
import os

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="PayNest approval service (fictional)")

APPROVER_TOKEN = os.environ["APPROVER_TOKEN"]
APPROVALS: dict[str, dict] = {}


class Approval(BaseModel):
    recipient: str
    amount_paise: int


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/approvals/{payout_id}")
def approve(payout_id: str, body: Approval, x_approver_token: str = Header(default="")):
    if not hmac.compare_digest(x_approver_token, APPROVER_TOKEN):
        raise HTTPException(401, "Only an approver can do this")
    APPROVALS[payout_id] = body.model_dump()
    return {"status": "approved"}


@app.get("/approvals/{payout_id}")
def read(payout_id: str, recipient: str, amount_paise: int):
    wanted = {"recipient": recipient, "amount_paise": amount_paise}
    return {"status": "approved" if APPROVALS.get(payout_id) == wanted else "missing"}
