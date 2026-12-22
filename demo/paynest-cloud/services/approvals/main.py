"""PayNest approvals (fictional). Read-only here; approvers use another tool."""
from fastapi import FastAPI

app = FastAPI(title="PayNest approvals (fictional)")
APPROVED: dict[str, dict] = {}


@app.get("/approvals/{payout_id}")
def read(payout_id: str, recipient: str, amount_paise: int):
    wanted = {"recipient": recipient, "amount_paise": amount_paise}
    return {"status": "approved" if APPROVED.get(payout_id) == wanted else "missing"}
