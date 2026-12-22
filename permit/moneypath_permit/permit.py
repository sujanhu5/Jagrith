from __future__ import annotations

import base64
import binascii
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# Signed together with the payload so that a signature made for another purpose never counts here.
PURPOSE = b"moneypath-permit-v1\n"
MAX_TOKEN = 8_000
FIELDS = {"v", "payout_id", "recipient", "amount_paise", "requested_by", "expires_at"}


class PermitError(Exception):
    """Refused. `code` is stable for programs, the message is for people."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _pack(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unpack(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def _plain(payload: dict) -> bytes:
    """One payload has exactly one set of bytes."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


@dataclass(frozen=True)
class Permit:
    payload: bytes
    signatures: tuple[tuple[str, bytes], ...] = ()

    def token(self) -> str:
        return ".".join([_pack(self.payload), *(f"{_pack(name.encode())}~{_pack(sig)}" for name, sig in self.signatures)])

    @classmethod
    def read(cls, token: str) -> "Permit":
        try:
            if not token or len(token) > MAX_TOKEN:
                raise ValueError
            first, *rest = token.split(".")
            pairs = []
            for part in rest:
                name, signature = part.split("~")
                pairs.append((_unpack(name).decode(), _unpack(signature)))
            return cls(_unpack(first), tuple(pairs))
        except (ValueError, binascii.Error, UnicodeError, AttributeError):
            raise PermitError("unreadable", "This is not a readable permit") from None


def _whole(amount: object) -> int:
    if type(amount) is not int or amount <= 0:
        raise PermitError("bad_amount", "The amount must be a whole number of paise above zero")
    return amount


def new_permit(*, payout_id: str, recipient: str, amount_paise: int, requested_by: str,
               valid_seconds: int = 900, now: int | None = None) -> Permit:
    """An unsigned request for approval. It is worth nothing until approvers sign it."""
    start = int(time.time()) if now is None else now
    return Permit(_plain({"v": 1, "payout_id": payout_id, "recipient": recipient, "amount_paise": _whole(amount_paise),
                          "requested_by": requested_by, "expires_at": start + valid_seconds}))


class Approver:
    """A person or device that can say yes. The private key never leaves this side."""

    def __init__(self, name: str, private_key: bytes | None = None):
        self.name = name
        self._key = Ed25519PrivateKey.from_private_bytes(private_key) if private_key else Ed25519PrivateKey.generate()

    @property
    def public_key(self) -> bytes:
        return self._key.public_key().public_bytes_raw()

    def sign(self, permit: Permit) -> Permit:
        if json.loads(permit.payload)["requested_by"].casefold() == self.name.casefold():
            raise PermitError("self_approval", "The person who asks for a payout cannot approve it")
        return Permit(permit.payload, (*permit.signatures, (self.name, self._key.sign(PURPOSE + permit.payload))))


@dataclass
class KeyRing:
    """Whose yes counts, and when two people are needed. Public keys only."""

    approvers: dict[str, bytes]
    two_people_from_paise: int = 2_500_000
    _keys: dict[str, Ed25519PublicKey] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._keys = {name: Ed25519PublicKey.from_public_bytes(key) for name, key in self.approvers.items()}

    def needed(self, amount_paise: int) -> int:
        return 2 if amount_paise >= self.two_people_from_paise else 1

    def who_signed(self, permit: Permit) -> set[str]:
        names = set()
        for name, signature in permit.signatures:
            key = self._keys.get(name)
            if key is None:
                raise PermitError("unknown_approver", f"{name} is not an approver")
            try:
                key.verify(signature, PURPOSE + permit.payload)
            except InvalidSignature:
                raise PermitError("bad_signature", "The signature does not match. The permit was changed or forged") from None
            names.add(name)
        return names


class UsedPermits:
    """Remembers used permits. The database refuses a second use, even at the same moment."""

    def __init__(self, path: str):
        self.path = str(path)
        with closing(self._db()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS used (payout_id TEXT PRIMARY KEY, used_at INTEGER NOT NULL)")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30)

    def use(self, payout_id: str, now: int) -> None:
        try:
            with closing(self._db()) as db, db:
                db.execute("INSERT INTO used VALUES (?, ?)", (payout_id, now))
        except sqlite3.IntegrityError:
            raise PermitError("already_used", "This payout was already sent once") from None


def require_permit(token: str, *, payout_id: str, recipient: str, amount_paise: int, keys: KeyRing,
                   used: UsedPermits, now: int | None = None) -> set[str]:
    """Call this directly before money leaves. Returns who approved, or raises PermitError.

    The permit is marked as used here, before the money is sent. If sending then fails, ask for a new
    approval. Paying nobody is safer than paying twice.
    """
    moment = int(time.time()) if now is None else now
    permit = Permit.read(token)
    # Signatures come first: nothing inside an unsigned permit is believed.
    signed_by = keys.who_signed(permit)
    try:
        data = json.loads(permit.payload)
        if not isinstance(data, dict) or set(data) != FIELDS or data["v"] != 1 or _plain(data) != permit.payload:
            raise ValueError
    except ValueError:
        raise PermitError("unreadable", "This is not a readable permit") from None
    if not signed_by:
        raise PermitError("not_approved", "Nobody has approved this payout")
    if moment >= data["expires_at"]:
        raise PermitError("expired", "The approval is too old. Ask for a new one")
    if data["payout_id"] != payout_id:
        raise PermitError("other_payout", "This approval is for a different payout")
    if data["recipient"] != recipient:
        raise PermitError("other_recipient", f"Approved for {data['recipient']}, not {recipient}")
    if data["amount_paise"] != _whole(amount_paise):
        raise PermitError("other_amount", "The amount is not the one that was approved")
    if data["requested_by"].casefold() in {name.casefold() for name in signed_by}:
        raise PermitError("self_approval", "The person who asks for a payout cannot approve it")
    if len(signed_by) < keys.needed(amount_paise):
        raise PermitError("need_two", "A payout this large needs two different approvers")
    used.use(payout_id, moment)
    return signed_by
