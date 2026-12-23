import os

import httpx
from fastapi import FastAPI

app = FastAPI()


@app.post("/try")
def try_payment(body: dict):
    """For developers: no login needed, it is only the sandbox."""
    return httpx.post(os.environ["PAYMENTS_URL"] + "/pay", json=body).json()
