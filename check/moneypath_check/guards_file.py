"""Writes moneypath_guards.py, the checks that a fix adds to somebody's project.

They are closed until set up: without a key in the environment, every payment is refused.
"""
from __future__ import annotations

FILE = "moneypath_guards.py"
LOGIN, LIMIT, APPROVAL = "moneypath_login", "moneypath_amount_limit", "moneypath_approval"

HEAD = '''"""Payment checks added by MoneyPath.

They refuse every payment until these are set in the environment (32 characters or more):
{settings}
{approve}"""
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import time
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool


def _key(name: str) -> bytes:
    value = os.environ.get(name, "")
    if len(value) < 32:
        raise HTTPException(503, f"{{name}} is not set, so this payment is refused")
    return value.encode()
'''

LOGIN_CODE = '''

def moneypath_login(request: Request) -> None:
    """Refuses callers who do not send: Authorization: Bearer <MONEYPATH_LOGIN_TOKEN>"""
    given = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if not hmac.compare_digest(given.encode(), _key("MONEYPATH_LOGIN_TOKEN")):
        raise HTTPException(401, "Log in before moving money")
'''

LIMIT_HELPERS = '''

LARGEST_AMOUNT = {limit}  # in the same units as the amounts this project receives


def _number(value: object) -> Decimal:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise HTTPException(422, "The amount is missing or is not a number") from None
    if isinstance(value, bool) or not number.is_finite() or number <= 0:
        raise HTTPException(422, "The amount must be above zero")
    return number


async def _body(request: Request) -> dict:
    try:
        data = json.loads(await request.body())
    except ValueError:
        raise HTTPException(422, "The request body is not JSON") from None
    if not isinstance(data, dict):
        raise HTTPException(422, "The request body must be an object")
    return data
'''

LIMIT_CODE = '''

async def {name}(request: Request) -> None:
    """Refuses more than LARGEST_AMOUNT. Reads {where}."""
    amount = _number({source})
    if amount > LARGEST_AMOUNT:
        raise HTTPException(422, "The amount is above the limit")
'''

APPROVAL_CODE = '''

def _sign(method: str, address: str, body: bytes, number: str, expires: str) -> str:
    exact = "\\n".join([method, address, hashlib.sha256(body).hexdigest(), number, expires])
    return hmac.new(_key("MONEYPATH_APPROVAL_KEY"), exact.encode(), hashlib.sha256).hexdigest()


def _use_once(number: str) -> None:
    """An approval works one time. The database refuses the same number twice, even at the same moment."""
    store = sqlite3.connect(os.environ.get("MONEYPATH_APPROVAL_DB", "moneypath_approvals.db"), timeout=10)
    try:
        with store:
            store.execute("CREATE TABLE IF NOT EXISTS used (number TEXT PRIMARY KEY)")
            store.execute("INSERT INTO used VALUES (?)", (number,))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This approval was already used") from None
    finally:
        store.close()


def _post(url: str, data: bytes, headers: dict) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=10) as reply:
        return json.loads(reply.read(100_000))


def _ask_desk(method: str, address: str, body: bytes) -> str:
    """Ask the MoneyPath approval desk. Ordinary payments get a signed yes at once, others wait for a person."""
    asked = json.dumps({"service": os.environ.get("MONEYPATH_DESK_APP", ""), "at": int(time.time()), "method": method,
                        "address": address, "body": base64.b64encode(body).decode()}).encode()
    proof = hmac.new(_key("MONEYPATH_APPROVAL_KEY"), b"ask\\n" + asked, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "X-Signature": proof}
    desk = os.environ.get("MONEYPATH_DESK", "")
    try:
        if os.environ.get("MONEYPATH_DESK_HTTPS") == "1":
            answer = _post(f"https://{desk}/api/desk/ask", asked, headers)
        else:
            answer = _post(f"http://{desk}/api/desk/ask", asked, headers)
    except (OSError, ValueError):
        raise HTTPException(503, "The approval desk did not answer, so this payment is refused") from None
    if not answer.get("approval"):
        raise HTTPException(403, answer.get("message", "This payment has not been approved"))
    return str(answer["approval"])


async def moneypath_approval(request: Request) -> None:
    """Refuses unless there is an approval signed for exactly this address and body, recent and unused."""
    given = request.headers.get("X-Approval", "")
    address = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if not given and os.environ.get("MONEYPATH_DESK"):
        given = await run_in_threadpool(_ask_desk, request.method, address, await request.body())
    if given.count(".") != 2:
        raise HTTPException(403, "This payment has not been approved")
    number, expires, signature = given.split(".")
    wanted = _sign(request.method, address, await request.body(), number, expires)
    if not hmac.compare_digest(signature.encode(), wanted.encode()):
        raise HTTPException(403, "This approval is not for this payment")
    if not expires.isdigit() or int(expires) < time.time():
        raise HTTPException(403, "This approval has expired")
    _use_once(number)


if __name__ == "__main__":  # the approver runs this, on a computer that holds the key
    if len(sys.argv) not in (3, 4):
        raise SystemExit("Use: python moneypath_guards.py METHOD /address [body.json]")
    content = b""
    if len(sys.argv) == 4:
        with open(sys.argv[3], "rb") as file:
            content = file.read()
    fresh, until = uuid.uuid4().hex, str(int(time.time()) + 600)
    print(f"X-Approval: {fresh}.{until}.{_sign(sys.argv[1].upper(), sys.argv[2], content, fresh, until)}")
'''


def write(login: bool, approval: bool, limits: dict[str, tuple[str, str]], largest: int) -> str:
    """limits: {function name: (expression that reads the amount, the same in words)}"""
    settings = []
    if login:
        settings.append("  MONEYPATH_LOGIN_TOKEN   what callers must send to log in")
    if approval:
        settings.append("  MONEYPATH_APPROVAL_KEY  known only to this service and to the approver")
    how = ("\nBest: connect it to the approval desk in MoneyPath, which gives you these values. Then nothing else changes:\n"
           "  MONEYPATH_DESK=127.0.0.1:8787, MONEYPATH_DESK_APP=..., MONEYPATH_APPROVAL_KEY=...\n"
           "\nWithout the desk, the approver signs one exact request, for ten minutes and one use:\n"
           "  python moneypath_guards.py POST /address body.json\n") if approval else ""
    out = HEAD.format(settings="\n".join(settings) or "  nothing: only the amount limit is used", approve=how)
    if login:
        out += LOGIN_CODE
    if limits:
        out += LIMIT_HELPERS.format(limit=largest)
        for name, (source, where) in sorted(limits.items()):
            out += LIMIT_CODE.format(name=name, source=source, where=where)
    if approval:
        out += APPROVAL_CODE
    if not approval:  # keep the imports to what is used
        for line in ("import base64\n", "import hashlib\n", "import sqlite3\n", "import sys\n", "import time\n",
                     "import urllib.request\n", "import uuid\n", "from starlette.concurrency import run_in_threadpool\n"):
            out = out.replace(line, "", 1)
    if not approval and not login:
        for line in ("import hmac\n", "import os\n"):
            out = out.replace(line, "", 1)
        start, end = out.index("\n\ndef _key"), out.index("return value.encode()\n") + len("return value.encode()\n")
        out = out[:start] + out[end:]
    if not limits:
        out = (out if approval else out.replace("import json\n", "", 1)).replace("from decimal import Decimal, InvalidOperation\n", "", 1)
    return out
