from functools import wraps

import httpx
from flask import Flask, abort, jsonify, request, session

app = Flask(__name__)
APPROVED_RUNS: dict[str, dict] = {}


def login_needed(view):
    @wraps(view)
    def inner(*args, **kwargs):
        if session.get("user") is None:
            abort(401)
        return view(*args, **kwargs)
    return inner


def check_limit(amount: int):
    if amount > 2_000_000:
        abort(400)


def check_approval(run_id: str):
    run = APPROVED_RUNS.get(run_id)
    if run is None or run["status"] != "approved":
        abort(403)


def send_salary(account: str, amount: int):
    httpx.post("https://bank.example/transfers", json={"account": account, "amount": amount})


@app.post("/salaries")
@login_needed
def pay_salary():
    body = request.get_json()
    check_limit(body["amount"])
    check_approval(body["run_id"])
    send_salary(body["account"], body["amount"])
    return jsonify(ok=True)


@app.post("/salaries/correction")
def correct_salary():
    body = request.get_json()
    send_salary(body["account"], body["amount"])
    return jsonify(ok=True)
