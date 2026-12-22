"""The permit lab: real signatures, and seven ways to cheat. Everything is made fresh for each try."""
from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from moneypath_permit import Approver, AuditLog, KeyRing, Permit, PermitError, UsedPermits, new_permit, require_permit

ASKED = {"payout_id": "PAY-1042", "recipient": "Asha Traders", "amount_paise": 1_800_000}
LARGE = {"payout_id": "PAY-1043", "recipient": "Meera Logistics", "amount_paise": 4_200_000}


@dataclass(frozen=True)
class Attempt:
    id: str
    title: str
    detail: str
    cheat: bool = True


ATTEMPTS = [
    Attempt("honest", "Send exactly what was approved", "Same payout, same person, same amount.", False),
    Attempt("two-people", "Send a large payout with two approvals", "Large payouts need a second person.", False),
    Attempt("more-money", "Raise the amount after approval", "Approved for Rs 18,000, sent as Rs 48,000."),
    Attempt("other-person", "Change who gets paid", "The approval is real. The recipient is not."),
    Attempt("twice", "Use the same approval twice", "The first payment is fine. Then it is sent again."),
    Attempt("edited", "Edit the permit itself", "Change the amount inside the signed permit."),
    Attempt("fake-key", "Sign it with a stolen name", "A thief signs as Priya, but without Priya's key."),
    Attempt("own-request", "Approve your own request", "Priya asks for the payout and signs it too."),
    Attempt("one-approval", "Send a large payout with one approval", "The second person never saw it."),
]
BY_ID = {a.id: a for a in ATTEMPTS}


def describe() -> dict:
    keys = KeyRing({})
    return {"attempts": [a.__dict__ for a in ATTEMPTS], "two_people_from_paise": keys.two_people_from_paise}


def attempt(attempt_id: str) -> dict:
    priya, kabir = Approver("Priya"), Approver("Kabir")
    asked = dict(LARGE if attempt_id in ("two-people", "one-approval") else ASKED)
    asker = "Priya" if attempt_id == "own-request" else "Ravi"
    permit = new_permit(**asked, requested_by=asker)
    if attempt_id == "fake-key":
        permit = Approver("Priya").sign(permit)
    elif attempt_id == "own-request":
        # A cheat would skip the polite check in Approver.sign, so sign the bytes directly.
        permit = Permit(permit.payload, (("Priya", priya._key.sign(b"moneypath-permit-v1\n" + permit.payload)),))
    else:
        permit = priya.sign(permit)
    if attempt_id == "two-people":
        permit = kabir.sign(permit)
    if attempt_id == "edited":
        changed = json.dumps({**json.loads(permit.payload), "amount_paise": 4_800_000}, sort_keys=True,
                             separators=(",", ":"), ensure_ascii=False).encode()
        permit = Permit(changed, permit.signatures)
    sent = dict(asked)
    if attempt_id in ("more-money", "edited"):
        sent["amount_paise"] = 4_800_000
    if attempt_id == "other-person":
        sent["recipient"] = "Quick Cash Desk"

    with tempfile.TemporaryDirectory(prefix="moneypath-permit-") as folder:
        used, log = UsedPermits(Path(folder) / "used.db"), AuditLog(Path(folder) / "log.db")
        keys = KeyRing({"Priya": priya.public_key, "Kabir": kabir.public_key})
        payments = []
        for _ in range(2 if attempt_id == "twice" else 1):
            try:
                approvers = sorted(require_permit(permit.token(), **sent, keys=keys, used=used))
                payments.append({"paid": True, "code": "paid", "message": f"Signed by {' and '.join(approvers)}"})
            except PermitError as error:
                payments.append({"paid": False, "code": error.code, "message": str(error)})
            log.add({"payout_id": sent["payout_id"], "amount_paise": sent["amount_paise"], **payments[-1]})
        return {
            "id": attempt_id, "cheat": BY_ID[attempt_id].cheat, "approved": {**asked, "requested_by": asker},
            "sent": sent, "token": permit.token(), "signed_by": [name for name, _ in permit.signatures],
            "payments": payments, "log": log.entries(), "log_intact": log.first_problem() is None,
        }
