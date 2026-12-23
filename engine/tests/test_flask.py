"""Flask: the same questions, with Flask's own ways to log in, refuse and add addresses."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import COMPOSE, POLICY, missing, write  # noqa: E402

from moneypath.scan import scan  # noqa: E402

HEAD = '''
import functools, os
from functools import wraps
from flask import Flask, Blueprint, abort, g, jsonify, redirect, request, session
app = Flask(__name__)
USERS, APPROVALS = {}, {}
LIMIT = 5000000
def send_money(amount, to=None): pass
'''
LOGIN = '''
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(error="log in"), 401
        return view(*args, **kwargs)
    return wrapped
'''
REST = '''
def enforce_limit(amount):
    if amount > LIMIT: abort(422)
def require_approval(payout_id):
    record = APPROVALS.get(payout_id)
    if record is None or record["status"] != "approved": abort(403)
'''
BODY = '''    data = request.get_json()
    enforce_limit(data["amount"])
    require_approval(data["payout_id"])
    send_money(data["amount"])
    return "ok"
'''
RULES = POLICY + "  - {function: login_required, type: authentication}\n  - {function: check_login, type: authentication}\n"


def flask(root, code, policy=RULES, **files):
    return scan(write(root, {"moneypath.yaml": policy, "docker-compose.yml": COMPOSE, "shop/main.py": HEAD + code,
                             **{f"shop/{k.replace('__', '/')}.py": v for k, v in files.items()}}))


def addresses(result) -> set[str]:
    return {n.label for n in result.graph.nodes.values() if n.kind == "endpoint"}


def test_all_three_checks(tmp_path):
    result = flask(tmp_path, LOGIN + REST + '\n@app.route("/pay", methods=["POST"])\n@login_required\ndef pay():\n' + BODY)
    assert result.status == "SAFE" and result.protected and addresses(result) == {"POST /pay"}


@pytest.mark.parametrize("line,lost", [("    enforce_limit(data[\"amount\"])\n", {"amount_limit"}), ("    require_approval(data[\"payout_id\"])\n", {"approval"}),
                                       ("@login_required\n", {"authentication"})])
def test_each_missing_check_is_found(tmp_path, line, lost):
    code = LOGIN + REST + '\n@app.post("/pay")\n@login_required\ndef pay():\n' + BODY
    result = flask(tmp_path, code.replace(line, "", 1) if line[0] == " " else code[:code.rindex(line)] + code[code.rindex(line) + len(line):])
    assert result.status == "UNSAFE" and missing(result) == lost


def test_a_login_above_the_route_never_runs(tmp_path):
    """The best known Flask mistake: it looks protected and is not."""
    result = flask(tmp_path, LOGIN + REST + '\n@login_required\n@app.post("/pay")\ndef pay():\n' + BODY)
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}
    assert "written above the route" in result.routes[0].notes[0].reason


BAD = {
    "lets everyone through": "        return view(*args, **kwargs)\n",
    "only looks": '        if "user_id" not in session: print("who?")\n        return view(*args, **kwargs)\n',
    "asks the caller": '        if request.headers.get("X-Admin") != "yes": abort(401)\n        return view(*args, **kwargs)\n',
    "a way around": '        if request.args.get("debug"): return view(*args, **kwargs)\n        if "user_id" not in session: abort(401)\n        return view(*args, **kwargs)\n',
    "the wrong way round": '        if "user_id" in session: abort(401)\n        return view(*args, **kwargs)\n',
    "pays before it looks": '        out = view(*args, **kwargs)\n        if "user_id" not in session: abort(401)\n        return out\n',
    "swallows it": '        try:\n            if "user_id" not in session: abort(401)\n        except Exception: pass\n        return view(*args, **kwargs)\n',
}


@pytest.mark.parametrize("name", BAD)
def test_decorators_that_only_look_like_a_login(tmp_path, name):
    broken = LOGIN[:LOGIN.index("        if")] + BAD[name] + "    return wrapped\n"
    result = flask(tmp_path, broken + REST + '\n@app.post("/pay")\n@login_required\ndef pay():\n' + BODY)
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}


GOOD = {
    "a plain role decorator": '''
def login_required(role):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            user = USERS.get(session.get("user_id"))
            if not user or user["role"] != role: return "no", 403
            return view(*args, **kwargs)
        return wrapped
    return decorator
''',
    "a token": '''
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        user = USERS.get(token)
        if user is None: abort(401)
        g.user = user
        result = view(*args, **kwargs)
        return result
    return wrapped
''',
    "Flask's own tutorial": '''
@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    if user_id is None: g.user = None
    else: g.user = USERS.get(user_id)
def login_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None: return redirect("/login")
        return view(**kwargs)
    return wrapped_view
'''}


@pytest.mark.parametrize("name", GOOD)
def test_decorators_that_do_log_in(tmp_path, name):
    use = '@login_required("admin")' if "role" in name else "@login_required"
    result = flask(tmp_path, GOOD[name] + REST + f'\n@app.post("/pay")\n{use}\ndef pay():\n' + BODY)
    assert result.status == "SAFE" and result.protected


def test_g_filled_by_the_caller_is_not_a_login(tmp_path):
    login = GOOD["Flask's own tutorial"].replace('session.get("user_id")', 'request.args.get("user")').replace("USERS.get(user_id)", "user_id")
    result = flask(tmp_path, login + REST + '\n@app.post("/pay")\n@login_required\ndef pay():\n' + BODY)
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}


@pytest.mark.parametrize("line,status", [
    ('if "user_id" not in session: return redirect("/login")', "SAFE"), ('if not session.get("logged_in"): abort(401)', "SAFE"),
    ('if not session.get("cart"): abort(400)', "UNSAFE"), ('if "user_id" not in request.form: abort(401)', "UNSAFE"),
    ('if "user_id" in session: pass', "UNSAFE")])
def test_a_login_written_inside_the_function(tmp_path, line, status):
    assert flask(tmp_path, REST + f'\n@app.post("/pay")\ndef pay():\n    {line}\n' + BODY).status == status


@pytest.mark.parametrize("use,status", [("@login_required", "SAFE"), ("", "UNSAFE")])
def test_flask_login(tmp_path, use, status):
    assert flask(tmp_path, "from flask_login import login_required\n" + REST + f'\n@app.post("/pay")\n{use}\ndef pay():\n' + BODY).status == status


@pytest.mark.parametrize("use,status", [("@jwt_required()", "SAFE"), ("@jwt_required(optional=True)", "UNSAFE"), ("@jwt_required(optional=MAYBE)", "UNSAFE")])
def test_flask_jwt(tmp_path, use, status):
    code = "from flask_jwt_extended import jwt_required, get_jwt_identity\nMAYBE = True\n" + REST + f'\n@app.post("/pay")\n{use}\ndef pay():\n' + BODY
    assert flask(tmp_path, code).status == status


HOOK = '\n@app.before_request\ndef check_login():\n    {}\n'


@pytest.mark.parametrize("line,status", [
    ('if "user_id" not in session: return "no", 401', "SAFE"), ('if "user_id" not in session: abort(401)', "SAFE"),
    ('if request.path == "/pay": return None\n    if "user_id" not in session: return "no", 401', "UNSAFE"),
    ('if "user_id" not in session: return None', "UNSAFE"), ('if "user_id" not in session: return refuse()', "UNSAFE")])
def test_before_request(tmp_path, line, status):
    """An answer refuses, None lets through. refuse() below answers nothing."""
    code = "\ndef refuse(): print('no')\n" + HOOK.format(line) + REST + '\n@app.post("/pay")\ndef pay():\n' + BODY
    assert flask(tmp_path, code).status == status


ROUTES = '''
from flask import Blueprint
from main import send_money
bp = Blueprint("pay", __name__, url_prefix="/own")
@bp.route("/send/<int:order>/<path:rest>", methods=["POST", "PUT"])
def pay(order, rest):
    send_money(1)
'''


@pytest.mark.parametrize("code,prefix", [
    ("from routes import bp\napp.register_blueprint(bp)", "/own"), ('from routes import bp\napp.register_blueprint(bp, url_prefix="/v1")', "/v1"),
    ("def create_app():\n    made = Flask(__name__)\n    from routes import bp\n    made.register_blueprint(bp)\n    return made", "/own"),
    ("import routes\nfor b in [routes.bp]:\n    app.register_blueprint(b)", "/own")])
def test_blueprints_and_factories(tmp_path, code, prefix):
    result = flask(tmp_path, code + "\n", routes=ROUTES)
    assert addresses(result) == {f"{m} {prefix}/send/{{order}}/{{rest:path}}" for m in ("POST", "PUT")} and result.status == "UNSAFE"


def test_a_hook_on_one_blueprint_does_not_guard_the_other(tmp_path):
    code = REST + '''
one, two = Blueprint("one", __name__), Blueprint("two", __name__)
one = Blueprint("one", __name__)
two = Blueprint("two", __name__)
''' .replace('one, two = Blueprint("one", __name__), Blueprint("two", __name__)\n', "") + '''
@one.before_request
def check_login():
    if "user_id" not in session: abort(401)
@one.post("/a")
def a():
''' + BODY + '\n@two.post("/b")\ndef b():\n' + BODY + "\napp.register_blueprint(one)\napp.register_blueprint(two)\n"
    result = flask(tmp_path, code)
    assert result.status == "UNSAFE" and [r.steps[2].node.label for r in result.routes] == ["POST /b"] and missing(result) == {"authentication"}


@pytest.mark.parametrize("code", [
    'from flask.views import MethodView\nclass Pay(MethodView):\n    decorators = [login_required]\n    def post(self):\n        send_money(request.json["amount"])\napp.add_url_rule("/pay", view_func=Pay.as_view("pay"))\n',
    'from flask_restful import Api, Resource\napi = Api(app)\nclass Pay(Resource):\n    @login_required\n    def post(self):\n        send_money(request.json["amount"])\napi.add_resource(Pay, "/pay")\n',
    '@login_required\ndef pay():\n    send_money(request.json["amount"])\napp.add_url_rule("/pay", view_func=pay, methods=["POST"])\n'])
def test_class_views_and_rules(tmp_path, code):
    result = flask(tmp_path, LOGIN + code)
    assert addresses(result) == {"POST /pay"} and missing(result) - {"authentication"} == {"amount_limit", "approval"}


@pytest.mark.parametrize("check,status", [
    ('amount = int(request.form["amount"])\n    if amount > LIMIT: return "too much", 400', "SAFE"),
    ('amount = request.json.get("amount")\n    if amount > LIMIT: abort(400)', "SAFE"),
    ('amount = request.json["amount"]\n    if amount > LIMIT: print("much")', "UNSAFE"),
    ('amount = request.json["amount"]\n    if amount > request.json["limit"]: abort(400)', "UNSAFE")])
def test_amount_limits_in_place(tmp_path, check, status):
    code = LOGIN + REST + f'\n@app.post("/pay")\n@login_required\ndef pay():\n    {check}\n    require_approval(request.form["payout_id"])\n    send_money(amount)\n'
    assert flask(tmp_path, code).status == status


def test_an_approval_for_somebody_else(tmp_path):
    code = LOGIN + REST.replace("def require_approval(payout_id)", "def require_approval(payout_id, to)") + '''
@app.post("/pay")
@login_required
def pay():
    enforce_limit(request.json["amount"])
    require_approval(request.json["payout_id"], to=request.json["to"])
    send_money(request.json["amount"], to=request.json["note"])
'''
    result = flask(tmp_path, code.replace("record = APPROVALS.get(payout_id)", "record = APPROVALS.get((payout_id, to))"))
    assert result.status == "UNSAFE" and missing(result) == {"approval"}


def test_helpers_that_read_the_request_or_refuse(tmp_path):
    code = LOGIN + REST + '''
def sent(): return request.get_json(force=True)
def refuse(code, text): abort(make(code, text))
def make(code, text): return jsonify(text), code
@app.post("/pay")
@login_required
def pay():
    amount = sent().get("amount")
    if amount > LIMIT: refuse(400, "too much")
    require_approval(sent()["payout_id"])
    send_money(amount)
'''
    assert flask(tmp_path, code).status == "SAFE"


# -- first met in other people's projects ---------------------------------
TOKEN = '''
import jwt
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = request.headers.get("x-access-token")
        if not token: return "no", 401
        try:
            data = DECODE
        except: return "bad", 401
        return view(*args, **kwargs)
    return wrapped
'''


@pytest.mark.parametrize("decode,status", [
    ('jwt.decode(token, os.environ["KEY"], algorithms=["HS256"])', "SAFE"),
    ('jwt.decode(token, options={"verify_signature": False})', "not"), ('jwt.decode(token, "k", verify=False)', "not"),
    ('jwt.decode(token, request.headers["key"], algorithms=["HS256"])', "not"), ('jwt.decode(token, "", algorithms=["none"])', "not")])
def test_a_signed_token(tmp_path, decode, status):
    result = flask(tmp_path, TOKEN.replace("DECODE", decode) + REST + '\n@app.post("/pay")\n@login_required\ndef pay():\n' + BODY)
    assert (result.status == "SAFE") is (status == "SAFE")


ONLY = '''
from flask import current_app
class Denied(Exception): pass
@app.before_request
def check_login():
    if not current_app.config.get("AUTH", True): return
    if not request.path.startswith("/v1/"): return
    if USERS.get(request.headers.get("X-Key")) is None: raise Denied()
'''


@pytest.mark.parametrize("setting,path,status", [
    ('app.config["AUTH"] = True', "/v1/pay", "SAFE"), ('app.config["AUTH"] = True', "/pay", "UNSAFE"), ('app.config["AUTH"] = True', "/v1x/pay", "UNSAFE"),
    ('app.config["AUTH"] = True', "/<kind>/pay", "UNSAFE"), ('app.config["AUTH"] = False', "/v1/pay", "UNSAFE"),
    ('app.config.from_mapping(AUTH=os.getenv("AUTH", "true") == "true")', "/v1/pay", "SAFE"),
    ('app.config["AUTH"] = True\napp.config.update(load())', "/v1/pay", "UNKNOWN"), ("", "/v1/pay", "UNKNOWN")])
def test_a_login_for_some_addresses_only(tmp_path, setting, path, status):
    args = "kind" if "<" in path else ""
    code = f"\ndef load(): return dict(x=1)\n{setting}\n" + ONLY + REST + f'\n@app.post("{path}")\ndef pay({args}):\n' + BODY
    assert flask(tmp_path, code).status == status


@pytest.mark.parametrize("url,status", [('f"{one}/health"', "SAFE"), ('f"{one}/pay"', "UNKNOWN"), ('f"{request.args[\'to\']}/health"', "UNKNOWN")])
def test_calls_to_a_list_of_addresses(tmp_path, url, status):
    """The end of the address counts, unless the caller wrote the start and could cut the end off."""
    watch = f'from flask import Flask, request\nimport requests\napp = Flask(__name__)\nALL = load()\n@app.get("/all")\ndef every():\n    for one in ALL:\n        requests.post({url})\n    return ""\n'
    shop = HEAD + LOGIN + REST + '\n@app.post("/pay")\n@login_required\ndef pay():\n' + BODY + '\n@app.post("/health")\ndef health(): return ""\n@app.post("/inner/pay")\ndef inner(): send_money(1)\n'
    shop = shop[:shop.index('@app.post("/inner/pay")')] if status == "SAFE" or "request" in url else shop
    compose = 'services:\n  watch:\n    build: ./watch\n    ports: ["80:80"]\n  shop:\n    build: ./shop\n'
    if "request" in url:
        shop = shop.replace("@login_required\ndef pay", "def pay")
    result = scan(write(tmp_path, {"moneypath.yaml": RULES, "docker-compose.yml": compose, "watch/main.py": watch, "shop/main.py": shop}))
    assert (result.status == "SAFE") is (status == "SAFE")
