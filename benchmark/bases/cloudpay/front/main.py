import os

import requests
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()
LOGINS = {}
APPROVED = set()
LIMIT = int(os.getenv("LIMIT", "1000000"))


class Order(BaseModel):
    order_id: str
    amount: int


def verify_login(login: str = Header(default="")):
    if login not in LOGINS:
        raise HTTPException(401)


def cap_amount(amount: int):
    if amount > LIMIT:
        raise HTTPException(422)


def is_approved(order_id: str) -> bool:
    return order_id in APPROVED


@app.post("/orders", dependencies=[Depends(verify_login)])
def pay_order(order: Order):
    cap_amount(order.amount)
    if not is_approved(order.order_id):
        raise HTTPException(403)
    return requests.post(os.environ["PAYER_URL"] + "/release", params=order.model_dump(),
                         headers={"x-key": os.environ["PAYER_KEY"]}).json()
