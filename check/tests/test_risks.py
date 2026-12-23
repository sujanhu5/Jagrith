"""Whose money is it, and can it be spent twice? Honest code must stay quiet."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # the shared helpers live beside this file

from moneypath_check.workspace import Checks
from test_check import make

HEAD = '''from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel
app = FastAPI()
TOKENS = {}
class Wallet: balance = 1; user_id = 1
class Pay(BaseModel):
    from_account: int
    to_account: int
    amount: int
    pin: str
def get_db(): yield make()
def get_current_user(token: str = Header("")):
    user = TOKENS.get(token)
    if user is None: raise HTTPException(401)
    return user
'''
HANDLER = '''
@app.post("/pay")
def pay(body: Pay, user=Depends(get_current_user), db=Depends(get_db)):
'''


def risks(tmp_path, code, head=HEAD):
    check = Checks(tmp_path / "w").from_folder(str(make(tmp_path / "p", {"main.py": head + code})))
    assert check.doors, check.found
    return {r["kind"] for r in check.risks}


OWNER = {
    "an account from the request": ("    w = db.get(Wallet, body.from_account)\n    w.balance -= body.amount\n", True),
    "the person's own wallet": ("    w = db.query(Wallet).filter_by(user_id=user.id).one()\n    w.balance -= body.amount\n", False),
    "compared afterwards": ("    w = db.get(Wallet, body.from_account)\n    if w.user_id != user.id: raise HTTPException(403)\n    w.balance -= body.amount\n", False),
    "looked up with both": ("    w = db.query(Wallet).filter(Wallet.id == body.from_account, Wallet.user_id == user.id).one()\n    w.balance -= body.amount\n", False),
    "the wallet's PIN": ("    w = db.get(Wallet, body.from_account)\n    if not verify(body.pin, w.pin): raise HTTPException(403)\n    w.balance -= body.amount\n", False),
    "only the receiver is compared": ("    w = db.get(Wallet, body.from_account)\n    if body.to_account == user.id: raise HTTPException(400)\n    w.balance -= body.amount\n", True),
    "through two helpers": ("    move(db, body.from_account, body.amount)\ndef move(db, who, amount): take(find(db, who), amount)\ndef find(db, who): return db.get(Wallet, who)\ndef take(w, amount): w.balance -= amount\n", True),
    "a helper that checks": ("    move(db, body.from_account, body.amount, user)\ndef move(db, who, amount, user):\n    w = db.get(Wallet, who)\n    mine(w, user)\n    w.balance -= amount\ndef mine(w, user):\n    if w.user_id != user.id: raise HTTPException(403)\n", False),
    "SQL with the request's account": ('    db.execute("UPDATE wallets SET balance = balance - %s WHERE id = %s", (body.amount, body.from_account))\n', True),
    "SQL with the person's account": ('    db.execute("UPDATE wallets SET balance = balance - %s WHERE id = %s", (body.amount, user.id))\n', False),
    "staff who act for a customer": ("    if user.role != 'teller': raise HTTPException(403)\n    w = db.get(Wallet, body.from_account)\n    w.balance -= body.amount\n", False),
    "a service with the same name": ("    service = Payer(db)\n    service.pay(body.from_account, body.amount)\nclass Payer:\n    def __init__(self, db): self.db = db\n    def pay(self, who, amount):\n        w = self.db.get(Wallet, who)\n        w.balance -= amount\n", True),
    "SQL with both": ('    db.execute("UPDATE wallets SET balance = balance - :a WHERE id = :w AND owner = :u", {"a": body.amount, "w": body.from_account, "u": user.id})\n', False),
}


@pytest.mark.parametrize("name", OWNER)
def test_whose_money_is_it(tmp_path, name):
    code, bad = OWNER[name]
    assert ("owner" in risks(tmp_path, HANDLER + code)) is bad


MINE = "    w = db.query(Wallet).filter_by(user_id=user.id){}.one()\n"
CHECK = "    if w.balance < body.amount: raise HTTPException(400)\n"
TWICE = {
    "read, check, write": (MINE.format("") + CHECK + "    w.balance -= body.amount\n    db.commit()\n", True),
    "worked out first": (MINE.format("") + CHECK + "    new = w.balance - body.amount\n    w.balance = new\n    db.commit()\n", True),
    "a comment about locks": ('    """No lock and no FOR UPDATE here."""\n' + MINE.format("") + CHECK + "    w.balance -= body.amount\n    db.commit()\n", True),
    "rounded on the way": (MINE.format("") + CHECK + "    old = w.balance\n    new = old - body.amount\n    w.balance = float(new)\n    db.commit()\n", True),
    "a balance with its own table": ("    balance = db.query(Wallet).filter_by(user_id=user.id).one()\n    if balance.amount < body.amount: raise HTTPException(400)\n    balance.amount -= body.amount\n    db.commit()\n", True),
    "SQL, compared without a name": ('    db.execute("SELECT balance FROM w WHERE id=%s", (user.id,))\n    if body.amount > db.fetchall()[0][0]: raise HTTPException(400)\n'
                                     '    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s", (body.amount, user.id))\n', True),
    "SQL, only checked for zero": ('    db.execute("SELECT balance FROM w WHERE id=%s", (user.id,))\n    if body.amount <= 0: raise HTTPException(400)\n'
                                   '    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s", (body.amount, user.id))\n', False),
    "a locked row": (MINE.format(".with_for_update()") + CHECK + "    w.balance -= body.amount\n    db.commit()\n", False),
    "SQL after a check": ('    row = db.execute("SELECT balance FROM w WHERE id=%s", (user.id,)).one()\n    if row.balance < body.amount: raise HTTPException(400)\n'
                          '    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s", (body.amount, user.id))\n', True),
    "SQL that checks itself": ('    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s AND balance >= %s", (body.amount, user.id, body.amount))\n', False),
    "SQL that locks": ('    row = db.execute("SELECT balance FROM w WHERE id=%s FOR UPDATE", (user.id,)).one()\n    if row.balance < body.amount: raise HTTPException(400)\n'
                       '    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s", (body.amount, user.id))\n', False),
    "MongoDB, checked in one step": ('    db.w.update_one({"user": user.id, "balance": {"$gte": body.amount}}, {"$inc": {"balance": -body.amount}})\n', False),
    "MongoDB after a check": ('    w = db.w.find_one({"user": user.id})\n    if w["balance"] < body.amount: raise HTTPException(400)\n'
                              '    db.w.update_one({"user": user.id}, {"$inc": {"balance": -body.amount}})\n', True),
    "money that comes in": (MINE.format("") + "    w.balance += body.amount\n    other(body.amount)\ndef other(amount): payouts.create(amount)\n", False),
}


@pytest.mark.parametrize("name", TWICE)
def test_can_it_be_spent_twice(tmp_path, name):
    code, bad = TWICE[name]
    code = code.replace("payouts.create", "bank.payouts.create")
    assert ("twice" in risks(tmp_path, HANDLER + code)) is bad


FLASK = '''from functools import wraps
from flask import Flask, request, session, g
app = Flask(__name__)
def login_required(view):
    @wraps(view)
    def wrapped(*a, **k):
        if "user_id" not in session: return "no", 401
        return view(ARGS*a, **k)
    return wrapped
'''


@pytest.mark.parametrize("args,sign,body,bad", [
    ("", "", 'account = request.form["account"]', True), ("", "", 'account = session["user_id"]', False),
    ("session['user_id'], ", "user_id", 'account = request.json["account"]', True), ("session['user_id'], ", "user_id", "account = user_id", False),
    ("", "", 'account = request.json.get("account")\n    if account != session["user_id"]: return "no", 403', False)])
def test_flask(tmp_path, args, sign, body, bad):
    code = f'''
@app.post("/pay")
@login_required
def pay({sign}):
    {body}
    db.execute("UPDATE w SET balance = balance - %s WHERE id = %s", (request.json["amount"], account))
    return ""
'''
    assert ("owner" in risks(tmp_path, code, FLASK.replace("ARGS", args))) is bad


def test_without_a_login_there_is_nobody_to_compare_with(tmp_path):
    code = '\n@app.post("/pay")\ndef pay(body: Pay, db=Depends(get_db)):\n    w = db.get(Wallet, body.from_account)\n    w.balance -= body.amount\n'
    assert risks(tmp_path, code) == {"twice"}  # "no login" is reported already; two requests can still overwrite each other


def test_a_pull_request_gets_a_warning_and_is_not_blocked():
    from moneypath_check import comment
    from moneypath_check.review import review
    demo = Path(__file__).resolve().parents[2] / "demo" / "pull-request"
    found = review(demo / "before", demo / "someone-else")
    assert found.verdict == "passed" and [(r["kind"], r["door"]) for r in found.risks] == [("owner", "POST /transfer")]  # POST /payout was like that before
    assert "do not block" in comment.markdown(found) and "::warning file=main.py" in comment.marks(found) and "::error" not in comment.marks(found)
    assert review(demo / "someone-else", demo / "someone-else").risks == []


def test_names_from_the_project_cannot_write_into_the_comment():
    from moneypath_check import comment
    from moneypath_check.review import Review
    bad = {"kind": "owner", "door": "POST /a`\n::error::x", "file": "a,b\n.py", "line": 1, "text": "<img src=x>\n::error::y", "advice": "z"}
    marks, words = comment.marks(Review("passed", risks=[bad])), comment.markdown(Review("passed", risks=[bad]))
    assert marks.count("\n") == 1 and "\\<img" in words and " <img" not in words and "\n::error" not in words
