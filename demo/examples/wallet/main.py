from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from bank import send_payout

app = FastAPI()
SESSIONS: dict[str, dict] = {}
APPROVALS: dict[str, dict] = {}
LIMIT = 1_000_000  # paise


class Withdrawal(BaseModel):
    request_id: str
    account: str
    amount: int


def signed_in(authorization: str = Header("")):
    session = SESSIONS.get(authorization)
    if session is None:
        raise HTTPException(401, "Please log in")
    return session["user"]


def check_limit(amount: int):
    if amount > LIMIT:
        raise HTTPException(400, "This is above the limit for one withdrawal")


def check_approval(request_id: str, account: str, amount: int):
    record = APPROVALS.get(request_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403, "This withdrawal was not approved")
    if record["account"] != account or record["amount"] != amount:
        raise HTTPException(403, "The approval is for another withdrawal")


@app.post("/withdraw")
def withdraw(body: Withdrawal, user: str = Depends(signed_in)):
    check_limit(body.amount)
    check_approval(body.request_id, body.account, body.amount)
    return send_payout(body.account, body.amount, body.request_id)
