import os

import httpx
from fastapi import Depends, FastAPI

from guards import check_amount, check_approval, current_user
from routes import payouts, refunds

app = FastAPI()
app.include_router(payouts.router)
app.include_router(refunds.router)

WORKER_URL = os.environ["WORKER_URL"]
WORKER_KEY = os.environ["WORKER_KEY"]


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/batches")
def batch(batch_id: str, amount_paise: int, user: str = Depends(current_user)):
    check_amount(amount_paise)
    check_approval(batch_id)
    return httpx.post(f"{WORKER_URL}/run", params={"batch_id": batch_id}, headers={"x-worker-key": WORKER_KEY}).json()
