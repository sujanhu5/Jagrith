import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()
WORKER_KEY = os.environ["WORKER_KEY"]


def worker_only(x_worker_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_worker_key, WORKER_KEY):
        raise HTTPException(401)


def settle_batch(batch_id: str) -> str:
    """Fake batch payout: money leaves here."""
    return batch_id


@app.get("/status")
def status():
    return {"ok": True}


@app.post("/run", dependencies=[Depends(worker_only)])
def run(batch_id: str):
    return settle_batch(batch_id)
