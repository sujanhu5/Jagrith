import os

from fastapi import Header, HTTPException

from store import APPROVALS, SESSIONS

MAX_PAISE = int(os.environ["MAX_PAISE"])


def current_user(x_session: str = Header(default="")) -> str:
    user = SESSIONS.get(x_session)
    if user is None:
        raise HTTPException(401)
    return user


def check_amount(amount_paise: int) -> None:
    if amount_paise > MAX_PAISE:
        raise HTTPException(422)


def check_approval(payout_id: str) -> None:
    record = APPROVALS.get(payout_id)
    if record is None or record["state"] != "approved":
        raise HTTPException(403)
