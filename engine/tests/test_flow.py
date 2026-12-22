"""The order of the code matters: a guard counts only on paths where it has already run."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import COMPOSE, GUARDS, PAY, check, missing  # noqa: E402

HEAD = '\n@app.post("/pay")\ndef pay(tasks: BackgroundTasks, payout_id: str, amount: int, user=Depends(require_user)):\n'

UNSAFE_BODIES = {
    "after paying": "    enforce_limit(amount)\n    send_money(amount)\n    require_approval(payout_id)\n",
    "one branch": "    enforce_limit(amount)\n    if amount > 100:\n        require_approval(payout_id)\n    send_money(amount)\n",
    "swallowed": "    enforce_limit(amount)\n    try:\n        require_approval(payout_id)\n    except HTTPException:\n        pass\n    send_money(amount)\n",
    "background": "    enforce_limit(amount)\n    tasks.add_task(send_money, amount)\n    require_approval(payout_id)\n",
    "short circuit": "    enforce_limit(amount)\n    amount == 1 or require_approval(payout_id)\n    send_money(amount)\n",
    "in a loop that may not run": "    enforce_limit(amount)\n    for p in payout_id.split():\n        require_approval(p)\n    send_money(amount)\n",
    "alias": "    enforce_limit(amount)\n    go = send_money\n    go(amount)\n",
}


@pytest.mark.parametrize("name", UNSAFE_BODIES)
def test_guard_does_not_cover_the_payout(tmp_path, name):
    result = check(tmp_path, GUARDS + HEAD + UNSAFE_BODIES[name])
    assert result.status == "UNSAFE" and missing(result) == {"approval"}


SAFE_BODIES = {
    "early return": "    enforce_limit(amount)\n    if amount == 0:\n        return\n    require_approval(payout_id)\n    send_money(amount)\n",
    "both branches": "    enforce_limit(amount)\n    if amount > 9:\n        require_approval(payout_id)\n    else:\n        require_approval(payout_id)\n    send_money(amount)\n",
    "wrapper": "    checks(payout_id, amount)\n    send_money(amount)\n",
    "try that stops": "    enforce_limit(amount)\n    try:\n        require_approval(payout_id)\n    except HTTPException:\n        raise\n    send_money(amount)\n",
}
WRAPPER = "\ndef checks(payout_id, amount):\n    enforce_limit(amount)\n    require_approval(payout_id)\n"


@pytest.mark.parametrize("name", SAFE_BODIES)
def test_guard_covers_the_payout(tmp_path, name):
    assert check(tmp_path, GUARDS + WRAPPER + HEAD + SAFE_BODIES[name]).status == "SAFE"


@pytest.mark.parametrize("value,status", [("true", "SAFE"), ("false", "UNSAFE"), ("${OUTSIDE}", "UNKNOWN")])
def test_setting_that_switches_a_guard(tmp_path, value, status):
    code = PAY.replace("    require_approval(payout_id)\n",
                       '    if os.environ.get("CHECK", "true") == "true":\n        require_approval(payout_id)\n')
    result = check(tmp_path, GUARDS + code, compose=COMPOSE + f'      CHECK: "{value}"\n')
    assert result.status == status
    if status == "UNSAFE":
        assert str(result.routes[0].responsible) == "docker-compose.yml:8"


def test_recursion_ends(tmp_path):
    code = "\ndef a(n):\n    b(n)\ndef b(n):\n    a(n)\n    send_money(n)\n"
    result = check(tmp_path, GUARDS + code + HEAD + "    a(amount)\n")
    assert result.status == "UNSAFE"


def test_dynamic_call_is_unknown_not_safe(tmp_path):
    result = check(tmp_path, GUARDS + HEAD + "    globals()[payout_id](amount)\n")
    assert result.status == "UNKNOWN"


def test_router_dependencies_and_prefix(tmp_path):
    code = GUARDS + """
router = APIRouter(prefix="/v1", dependencies=[Depends(require_user)])
@router.post("/pay")
def pay(payout_id: str, amount: int):
    enforce_limit(amount)
    require_approval(payout_id)
    send_money(amount)
"""
    served = check(tmp_path / "a", code + "app.include_router(router, prefix='/api')\n")
    assert served.status == "SAFE"
    assert "endpoint:shop POST /api/v1/pay" in served.graph.nodes
    without = code.replace(", dependencies=[Depends(require_user)]", "")
    assert missing(check(tmp_path / "b", without + "app.include_router(router)\n")) == {"authentication"}
    unused = check(tmp_path / "c", without)
    assert unused.status == "SAFE" and not unused.protected


def test_unreadable_python_is_unknown(tmp_path):
    assert check(tmp_path, GUARDS + PAY, shop__broken="def (:\n").status == "UNKNOWN"


def test_missing_payout_function_is_unknown(tmp_path):
    result = check(tmp_path, GUARDS.replace("send_money", "x") + "\ndel send_money\n",
                   policy=__import__("helpers").POLICY.replace("send_money", "pay_out"))
    assert result.status == "UNKNOWN" and "pay_out" in result.issues[0][0]
