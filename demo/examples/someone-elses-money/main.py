from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()
SESSIONS: dict[str, dict] = {}
APPROVALS: dict[str, dict] = {}
DATABASE = None  # opened when the app starts


class Transfer(BaseModel):
    transfer_id: str
    from_account: str
    to_account: str
    amount: int


def signed_in(authorization: str = Header("")):
    session = SESSIONS.get(authorization)
    if session is None:
        raise HTTPException(401, "Please log in")
    return session["user"]


def check_limit(amount: int):
    if amount > 1_000_000:
        raise HTTPException(400, "Too much for one transfer")


def check_approval(transfer_id: str):
    record = APPROVALS.get(transfer_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403, "Not approved")


def transfer_money(source: str, target: str, amount: int):
    row = DATABASE.execute("SELECT balance FROM accounts WHERE id = ?", (source,)).fetchone()
    if row["balance"] < amount:
        raise HTTPException(400, "Not enough money")
    DATABASE.execute("UPDATE accounts SET balance = balance - ? WHERE id = ?", (amount, source))
    DATABASE.execute("UPDATE accounts SET balance = balance + ? WHERE id = ?", (amount, target))
    DATABASE.commit()


@app.post("/transfers")
def transfer(body: Transfer, user: str = Depends(signed_in)):
    check_limit(body.amount)
    check_approval(body.transfer_id)
    transfer_money(body.from_account, body.to_account, body.amount)
    return {"ok": True}
