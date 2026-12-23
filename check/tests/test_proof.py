"""The tests that MoneyPath writes, run for real on our own toy projects, before and after a fix."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # the shared toy projects live beside this file

from moneypath_check.workspace import Checks
from test_check import BANK, COMPOSE, GATE, SHOP, make

BIG = {
    "app/__init__.py": "", "app/main.py": "from fastapi import FastAPI\nfrom app.routes import router\napp = FastAPI()\napp.include_router(router, prefix='/v1')\n",
    "app/db.py": '''import os
URL = os.environ["DATABASE_URL"]
class Session:
    def __init__(self):
        if URL.startswith("postgres"): raise ConnectionError("no database")
async def get_session():
    yield Session()
''',
    "app/auth.py": '''from typing import Annotated
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.db import get_session
bearer = HTTPBearer(auto_error=False)
class User: pass
async def get_current_user(given: HTTPAuthorizationCredentials | None = Depends(bearer), session=Depends(get_session)) -> User:
    if given is None: raise HTTPException(401)
    user = await session.find(User, given.credentials)
    if user is None: raise HTTPException(401)
    return user
CurrentUser = Annotated[User, Depends(get_current_user)]
''',
    "app/service.py": '''class Bank:
    def __init__(self, session): self.session = session
    async def send_money(self, sender, to, amount):
        open("money-moved", "w").close()
        sender.balance -= amount
def payout_all(account, amount: int):
    open("money-moved", "w").close()
    account.balance -= amount
''',
    "app/routes.py": '''import uuid
from decimal import Decimal
from enum import Enum
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from app.auth import CurrentUser
from app.db import get_session
from app.service import Bank, payout_all as pay
router = APIRouter(prefix="/bank")
class Kind(str, Enum): fast = "fast"
class Move(BaseModel):
    to: uuid.UUID
    kind: Kind
    amount: Decimal = Field(gt=0)
    note: str = Field(min_length=3, max_length=50)
class Order(BaseModel): order: int
@router.post("/{bank_id}/send")
async def send(bank_id: uuid.UUID, body: Move, user: CurrentUser, session=Depends(get_session), key: str = Header()):
    if await session.get(bank_id) is None: raise HTTPException(404)
    try: await Bank(session).send_money(user, body.to, body.amount)
    except Exception as error: raise HTTPException(500, str(error))
@router.post("/sweep")
def sweep(amount: int, session=Depends(get_session)): pay(session.one(), amount)
@router.post("/strange")
def strange(body: Order):
    if body.order != 4242: raise HTTPException(404)
    pay(None, 3)
'''}


def run(folder: Path) -> dict[str, str]:
    """{test: outcome} from a separate Python, as a person would run it."""
    done = subprocess.run([sys.executable, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider", "tests/test_moneypath.py"],
                          cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=60)
    found = dict(re.findall(r"::test_(\S+?\[.*?\]) (PASSED|FAILED|SKIPPED|ERROR)", done.stdout))
    assert found, done.stdout + done.stderr
    return found


def both(tmp_path: Path, files: dict[str, str], *folders: str) -> tuple[list[dict], list[dict]]:
    source, checks = make(tmp_path / "p", files), Checks(tmp_path / "w")
    check = checks.from_folder(str(source))
    assert sorted(check.proof) == sorted(f"{f}/tests/test_moneypath.py".lstrip("/") for f in folders)
    make(source, check.proof)
    before = [run(source / f) for f in folders]
    checks.repair(check)
    checks.apply(check)  # the tests are already there, as they would be for a person
    return before, [run(source / f) for f in folders]


def test_every_hole_fails_before_and_passes_after(tmp_path):
    (before,), (after,) = both(tmp_path, {"main.py": SHOP}, "")
    assert set(before) == {f"money_does_not_move_{w}[POST /transfer]" for w in ("without_a_login", "above_the_limit", "without_an_approval")}
    assert set(before.values()) == {"FAILED"} and after == dict.fromkeys(before, "PASSED")


def test_databases_classes_async_and_renamed_imports(tmp_path):
    """/send takes the amount in the body and /sweep in the address. One shared limit once broke the second."""
    (before,), (after,) = both(tmp_path, BIG, "")
    known = {k: v for k, v in before.items() if "strange" not in k}
    assert len(known) == 5 and set(known.values()) == {"FAILED"}
    assert {after[k] for k in known} == {"PASSED"}
    # nobody can guess the one order number that works, and the test says so instead of passing
    assert {v for k, v in {**before, **after}.items() if "strange" in k} == {"SKIPPED"}
    assert not list(tmp_path.rglob("money-moved"))


def test_services_that_call_each_other(tmp_path):
    before, after = both(tmp_path, {"gate/main.py": GATE, "bank/main.py": BANK, "docker-compose.yml": COMPOSE}, "bank", "gate")
    assert before[0] == {"money_does_not_move_above_the_limit[POST /move]": "FAILED",
                         "a_service_that_only_others_call_is_not_public[docker-compose.yml-bank]": "FAILED"}
    assert set(before[1].values()) == {"FAILED"}
    assert {v for part in after for v in part.values()} == {"PASSED"}


@pytest.mark.parametrize("code,word", [("import nothing_like_this\n" + SHOP, "cannot be imported"),
                                       (SHOP.replace('"/transfer", ', '"/transfer", include_in_schema=False, '), "own list of addresses")])
def test_when_it_cannot_tell_it_never_passes(tmp_path, code, word):
    source, checks = make(tmp_path / "p", {"main.py": code}), Checks(tmp_path / "w")
    make(source, checks.from_folder(str(source)).proof)
    assert set(run(source).values()) == {"SKIPPED"}
    assert word in subprocess.run([sys.executable, "-m", "pytest", "-rs", "tests/test_moneypath.py"], cwd=source, capture_output=True, text=True).stdout


def test_names_from_a_project_cannot_become_code(tmp_path):
    evil = SHOP.replace('"/transfer", ', "'/x\"]}); open(\"owned\", \"w\") #', ")
    source, checks = make(tmp_path / "p", {"main.py": evil}), Checks(tmp_path / "w")
    make(source, checks.from_folder(str(source)).proof)
    run(source)
    assert not list(tmp_path.rglob("owned"))


def test_a_file_that_somebody_else_wrote_is_kept(tmp_path):
    source, checks = make(tmp_path / "p", {"main.py": SHOP, "tests/test_moneypath.py": "# mine\n"}), Checks(tmp_path / "w")
    assert checks.from_folder(str(source)).proof == {}


def test_made_up_settings_lead_nowhere_and_change_nothing_else(tmp_path):
    code = '''import os
from pydantic_settings import BaseSettings
class Settings(BaseSettings):
    database_url: str = "postgresql://real"
    enable_refunds: bool = True
    token_minutes: int = 15
    app_name: str
A = os.getenv("DB_HOST", "db.internal"); B = os.environ["STRIPE_SECRET_KEY"]; C = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120")); D = os.environ["PAGE_SIZE"]
'''
    check = Checks(tmp_path / "w").from_folder(str(make(tmp_path / "p", {"main.py": SHOP, "config.py": code})))
    space: dict = {}
    text = next(iter(check.proof.values()))
    exec(text[text.index("SETTINGS = "):text.index("APPS = ")], space)
    assert space["SETTINGS"] == {"DB_HOST": "127.0.0.1", "PAGE_SIZE": "30", "STRIPE_SECRET_KEY": "test-only-" * 4, "app_name": "test",
                                 "database_url": "postgresql://test:test@127.0.0.1:1/test"}


def test_two_apps_in_one_folder(tmp_path):
    files = {"cmd/old/main.py": "from fastapi import FastAPI\napp = FastAPI()\n", "bank.py": "class A: balance = 1\ndef pay_out(amount): A.balance -= amount\n",
             "cmd/new/main.py": "from fastapi import FastAPI\nfrom bank import pay_out\napp = FastAPI()\n@app.post('/pay')\ndef pay(amount: int): pay_out(amount)\n",
             "docker-compose.yml": "services:\n  api:\n    build: .\n    ports: ['80:80']\n"}
    check = Checks(tmp_path / "w").from_folder(str(make(tmp_path / "p", files)))
    assert [d["address"] for d in check.doors] == ["POST /pay"]
