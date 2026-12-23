"""QuickPay: a made-up wallet, used to show what a pull request check says."""
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()
SESSIONS: dict[str, str] = {}
APPROVALS: dict[str, dict] = {}


def get_current_user(token: str = Header("")) -> str:
    user = SESSIONS.get(token)
    if user is None:
        raise HTTPException(401, "Log in first")
    return user


def enforce_amount_limit(amount: int) -> None:
    if amount > 100000:
        raise HTTPException(422, "Too much")


def require_approval(payout_id: str) -> None:
    record = APPROVALS.get(payout_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403, "Not approved")


class Account:
    def __init__(self, balance: int):
        self.balance = balance


ACCOUNTS = {"asha": Account(500000), "ravi": Account(20000)}


class Money(BaseModel):
    account: str
    amount: int


class Payout(Money):
    payout_id: str


@app.get("/balance/{account}")
def show_balance(account: str, user: str = Depends(get_current_user)):
    return {"balance": ACCOUNTS[account].balance}


@app.post("/deposit")
def deposit(body: Money, user: str = Depends(get_current_user)):
    ACCOUNTS[body.account].balance += body.amount
    return {"ok": True}


def send_payout(account: str, amount: int) -> None:
    ACCOUNTS[account].balance -= amount


@app.post("/payout")
def payout(body: Payout, user: str = Depends(get_current_user)):
    enforce_amount_limit(body.amount)
    require_approval(body.payout_id)
    send_payout(body.account, body.amount)
    return {"ok": True}


@app.post("/transfer")
def transfer(body: Payout, to: str, user: str = Depends(get_current_user)):
    """Send money to another account in this wallet."""
    enforce_amount_limit(body.amount)
    require_approval(body.payout_id)
    send_payout(body.account, body.amount)
    ACCOUNTS[to].balance += body.amount
    return {"ok": True}
