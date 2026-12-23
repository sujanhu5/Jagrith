import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()
SESSIONS: dict[str, dict] = {}
APPROVALS: dict[str, dict] = {}


class Payout(BaseModel):
    payout_id: str
    rider: str
    amount: int


def signed_in(authorization: str = Header("")):
    session = SESSIONS.get(authorization)
    if session is None:
        raise HTTPException(401, "Please log in")
    return session["user"]


def check_limit(amount: int):
    if amount > 300_000:
        raise HTTPException(400, "Riders are paid up to 3,000 rupees at once")


def check_approval(payout_id: str):
    record = APPROVALS.get(payout_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403, "Not approved")


@app.post("/riders/pay")
def pay_rider(body: Payout, user: str = Depends(signed_in)):
    check_limit(body.amount)
    check_approval(body.payout_id)
    return httpx.post("http://payments:8000/pay", json=body.model_dump()).json()
