import os

import requests
from fastapi import FastAPI

app = FastAPI()


@app.post("/nightly")
def nightly(order_id: str, amount: int):
    """Internal job. Only the private office network can reach it."""
    return requests.post(os.environ["PAYER_URL"] + "/release", params={"order_id": order_id, "amount": amount},
                         headers={"x-key": os.environ["PAYER_KEY"]}).json()
