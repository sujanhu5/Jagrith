import httpx
from fastapi import FastAPI

app = FastAPI()


def send_payout(rider: str, amount: int) -> dict:
    return httpx.post("https://bank.example/transfers", json={"to": rider, "amount": amount}).json()


@app.post("/pay")
def pay(body: dict):
    """Only the gateway should ever call this."""
    return send_payout(body["rider"], body["amount"])
