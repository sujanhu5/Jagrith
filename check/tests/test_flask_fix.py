"""Flask projects: found, repaired and then really run. All of this code is our own."""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # the shared helpers live beside this file

from moneypath_check.workspace import Checks
from test_check import make

SHOP = '''"""A small Flask shop."""
from functools import wraps
from flask import Flask, jsonify, request, session

app = Flask(__name__)
app.secret_key = "test"
class Till: balance = 1000
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(error="log in"), 401
        return view(*args, **kwargs)
    return wrapped

@app.post("/login")
def enter():
    session["user_id"] = 1
    return "ok"

@app.route("/withdraw", methods=["POST"])
@login_required
def withdraw_money():
    data = request.get_json()
    Till.balance -= data["amount"]
    return jsonify(left=Till.balance)

@app.route(
    "/refund/<int:order>", methods=["POST"],
)
def refund_order(order):
    Till.balance -= int(request.form["amount"])
    return jsonify(left=Till.balance)
'''


def fixed(tmp_path, files):
    source, checks = make(tmp_path / "shop", files), Checks(tmp_path / "work")
    check = checks.from_folder(str(source))
    checks.repair(check)
    return source, checks, check


@pytest.fixture
def load(monkeypatch):
    names = ("main", "moneypath_guards")

    def go(folder: Path):
        monkeypatch.syspath_prepend(str(folder))
        for name in names:
            sys.modules.pop(name, None)
        return importlib.import_module("main")
    yield go
    for name in names:
        sys.modules.pop(name, None)


def test_a_repaired_flask_app_really_refuses_and_really_pays(tmp_path, monkeypatch, load):
    source, checks, check = fixed(tmp_path, {"main.py": SHOP})
    assert {d["address"]: d["missing"] for d in check.doors} == {
        "POST /withdraw": ["amount_limit", "approval"], "POST /refund/{order}": ["authentication", "amount_limit", "approval"]}
    assert check.fix["result_after"] == "SAFE"
    checks.apply(check)
    text = (source / "main.py").read_text("utf-8")
    assert "@login_required\n@moneypath_amount_limit\n@moneypath_approval\ndef withdraw_money" in text
    assert ")\n@login_required\n@moneypath_amount_limit_form_amount\n@moneypath_approval\ndef refund_order" in text  # its own login

    monkeypatch.setenv("MONEYPATH_APPROVAL_KEY", "K" * 40)
    monkeypatch.setenv("MONEYPATH_APPROVAL_DB", str(tmp_path / "used.db"))
    monkeypatch.chdir(source)
    shop = load(source)
    client = shop.app.test_client()

    def approval(address, body: bytes) -> str:
        (tmp_path / "body").write_bytes(body)
        return subprocess.run([sys.executable, "moneypath_guards.py", "POST", address, str(tmp_path / "body")], capture_output=True, text=True,
                              check=True).stdout.strip().removeprefix("X-Approval: ")

    def send(address, body, kind, yes=""):
        return client.post(address, data=body, content_type=kind, headers={"X-Approval": yes}).status_code
    json_, form = "application/json", "application/x-www-form-urlencoded"
    assert send("/withdraw", b'{"amount":40}', json_) == 401 and send("/refund/7", b"amount=40", form) == 401
    client.post("/login")
    assert send("/withdraw", b'{"amount":40}', json_) == 403
    yes = approval("/withdraw", b'{"amount":40}')
    assert send("/withdraw", b'{"amount":41}', json_, yes) == 403 and shop.Till.balance == 1000
    assert send("/withdraw", b'{"amount":40}', json_, yes) == 200 and shop.Till.balance == 960
    assert send("/withdraw", b'{"amount":40}', json_, yes) == 409
    for bad in (b'{"amount":5000001}', b'{"amount":-1}', b'{"amount":"NaN"}', b"[]", b"{}"):
        assert send("/withdraw", bad, json_, approval("/withdraw", bad)) == 422
    assert send("/refund/7", b"amount=60", form, approval("/refund/7", b"amount=60")) == 200 and shop.Till.balance == 900
    assert send("/refund/8", b"amount=60", form, approval("/refund/7", b"amount=60")) == 403
    monkeypatch.delenv("MONEYPATH_APPROVAL_KEY")
    assert send("/withdraw", b'{"amount":40}', json_, yes) == 503


def test_a_project_that_checks_the_session_in_place_gets_the_same_check(tmp_path, load):
    code = SHOP.replace("@login_required\ndef withdraw_money():\n", 'def withdraw_money():\n    if "user_id" not in session: return "log in", 401\n')
    code = code[:code.index("def login_required")] + code[code.index('@app.post("/login")'):]
    source, checks, check = fixed(tmp_path, {"main.py": code})
    assert check.fix["result_after"] == "SAFE"
    guards = next(f["patch"] for f in check.fix["files"] if f["name"] == "moneypath_guards.py")
    assert "session.get('user_id')" in guards and "MONEYPATH_LOGIN_TOKEN" not in guards
    checks.apply(check)
    client = load(source).app.test_client()
    assert client.post("/refund/1", data={"amount": 5}).status_code == 401


def test_flask_login_blueprints_and_undo(tmp_path):
    files = {"main.py": "from flask import Flask\nfrom flask_login import login_required\nfrom pay import bp\n\ndef create_app():\n    app = Flask(__name__)\n"
             "    app.register_blueprint(bp, url_prefix='/v1')\n    @app.get('/me')\n    @login_required\n    def me(): return ''\n    return app\n",
             "pay.py": "from flask import Blueprint, request\nbp = Blueprint('pay', __name__)\nclass A: balance = 5\n\n@bp.route('/send', methods=['POST'])\n"
             "def send_money():\n    A.balance -= request.json['amount']\n    return ''\n"}
    source, checks, check = fixed(tmp_path, files)
    before = {p.name: p.read_bytes() for p in source.iterdir()}
    assert [d["address"] for d in check.doors] == ["POST /v1/send"] and check.fix["result_after"] == "SAFE"
    checks.apply(check)
    assert "from flask_login import login_required" in (source / "pay.py").read_text("utf-8")
    checks.undo(check)
    assert {p.name: p.read_bytes() for p in source.iterdir()} == before


def test_what_it_cannot_edit_is_left_with_a_reason(tmp_path):
    code = SHOP + "\nfrom flask.views import MethodView\nclass Pay(MethodView):\n    def post(self):\n        Till.balance -= 5\n        return ''\napp.add_url_rule('/class', view_func=Pay.as_view('p'))\n"
    _, _, check = fixed(tmp_path, {"main.py": code})
    assert any(x["door"] == "POST /class" and "cannot edit safely" in x["why"] for x in check.fix["left"])
