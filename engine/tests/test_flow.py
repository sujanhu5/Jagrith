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


def test_recursion_does_not_hide_a_payout(tmp_path):
    """The first call's numbers must not rule out branches of the later calls."""
    code = """
def again(amount, left):
    return attempt(amount, left - 1) if left else None
def attempt(amount, left):
    if left > 3:
        return again(amount, left)
    send_money(amount)
"""
    result = check(tmp_path, GUARDS + code + HEAD + "    enforce_limit(amount)\n    again(amount, 5)\n")
    assert result.status == "UNSAFE"


@pytest.mark.parametrize("line", [
    "app.dependency_overrides[require_user] = lambda: 'demo'", "app.dependency_overrides = {require_user: print}",
    "app.dependency_overrides.update({require_user: lambda: 1})"])
def test_dependency_override_removes_the_guard(tmp_path, line):
    result = check(tmp_path, GUARDS + PAY + line + "\n")
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}


@pytest.mark.parametrize("line", ["checks.require_approval = lambda p: None",
                                  "setattr(checks, 'require_approval', print)"])
def test_replaced_guard_does_not_count(tmp_path, line):
    split = GUARDS.replace("def require_approval", "def unused")
    code = split + "import checks\n" + line + PAY.replace("    require_approval(", "    checks.require_approval(")
    good = "APPROVALS = {}\nfrom fastapi import HTTPException\n" + GUARDS[GUARDS.index("def require_approval"):]
    result = check(tmp_path / "a", "\n" + code, shop__checks=good)
    assert result.status == "UNSAFE" and missing(result) == {"approval"}
    assert check(tmp_path / "b", "\n" + code.replace(line, ""), shop__checks=good).status == "SAFE"


@pytest.mark.parametrize("change,status", [
    ("    amount = amount * 100\n", "UNSAFE"), ("    amount += 1\n", "UNSAFE"), ("    amount = int(amount)\n", "SAFE")])
def test_amount_changed_after_the_check(tmp_path, change, status):
    body = "    enforce_limit(amount)\n    require_approval(payout_id)\n" + change + "    send_money(amount)\n"
    assert check(tmp_path, GUARDS + HEAD + body).status == status


def test_amount_changed_inside_the_payout_call(tmp_path):
    result = check(tmp_path, GUARDS + PAY.replace("send_money(amount)", "send_money(amount * 100)"))
    assert result.status == "UNKNOWN"


def test_checks_written_as_a_list(tmp_path):
    body = "    for check, value in ((enforce_limit, amount), (require_approval, payout_id)):\n        check(value)\n"
    assert check(tmp_path / "a", GUARDS + HEAD + body + "    send_money(amount)\n").status == "SAFE"
    swapped = body.replace("(enforce_limit, amount)", "(enforce_limit, 1)")
    assert check(tmp_path / "b", GUARDS + HEAD + swapped + "    send_money(amount)\n").status == "UNSAFE"


@pytest.mark.parametrize("order,status", [("before", "SAFE"), ("after", "UNSAFE")])
def test_check_inside_the_payout_function(tmp_path, order, status):
    limit = "    if amount > LIMIT:\n        raise HTTPException(422)\n"
    send = "    print('sending', amount)\n"
    body = limit + send if order == "before" else send + limit
    code = GUARDS + "\ndef send_money(amount):\n" + body + PAY.replace("    enforce_limit(amount)\n", "")
    from helpers import HEADER, POLICY, write
    root = write(tmp_path, {"moneypath.yaml": POLICY, "docker-compose.yml": COMPOSE,
                            "shop/main.py": HEADER.replace("def send_money(amount): pass", "") + code})
    from moneypath.scan import scan
    assert scan(root).status == status
