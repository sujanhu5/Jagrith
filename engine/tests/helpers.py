"""A tiny one-service project that tests can bend in one place at a time."""
import textwrap
from pathlib import Path

from moneypath.scan import scan

POLICY = """
version: 1
payouts:
  - function: send_money
max_amount_paise: 5000000
guards:
  - {function: require_user, type: authentication}
  - {function: enforce_limit, type: amount_limit}
  - {function: require_approval, type: approval}
  - {function: require_key, type: service_key}
"""
COMPOSE = """
services:
  shop:
    build: ./shop
    ports: ["8000:8000"]
    environment:
      LIMIT: "5000000"
"""
HEADER = """
import hmac, os
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Header, HTTPException
SESSIONS = {}
APPROVALS = {}
LIMIT = int(os.environ["LIMIT"])
app = FastAPI()
def send_money(amount): pass
"""
USER = """
def require_user(token: str = Header("")):
    user = SESSIONS.get(token)
    if user is None:
        raise HTTPException(401)
    return user
"""
AMOUNT = """
def enforce_limit(amount):
    if amount > LIMIT:
        raise HTTPException(422)
"""
APPROVAL = """
def require_approval(payout_id):
    record = APPROVALS.get(payout_id)
    if record is None or record["status"] != "approved":
        raise HTTPException(403)
"""
GUARDS = USER + AMOUNT + APPROVAL
PAY = """
@app.post("/pay")
def pay(payout_id: str, amount: int, user=Depends(require_user)):
    enforce_limit(amount)
    require_approval(payout_id)
    send_money(amount)
"""


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), "utf-8")
    return root


def shop(root: Path, code: str, compose: str = COMPOSE, policy: str = POLICY, **more: str) -> Path:
    files = {"moneypath.yaml": policy, "docker-compose.yml": compose, "shop/main.py": HEADER + textwrap.dedent(code)}
    return write(root, files | {k.replace("__", "/") + ".py": v for k, v in more.items()})


def check(root: Path, code: str, **kw):
    return scan(shop(root, code, **kw))


def missing(result) -> set[str]:
    return {g for r in result.routes for g in (*r.missing, *r.unconfirmed)}
