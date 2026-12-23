"""Guards are believed only when the code proves them."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import AMOUNT, APPROVAL, GUARDS, PAY, USER, check, missing  # noqa: E402


def test_all_guards_confirmed(tmp_path):
    result = check(tmp_path, GUARDS + PAY)
    assert result.status == "SAFE" and len(result.protected) == 1


BAD_AUTH = {
    "does nothing": "def require_user(): return True",
    "only checks presence": """
def require_user(token: str = Header("")):
    if not token:
        raise HTTPException(401)
""",
    "debug way out": """
def require_user(token: str = Header(""), debug: str = Header("")):
    if debug == "1":
        return "debug"
    if SESSIONS.get(token) is None:
        raise HTTPException(401)
""",
    "swallowed": """
def require_user(token: str = Header("")):
    try:
        if SESSIONS.get(token) is None:
            raise HTTPException(401)
    except Exception:
        pass
""",
    "inverted": """
def require_user(token: str = Header("")):
    if SESSIONS.get(token) is not None:
        raise HTTPException(401)
""",
    "only logs": """
def require_user(token: str = Header("")):
    if SESSIONS.get(token) is None:
        print("no login")
""",
    "and instead of or": """
def require_user(token: str = Header(""), vip: bool = False):
    if SESSIONS.get(token) is None and not vip:
        raise HTTPException(401)
""",
    "fake helper": """
def valid(token): return True
def require_user(token: str = Header("")):
    if not valid(token):
        raise HTTPException(401)
""",
    "shape check only": """
def require_user(token: str = Header("")):
    if not token.startswith("Bearer "):
        raise HTTPException(401)
""",
}


@pytest.mark.parametrize("name", BAD_AUTH)
def test_false_authentication_claims(tmp_path, name):
    result = check(tmp_path, BAD_AUTH[name] + AMOUNT + APPROVAL + PAY)
    assert result.status == "UNSAFE" and missing(result) == {"authentication"}


GOOD_AUTH = {
    "accept then raise": """
def require_user(token: str = Header("")):
    if token in SESSIONS:
        return token
    raise HTTPException(401)
""",
    "constant time": """
SECRET = os.environ["SECRET"]
def require_user(token: str = Header("")):
    if not hmac.compare_digest(token, SECRET):
        raise HTTPException(401)
""",
    "helper": """
def find(token): return SESSIONS.get(token)
def require_user(token: str = Header("")):
    user = find(token)
    if not user:
        raise HTTPException(401)
    return user
""",
    "sub dependency": """
def base(token: str = Header("")):
    if token not in SESSIONS:
        raise HTTPException(401)
    return token
def require_user(user=Depends(base)):
    return user
""",
}


@pytest.mark.parametrize("name", GOOD_AUTH)
def test_real_authentication_styles(tmp_path, name):
    assert check(tmp_path, GOOD_AUTH[name] + AMOUNT + APPROVAL + PAY).status == "SAFE"


BAD_APPROVAL = {
    "caller says so": """
def require_approval(approved):
    if not approved:
        raise HTTPException(403)
""",
    "only refuses rejected": """
def require_approval(payout_id):
    if APPROVALS.get(payout_id)["status"] == "rejected":
        raise HTTPException(403)
""",
    "accepts pending": """
def require_approval(payout_id):
    if APPROVALS.get(payout_id)["status"] != "pending":
        raise HTTPException(403)
""",
}


@pytest.mark.parametrize("name", BAD_APPROVAL)
def test_false_approval_claims(tmp_path, name):
    result = check(tmp_path, USER + AMOUNT + BAD_APPROVAL[name] + PAY)
    assert result.status == "UNSAFE" and missing(result) == {"approval"}


def test_approval_that_only_checks_existence_is_unknown(tmp_path):
    code = """
def require_approval(payout_id):
    if payout_id not in APPROVALS and APPROVALS.get(payout_id) is None:
        raise HTTPException(403)
    if APPROVALS.get(payout_id) is None:
        raise HTTPException(403)
"""
    result = check(tmp_path, USER + AMOUNT + code + PAY)
    assert result.status == "UNKNOWN" and missing(result) == {"approval"}


def test_guard_from_a_library_is_unknown(tmp_path):
    result = check(tmp_path, "from company_auth import require_user\n" + AMOUNT + APPROVAL + PAY)
    assert result.status == "UNKNOWN"
    assert result.routes[0].unconfirmed == ("authentication",)


def test_boolean_guard_must_be_used(tmp_path):
    guard = """
def require_approval(payout_id):
    return APPROVALS.get(payout_id) == "approved"
"""
    ignored = check(tmp_path / "a", USER + AMOUNT + guard + PAY)
    assert ignored.status == "UNSAFE"
    used = PAY.replace("    require_approval(payout_id)\n",
                       "    if not require_approval(payout_id):\n        raise HTTPException(403)\n")
    assert check(tmp_path / "b", USER + AMOUNT + guard + used).status == "SAFE"


@pytest.mark.parametrize("limit,status", [("5000000", "SAFE"), ("5000001", "UNSAFE"), ("${OUTSIDE}", "UNKNOWN")])
def test_limit_value_comes_from_the_settings(tmp_path, limit, status):
    from helpers import COMPOSE
    result = check(tmp_path, GUARDS + PAY, compose=COMPOSE.replace('"5000000"', f'"{limit}"'))
    assert result.status == status
    if status != "SAFE":
        assert result.routes[0].responsible.file == "docker-compose.yml"


@pytest.mark.parametrize("body", [
    "    if amount < LIMIT:\n        raise HTTPException(422)",
    "    if amount > LIMIT:\n        print('big')",
    "    if amount > LIMIT and amount != 7:\n        raise HTTPException(422)",
])
def test_limits_that_do_not_limit(tmp_path, body):
    result = check(tmp_path, USER + APPROVAL + "def enforce_limit(amount):\n" + body + "\n" + PAY)
    assert result.status == "UNSAFE" and missing(result) == {"amount_limit"}


def test_inline_limit_counts(tmp_path):
    pay = PAY.replace("    enforce_limit(amount)\n", "    if not 0 < amount <= LIMIT:\n        raise HTTPException(422)\n")
    assert check(tmp_path, USER + APPROVAL + pay).status == "SAFE"


def test_guard_called_with_a_fixed_value_does_not_count(tmp_path):
    result = check(tmp_path, GUARDS + PAY.replace("enforce_limit(amount)", "enforce_limit(1)"))
    assert result.status == "UNSAFE" and missing(result) == {"amount_limit"}


def test_renamed_import_does_not_fool_the_check(tmp_path):
    result = check(tmp_path, USER + AMOUNT + "from other import allow as require_approval\n" + PAY,
                   shop__other="def allow(payout_id): return None\n")
    assert result.status == "UNSAFE" and missing(result) == {"approval"}


def test_async_guard_without_await_never_runs(tmp_path):
    guard = APPROVAL.replace("def require_approval", "async def require_approval")
    assert check(tmp_path / "a", USER + AMOUNT + guard + PAY).status == "UNSAFE"
    awaited = PAY.replace("def pay", "async def pay").replace("    require_approval(", "    await require_approval(")
    assert check(tmp_path / "b", USER + AMOUNT + guard + awaited).status == "SAFE"


def test_a_check_that_returns_itself_ends(tmp_path):
    """Found in a real project: the engine followed `return check(...)` for ever."""
    code = USER + AMOUNT + """
def is_approved(payout_id, tries=3):
    if tries == 0:
        return APPROVALS.get(payout_id) == "approved"
    return is_approved(payout_id, tries - 1)
def require_approval(payout_id):
    if not is_approved(payout_id):
        raise HTTPException(403)
""" + PAY
    assert check(tmp_path, code).status == "UNKNOWN"
