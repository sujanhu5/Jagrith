"""Ways of writing code that were first met in other people's projects.

Each one hid a payout or a login from MoneyPath. The code here is our own.
"""
import pytest
from helpers import APPROVAL, AMOUNT, COMPOSE, GUARDS, HEADER, PAY, POLICY, check, missing, shop, write

from moneypath.scan import scan

BODY = "    enforce_limit(amount)\n    require_approval(payout_id)\n    send_money(amount)\n"


def test_the_handler_itself_can_be_the_payout(tmp_path):
    code = GUARDS + '\n@app.post("/pay")\ndef pay(payout_id: str, amount: int{}):\n    print(amount)\n'
    policy = POLICY.replace("send_money", "pay")
    bare = check(tmp_path / "a", code.format(""), policy=policy)
    assert bare.status == "UNSAFE" and missing(bare) == {"authentication", "amount_limit", "approval"}
    login = check(tmp_path / "b", code.format(", user=Depends(require_user)"), policy=policy)
    assert login.status == "UNSAFE" and missing(login) == {"amount_limit", "approval"}


def test_named_guard_inside_the_payout_is_unconfirmed(tmp_path):
    root = shop(tmp_path, GUARDS + PAY.replace("    enforce_limit(amount)\n", ""))
    main = root / "shop/main.py"
    main.write_text(main.read_text("utf-8").replace(
        "def send_money(amount): pass", "def send_money(amount):\n    print(amount)\n    enforce_limit(amount)"), "utf-8")
    result = scan(root)
    assert result.status == "UNKNOWN" and result.routes[0].unconfirmed == ("amount_limit",)


@pytest.mark.parametrize("place", ["same file", "other file"])
def test_login_hidden_in_a_type_alias(tmp_path, place):
    alias = "from typing import Annotated\nCurrentUser = Annotated[dict, Depends(require_user)]\n"
    pay = '\n@app.post("/pay")\ndef pay(payout_id: str, amount: int, user: CurrentUser):\n' + BODY
    if place == "same file":
        result = check(tmp_path, GUARDS + alias + pay)
    else:
        from helpers import USER
        login = "from fastapi import Depends, Header, HTTPException\nSESSIONS = {}\n" + USER + alias
        result = check(tmp_path, AMOUNT + APPROVAL + "from login import CurrentUser\n" + pay, shop__login=login)
    assert result.status == "SAFE" and result.protected


def test_a_type_alias_that_is_set_twice_is_not_trusted(tmp_path):
    alias = ("from typing import Annotated\nCurrentUser = Annotated[dict, Depends(dict)]\n"
             "CurrentUser = Annotated[dict, Depends(require_user)]\n")
    pay = '\n@app.post("/pay")\ndef pay(payout_id: str, amount: int, user: CurrentUser):\n' + BODY
    assert check(tmp_path, GUARDS + alias + pay).status != "SAFE"


ROUTER = """
router = APIRouter(prefix="/v1")
@router.post("/pay")
def pay(amount: int):
    send_money(amount)
"""


@pytest.mark.parametrize("table", ["ROUTERS = [router]", "ROUTERS: tuple = (router,)"])
def test_routers_added_in_a_loop(tmp_path, table):
    result = check(tmp_path, ROUTER + table + "\nfor r in ROUTERS:\n    app.include_router(r)\n")
    assert result.status == "UNSAFE" and "endpoint:shop POST /v1/pay" in result.graph.nodes


def test_routers_in_a_list_that_grows_are_unknown(tmp_path):
    code = ROUTER + "ROUTERS = [APIRouter()]\nROUTERS.append(router)\nfor r in ROUTERS:\n    app.include_router(r)\n"
    assert check(tmp_path, code).status == "UNKNOWN"


INJECTED = """
from dishka.integrations.fastapi import FromDishka
class Payer:
    def __init__(self, bank): self.bank = bank
    def pay(self, amount):
        send_money(amount)
    def allowed(self, payout_id):
        require_approval(payout_id)
"""


@pytest.mark.parametrize("kind", ["FromDishka[Payer]", "Payer", "'Payer'", "Payer | None"])
def test_a_payout_behind_an_injected_service_is_found(tmp_path, kind):
    code = GUARDS + INJECTED + f'\n@app.post("/pay")\ndef pay(amount: int, service: {kind}):\n    service.pay(amount)\n'
    result = check(tmp_path, code)
    assert result.status == "UNSAFE" and missing(result) == {"authentication", "amount_limit", "approval"}


def test_a_list_of_services_is_not_a_service(tmp_path):
    code = INJECTED + '\n@app.post("/pay")\ndef pay(amount: int, service: list[Payer]):\n    service.pay(amount)\n'
    assert check(tmp_path, code).status == "UNKNOWN"


@pytest.mark.parametrize("use", ["    service.require_approval(payout_id)\n",
                                 "    if not service.require_approval(payout_id):\n        raise HTTPException(403)\n"])
def test_a_guard_on_an_injected_object_is_only_unconfirmed(tmp_path, use):
    """Another class, one that always says yes, could be handed in."""
    code = GUARDS + """
class Checker:
    def require_approval(self, payout_id):
        record = APPROVALS.get(payout_id)
        if record is None or record["status"] != "approved":
            raise HTTPException(403)
        return True
@app.post("/pay")
def pay(payout_id: str, amount: int, service: Checker, user=Depends(require_user)):
    enforce_limit(amount)
""" + use + "    send_money(amount)\n"
    result = check(tmp_path, code)
    assert result.status == "UNKNOWN" and result.routes[0].unconfirmed == ("approval",)


def test_newer_python_syntax_is_read(tmp_path):
    code = GUARDS + "def quiet[T, **P](f):\n    return f\nclass Box[T]:\n    pass\n" + PAY
    result = check(tmp_path, code)
    assert result.status == "SAFE" and result.protected
    line = next(e.loc.line for e in result.graph.edges if e.dst.startswith("endpoint:") and e.label == "serves")
    source = (tmp_path / "shop/main.py").read_text("utf-8").splitlines()
    assert source[line - 1].startswith("@app.post")  # line numbers are not moved


def test_one_unreadable_terraform_file_does_not_stop_the_scan(tmp_path):
    root = shop(tmp_path, GUARDS + PAY)
    write(root, {"infra/bad.tf": 'output "a" { value = 1; sensitive = true }\n'})
    result = scan(root)
    assert result.status == "UNKNOWN" and "infra/bad.tf" in {loc.file for _, loc in result.issues}


def test_no_way_to_the_money_at_all_is_not_called_safe(tmp_path):
    result = check(tmp_path, GUARDS + '\nTABLE = {}\nTABLE["pay"] = lambda x: send_money(x)\n')
    assert result.status == "UNKNOWN" and "No web address was found" in result.issues[0][0]


GATEWAY = """
services:
  gate:
    build: ./gate
    ports: ["8000:8000"]
  shop:
    build: ./shop
"""


@pytest.mark.parametrize("method,status", [("get", "SAFE"), ("post", "UNSAFE")])
def test_a_gateway_that_passes_on_the_method(tmp_path, method, status):
    """A GET handler forwards GET only, so it cannot reach a POST address."""
    gate = f"""
from fastapi import FastAPI, Request
import httpx
app = FastAPI()
async def proxy(request: Request, path):
    async with httpx.AsyncClient() as client:
        return await client.request(request.method, "http://shop:8000" + path)
@app.{method}("/x/{{item}}")
async def x(request: Request, item: str):
    return await proxy(request, f"/{{item}}")
"""
    code = '\n@app.post("/pay")\ndef pay(amount: int):\n    send_money(amount)\n'
    root = write(tmp_path, {"moneypath.yaml": POLICY, "docker-compose.yml": GATEWAY, "gate/main.py": gate,
                            "shop/main.py": HEADER.replace("def send_money(amount): pass", "")
                            + "def send_money(amount): pass\n" + code})
    assert scan(root).status == status
