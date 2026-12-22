import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()


def known_service(x_key: str = Header(default="")):
    if not hmac.compare_digest(x_key, os.environ["PAYER_KEY"]):
        raise HTTPException(401)


def release_funds(order_id: str, amount: int):
    """Fake release: money leaves here."""
    return {"order_id": order_id, "amount": amount}


@app.get("/ping")
def ping():
    return "ok"


@app.post("/release", dependencies=[Depends(known_service)])
def release(order_id: str, amount: int):
    return release_funds(order_id, amount)
