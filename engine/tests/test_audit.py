"""Ways a payout could hide from the engine. None of these may be SAFE."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import COMPOSE, GUARDS, HEADER, PAY, POLICY, check, missing, write  # noqa: E402

from moneypath.scan import scan  # noqa: E402

HEAD = '\n@app.post("/pay")\ndef pay(payout_id: str, amount: int, user=Depends(require_user)):\n    enforce_limit(amount)\n'

HIDDEN = {
    "finally": "    try:\n        require_approval(payout_id)\n    finally:\n        send_money(amount)\n",
    "suppress": "    with contextlib.suppress(Exception):\n        require_approval(payout_id)\n    send_money(amount)\n",
    "method on self": "    Desk().pay(amount)\n",
    "inherited method": "    Shop().pay(amount)\n",
    "constructor": "    Order(amount)\n",
    "callable object": "    runner(amount)\n",
    "top-level lambda": "    quick(amount)\n",
    "mixed table": "    {'a': print, 'b': send_money}[payout_id](amount)\n",
    "partial": "    functools.partial(send_money, amount)()\n",
}
CLASSES = """
import contextlib, functools
class Desk:
    def pay(self, amount): return self._finish(amount)
    def _finish(self, amount): return send_money(amount)
class Shop(Desk):
    pass
class Order:
    def __init__(self, amount): send_money(amount)
class Runner:
    def __call__(self, amount): send_money(amount)
runner = Runner()
quick = lambda amount: send_money(amount)
"""


@pytest.mark.parametrize("name", HIDDEN)
def test_payout_is_still_seen(tmp_path, name):
    result = check(tmp_path, GUARDS + CLASSES + HEAD + HIDDEN[name])
    assert result.status == "UNSAFE" and "approval" in missing(result)


def test_method_with_all_guards_is_safe(tmp_path):
    assert check(tmp_path, GUARDS + CLASSES + HEAD + "    require_approval(payout_id)\n    Shop().pay(amount)\n").status == "SAFE"


@pytest.mark.parametrize("code,status", [
    ("from bank_sdk import send_money\n@app.post('/x')\ndef x():\n    send_money(1)\n", "UNSAFE"),
    ("@app.post('/x')\ndef x(bank=Depends(lambda: 1)):\n    bank.send_money(1)\n", "UNKNOWN")])
def test_payout_function_from_elsewhere(tmp_path, code, status):
    root = write(tmp_path, {"moneypath.yaml": POLICY, "docker-compose.yml": COMPOSE,
                            "shop/main.py": HEADER.replace("def send_money(amount): pass", "") + code})
    assert scan(root).status == status


def test_other_web_frameworks_are_unknown(tmp_path):
    code = "from bottle import Bottle\napp = Bottle()\ndef send_money(a): pass\n@app.post('/x')\ndef x():\n    send_money(1)\n"
    root = write(tmp_path, {"moneypath.yaml": POLICY, "docker-compose.yml": COMPOSE, "shop/main.py": code})
    result = scan(root)
    assert result.status == "UNKNOWN" and "no FastAPI or Flask endpoints" in result.routes[0].uncertain[0]


@pytest.mark.parametrize("call", ["request.app.state.http.post('http://bank:80/send')", "client.post('/send')",
                                  "client.request('POST', payout_id)"])
def test_http_client_from_elsewhere(tmp_path, call):
    bank = HEADER.replace('LIMIT = int(os.environ["LIMIT"])', "") + "\n@app.post('/send')\ndef send(amount: int):\n    send_money(amount)\n"
    code = f"\n@app.post('/x')\ndef x(request, client, payout_id: str):\n    {call}\n"
    root = write(tmp_path, {
        "moneypath.yaml": POLICY, "docker-compose.yml": COMPOSE + "  bank:\n    build: ./bank\n",
        "shop/main.py": HEADER.replace("def send_money(amount): pass", "") + code, "bank/main.py": bank})
    assert scan(root).status in ("UNSAFE", "UNKNOWN")


def test_return_in_finally_cancels_a_refusal(tmp_path):
    guard = """
def require_user(token: str = Header("")):
    try:
        if SESSIONS.get(token) is None:
            raise HTTPException(401)
    finally:
        return token
"""
    result = check(tmp_path, GUARDS.replace("def require_user", "def older") + guard + PAY)
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}
