"""A small made-up shop for trying the approval desk.

It is protected by the very file that a MoneyPath fix adds to a project. Only the network call to the
desk is replaced by a direct one, because both run in this program.
"""
from __future__ import annotations

import secrets
from types import SimpleNamespace

import httpx
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from moneypath_check import guards_file

from .desk import Desk, DeskError

NAME = "Test shop"
KNOWN = [("Asha Traders", 180_000), ("Kiran Print House", 420_000), ("Meera Logistics", 950_000)]
START_PAISE = 50_000_000


class Payment(BaseModel):
    recipient: str
    amount_paise: int


class TestShop:
    __test__ = False  # not a pytest class

    def __init__(self, desk: Desk):
        self.desk, self.balance = desk, START_PAISE
        with desk._db() as db:
            row = db.execute("SELECT id, key FROM services WHERE name = ?", (NAME,)).fetchone()
        if row is None:
            row = {"id": secrets.token_hex(4), "key": secrets.token_hex(32)}
            with desk._write() as db:
                db.execute("INSERT INTO services VALUES (?, ?, ?, 'paise', 'unusual')", (row["id"], NAME, row["key"]))
            desk.brake.reset(row["id"], KNOWN)
        self.app = self._app(row["id"], row["key"], desk.path + ".test-shop-used")

    def _app(self, service: str, key: str, used: str) -> FastAPI:
        checks: dict = {"__name__": "moneypath_guards"}
        exec(compile(guards_file.write(False, True, {}, 1), "moneypath_guards.py", "exec"), checks)  # our own template, no input
        checks["os"] = SimpleNamespace(environ={"MONEYPATH_APPROVAL_KEY": key, "MONEYPATH_DESK": "here", "MONEYPATH_DESK_APP": service,
                                                "MONEYPATH_APPROVAL_DB": used})

        def direct(url: str, data: bytes, headers: dict) -> dict:
            try:
                return self.desk.ask(data, headers["X-Signature"])
            except DeskError as error:
                raise OSError(error.message) from None
        checks["_post"] = direct
        app = FastAPI()

        @app.post("/pay", dependencies=[Depends(checks["moneypath_approval"])])
        def pay(body: Payment) -> dict:
            self.balance -= body.amount_paise
            return {"message": "Paid"}
        return app

    async def pay(self, recipient: str, amount_paise: int) -> dict:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://shop") as client:
            reply = await client.post("/pay", json={"recipient": recipient, "amount_paise": amount_paise})
        data = reply.json()
        return {"paid": reply.status_code == 200, "message": data.get("message") or str(data.get("detail")), "balance_paise": self.balance}


__all__ = ["NAME", "TestShop"]
