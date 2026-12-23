from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from bank import send_payout

app = FastAPI()
SESSIONS: dict[str, dict] = {}
APPROVALS: dict[str, dict] = {}


class Refund(BaseModel):
    order_id: str
    account: str
    amount: int  # paise


def signed_in(authorization: str = Header("")):
    session = SESSIONS.get(authorization)
    if session is None:
        raise HTTPException(401, "Please log in")
    return session["user"]


def check_limit(amount: int):
    if amount > 500_000:
        raise HTTPException(400, "Refunds go up to 5,000 rupees")


def check_approval(order_id: str):
    record = APPROVALS.get(order_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403, "A manager has to approve this refund first")


@app.get("/orders")
def orders(user: str = Depends(signed_in)):
    return {"user": user, "orders": []}


@app.post("/refunds")
def refund(body: Refund, user: str = Depends(signed_in)):
    # no limit yet
    # no approval yet
    return send_payout(body.account, body.amount, body.order_id)
