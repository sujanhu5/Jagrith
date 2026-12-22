import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from moneypath_permit import Approver, AuditLog, KeyRing, Permit, PermitError, UsedPermits, new_permit, require_permit
from moneypath_permit.permit import _pack, _plain

NOW = 1_000_000
ASK = {"payout_id": "p-1", "recipient": "Asha Traders", "amount_paise": 500_000}
MEERA, KIRAN, THIEF = Approver("Meera"), Approver("Kiran"), Approver("Meera")


@pytest.fixture
def pay(tmp_path):
    keys, used = KeyRing({"Meera": MEERA.public_key, "Kiran": KIRAN.public_key}), UsedPermits(tmp_path / "used.db")

    def run(token, now=NOW, **changes):
        return require_permit(token, **{**ASK, **changes}, keys=keys, used=used, now=now)
    return run


def permit(*signers, by="Ravi", **changes):
    p = new_permit(**{**ASK, **changes}, requested_by=by, now=NOW)
    for s in signers:
        p = s.sign(p)
    return p.token()


def refused(code, work, *args, **kw):
    with pytest.raises(PermitError) as error:
        work(*args, **kw)
    assert error.value.code == code


def test_the_approved_payout_goes_out_once(pay):
    token = permit(MEERA)
    assert pay(token) == {"Meera"}
    refused("already_used", pay, token)
    refused("already_used", pay, permit(KIRAN))


@pytest.mark.parametrize("code,changes", [
    ("other_amount", {"amount_paise": 500_001}), ("other_recipient", {"recipient": "Thief"}),
    ("other_payout", {"payout_id": "p-2"}), ("bad_amount", {"amount_paise": 500_000.0}), ("bad_amount", {"amount_paise": True}),
    ("expired", {"now": NOW + 900})])
def test_any_difference_is_refused_and_does_not_use_up_the_permit(pay, code, changes):
    token = permit(MEERA)
    refused(code, pay, token, **changes)
    assert pay(token)


def test_changed_or_forged_permits(pay):
    good = Permit.read(permit(MEERA))
    richer = _plain({**json.loads(good.payload), "amount_paise": 9_000_000})
    refused("bad_signature", pay, Permit(richer, good.signatures).token(), amount_paise=9_000_000)
    refused("bad_signature", pay, permit(THIEF))
    refused("unknown_approver", pay, permit(Approver("Stranger")))
    refused("not_approved", pay, permit())
    assert pay(good.token())


@pytest.mark.parametrize("token", ["", "x", "a.b", "a.b~c~d", "🙂", _pack(b"[]"), _pack(b"{}") + ".", "A" * 9000])
def test_nonsense(pay, token):
    with pytest.raises(PermitError):
        pay(token)


def test_same_meaning_in_other_bytes_is_refused(pay):
    data = json.loads(Permit.read(permit()).payload)
    loose = MEERA.sign(Permit(json.dumps(data).encode()))
    refused("unreadable", pay, loose.token())


def test_nobody_approves_their_own_payout(pay):
    refused("self_approval", permit, MEERA, by="meera")
    raw = new_permit(**ASK, requested_by="meera", now=NOW)
    renamed = Permit(raw.payload, (("Meera", MEERA._key.sign(b"moneypath-permit-v1\n" + raw.payload)),))
    refused("self_approval", pay, renamed.token())


def test_large_payouts_need_two_different_people(pay):
    big = {"amount_paise": 2_500_000}
    refused("need_two", pay, permit(MEERA, **big), **big)
    refused("need_two", pay, permit(MEERA, MEERA, **big), **big)
    assert pay(permit(MEERA, KIRAN, **big), **big) == {"Meera", "Kiran"}


def test_signature_for_another_purpose_does_not_count(pay):
    raw = new_permit(**ASK, requested_by="Ravi", now=NOW)
    refused("bad_signature", pay, Permit(raw.payload, (("Meera", MEERA._key.sign(raw.payload)),)).token())


def test_many_uses_at_the_same_moment(pay):
    token = permit(MEERA)

    def attempt(_):
        try:
            return bool(pay(token))
        except PermitError as error:
            return error.code
    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(attempt, range(24)))
    assert results.count(True) == 1 and results.count("already_used") == 23


def test_audit_log_notices_changes(tmp_path):
    log = AuditLog(tmp_path / "a.db")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: log.add({"paid": i}, now=i), range(20)))
    last = log.entries()[-1]["seal"]
    assert log.first_problem(last) is None
    with sqlite3.connect(log.path) as db:
        db.execute("DELETE FROM log WHERE id = 20")
    assert log.first_problem() is None and log.first_problem(last) == 20
    with sqlite3.connect(log.path) as db:
        db.execute("UPDATE log SET event = '{}' WHERE id = 5")
    assert log.first_problem() == 5
