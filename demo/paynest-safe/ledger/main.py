"""PayNest ledger (fictional). Records fake money movements in memory."""
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PayNest ledger (fictional)")

ENTRIES: list[dict] = []


class Entry(BaseModel):
    payout_id: str
    recipient: str
    amount_paise: int
    mode: str


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/entries")
def add(entry: Entry):
    ENTRIES.append(entry.model_dump())
    return {"ok": True}


@app.get("/entries")
def entries():
    return ENTRIES
