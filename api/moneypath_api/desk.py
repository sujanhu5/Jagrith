"""The approval desk: where payments from a repaired app get a signed yes, or wait for a person.

It joins three parts. The brake's rules say which payments are unusual. People approve those with
their own PIN, two of them when much money leaves. The answer is signed for one exact request,
works once and for two minutes, and every step goes into the sealed log.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path

from moneypath_check.discover import AMOUNT
from moneypath_permit.audit import AuditLog

from .brake import MAX_PAISE, Brake, rupees

MINUTE = 60_000
TWO_PEOPLE_PAISE = 2_500_000
WAIT_MS, READY_MS, REFUSED_MS = 24 * 60 * MINUTE, 10 * MINUTE, 60 * MINUTE
AGAIN_MS = 10 * MINUTE
TOKEN_SECONDS, CLOCK_SECONDS = 120, 300
WRONG_PINS, LOCK_MS = 5, MINUTE
MAX_BODY = 100_000
WHO = re.compile(r"recipient|payee|beneficiary|receiver|vpa|iban|^to($|_)|destination|destino|account|cuenta", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS services (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, key TEXT NOT NULL,
    unit TEXT NOT NULL CHECK (unit IN ('paise', 'rupees')), mode TEXT NOT NULL CHECK (mode IN ('always', 'unusual')));
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, salt BLOB NOT NULL,
    pin BLOB NOT NULL, wrong INTEGER NOT NULL DEFAULT 0, locked_ms INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS asks (id INTEGER PRIMARY KEY AUTOINCREMENT, service TEXT NOT NULL REFERENCES services(id),
    method TEXT NOT NULL, address TEXT NOT NULL, body BLOB NOT NULL, digest TEXT NOT NULL, amount_paise INTEGER, who TEXT,
    state TEXT NOT NULL CHECK (state IN ('waiting', 'approved', 'rejected', 'sent', 'expired')), needed INTEGER NOT NULL,
    reasons TEXT NOT NULL, brake_id INTEGER, by_rule INTEGER NOT NULL DEFAULT 0, created_ms INTEGER NOT NULL, changed_ms INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS asks_by_digest ON asks (digest, id);
CREATE TABLE IF NOT EXISTS votes (ask INTEGER NOT NULL, person INTEGER NOT NULL, approve INTEGER NOT NULL, PRIMARY KEY (ask, person));
"""


class DeskError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def sign(key: str, method: str, address: str, body: bytes, number: str, expires: str) -> str:
    """The same words, in the same order, as _sign in the moneypath_guards.py that a fix adds."""
    exact = "\n".join([method, address, hashlib.sha256(body).hexdigest(), number, expires])
    return hmac.new(key.encode(), exact.encode(), hashlib.sha256).hexdigest()


def read_body(body: bytes, unit: str) -> tuple[int | None, str | None, dict]:
    """(amount in paise, who gets it, plain fields to show). None when the request does not say it clearly."""
    try:
        data = json.loads(body) if body else {}
    except (ValueError, RecursionError):
        return None, None, {}
    if not isinstance(data, dict):
        return None, None, {}
    plain = {str(k)[:60]: str(v)[:200] for k, v in data.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)}
    amounts = [v for k, v in plain.items() if AMOUNT.search(k)]
    amount = None
    if len(amounts) == 1:
        try:
            number = Decimal(amounts[0]) * (100 if unit == "rupees" else 1)
            if number.is_finite() and number == number.to_integral_value() and 0 < number <= MAX_PAISE:
                amount = int(number)
        except InvalidOperation:
            pass
    people = [v for k, v in plain.items() if WHO.search(k) and not AMOUNT.search(k) and not re.match(r"from|sender|source|.*origen", k, re.I)]
    return amount, people[0].strip() or None if len(people) == 1 else None, plain


class Desk:
    def __init__(self, folder: Path, clock: Callable[[], int] | None = None):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = str(folder / "desk.db")
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        self.brake = Brake(folder / "desk-brake.db", clock=self.clock)
        self.log = AuditLog(str(folder / "desk-log.db"))
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def _note(self, what: str, **more: object) -> None:
        self.log.add({"what": what, **more}, self.clock() // 1000)

    # -- setting it up ----------------------------------------------------
    @staticmethod
    def _hash(pin: str, salt: bytes) -> bytes:
        return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)

    def _check(self, name: str, pin: str) -> sqlite3.Row:
        """The person behind this PIN. Wrong PINs are counted in their own transaction, so they always count."""
        problem = None
        with self._write() as db:
            row = db.execute("SELECT * FROM people WHERE name = ?", (name,)).fetchone()
            if row is None:
                problem = DeskError(403, "This name and PIN do not match")
            elif row["locked_ms"] > self.clock():
                problem = DeskError(429, "Too many wrong PINs. Wait a minute and try again")
            elif not hmac.compare_digest(self._hash(pin, row["salt"]), row["pin"]):
                wrong = row["wrong"] + 1
                locked = self.clock() + LOCK_MS if wrong >= WRONG_PINS else 0
                db.execute("UPDATE people SET wrong = ?, locked_ms = ? WHERE id = ?", (0 if locked else wrong, locked, row["id"]))
                problem = DeskError(403, "This name and PIN do not match")
            else:
                db.execute("UPDATE people SET wrong = 0, locked_ms = 0 WHERE id = ?", (row["id"],))
        if problem:
            raise problem
        return row

    def add_person(self, name: str, pin: str, by: str = "", by_pin: str = "") -> None:
        """The first person sets the desk up. After that, only somebody who is already here can add another."""
        name = " ".join(name.split())
        with self._db() as db:
            anyone = db.execute("SELECT 1 FROM people LIMIT 1").fetchone()
        if anyone:
            self._check(by, by_pin)
        salt = secrets.token_bytes(16)
        hashed = self._hash(pin, salt)
        with self._write() as db:
            if not anyone and db.execute("SELECT 1 FROM people LIMIT 1").fetchone():
                raise DeskError(409, "Somebody else was added first. Ask them to add you")
            try:
                db.execute("INSERT INTO people (name, salt, pin) VALUES (?, ?, ?)", (name, salt, hashed))
            except sqlite3.IntegrityError:
                raise DeskError(409, "There is already a person with this name") from None
        self._note("person added", person=name, by=by or "first setup")

    def add_service(self, name: str, unit: str, mode: str, by: str, by_pin: str) -> dict:
        """Returns the key once. It is never shown again."""
        self._check(by, by_pin)
        service, key, name = secrets.token_hex(4), secrets.token_hex(32), " ".join(name.split())
        with self._write() as db:
            try:
                db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?)", (service, name, key, unit, mode))
            except sqlite3.IntegrityError:
                raise DeskError(409, "There is already an app with this name") from None
        self._note("app connected", app=name, asks="for every payment" if mode == "always" else "for unusual payments", by=by)
        return {"id": service, "name": name, "key": key}

    # -- an app asks ------------------------------------------------------
    def ask(self, raw: bytes, signature: str) -> dict:
        """Called by moneypath_guards.py. The signature proves which app is asking."""
        try:
            sent = json.loads(raw)
            service_id, at, method, address = (sent[k] for k in ("service", "at", "method", "address"))
            body = base64.b64decode(sent["body"], validate=True)
            if not all(isinstance(v, str) for v in (service_id, method, address)) or type(at) is not int:
                raise ValueError
        except (ValueError, KeyError, TypeError, binascii.Error, RecursionError):
            raise DeskError(422, "This question could not be read") from None
        if len(body) > MAX_BODY or len(address) > 2000 or not re.fullmatch(r"[A-Z]{3,10}", method):
            raise DeskError(413, "This payment is too large to show to a person")
        with self._db() as db:
            service = db.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        wanted = hmac.new((service["key"] if service else "").encode(), b"ask\n" + raw, hashlib.sha256).hexdigest()
        if service is None or not hmac.compare_digest(wanted, signature) or abs(self.clock() // 1000 - at) > CLOCK_SECONDS:
            raise DeskError(403, "This app is not connected, or its key is wrong")
        digest = hashlib.sha256("\n".join([service_id, method, address, hashlib.sha256(body).hexdigest()]).encode()).hexdigest()
        amount, who, _ = read_body(body, service["unit"])
        notes: list[dict] = []
        with self._write() as db:
            now = self.clock()
            old = db.execute("SELECT * FROM asks WHERE digest = ? ORDER BY id DESC LIMIT 1", (digest,)).fetchone()
            age = now - old["changed_ms"] if old else 0
            if old and old["state"] == "waiting" and age <= WAIT_MS:
                return self._wait(old["id"])
            if old and old["state"] == "rejected" and age <= REFUSED_MS:
                return {"state": "rejected", "number": old["id"], "message": f"Payment {old['id']} was refused by a person"}
            if old and old["state"] == "approved" and age <= READY_MS:
                db.execute("UPDATE asks SET state = 'sent', changed_ms = ? WHERE id = ?", (now, old["id"]))
                answer = self._yes(service, method, address, body, old["id"])
                notes.append({"what": "approval used", "payment": old["id"]})
            else:
                if old and old["state"] in ("waiting", "approved"):
                    db.execute("UPDATE asks SET state = 'expired', changed_ms = ? WHERE id = ?", (now, old["id"]))
                    notes.append({"what": "expired", "payment": old["id"]})
                judged = self.brake.request(service_id, uuid.uuid4().hex, who, amount, "app") if amount and who else None
                reasons = [r["text"] for r in judged["reasons"]] if judged else []
                if old and old["state"] == "sent" and age <= AGAIN_MS:  # a double click or a retry must not pay twice
                    reasons.insert(0, f"The very same payment went through {max(1, age // 1000)} seconds ago.")
                if amount is None:
                    reasons.append("The request does not say one clear amount.")
                if who is None:
                    reasons.append("The request does not say clearly who gets the money.")
                ordinary = service["mode"] == "unusual" and not reasons
                number = db.execute(
                    "INSERT INTO asks (service, method, address, body, digest, amount_paise, who, state, needed, reasons, brake_id, by_rule, "
                    "created_ms, changed_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (service_id, method, address, body, digest, amount, who, "sent" if ordinary else "waiting",
                     2 if amount is not None and amount >= TWO_PEOPLE_PAISE else 1, json.dumps(reasons),
                     judged["id"] if judged and judged["status"] == "paused" else None, int(ordinary), now, now)).lastrowid
                answer = self._yes(service, method, address, body, number) if ordinary else self._wait(number)
                notes.append({"what": "approved by the rules" if ordinary else "waiting for a person", "payment": number,
                              "app": service["name"], "who": who, "amount": rupees(amount) if amount else None})
        for note in notes:
            self._note(**note)
        return answer

    @staticmethod
    def _wait(number: int) -> dict:
        return {"state": "waiting", "number": number,
                "message": f"Payment {number} is waiting for approval. Send the same request again after it is approved"}

    def _yes(self, service: sqlite3.Row, method: str, address: str, body: bytes, number: int) -> dict:
        fresh, expires = uuid.uuid4().hex, str(int(time.time()) + TOKEN_SECONDS)
        return {"state": "approved", "number": number,
                "approval": f"{fresh}.{expires}.{sign(service['key'], method, address, body, fresh, expires)}"}

    # -- a person decides -------------------------------------------------
    def decide(self, number: int, name: str, pin: str, approve: bool) -> dict:
        person = self._check(name, pin)
        with self._write() as db:
            now = self.clock()
            row = db.execute("SELECT * FROM asks WHERE id = ?", (number,)).fetchone()
            if row is None:
                raise DeskError(404, "There is no such payment")
            if row["state"] != "waiting" or now - row["created_ms"] > WAIT_MS:
                raise DeskError(409, "This payment is no longer waiting")
            if db.execute("SELECT 1 FROM votes WHERE ask = ? AND person = ?", (number, person["id"])).fetchone():
                raise DeskError(409, "You already approved this. A second person has to look at it too")
            db.execute("INSERT INTO votes VALUES (?, ?, ?)", (number, person["id"], int(approve)))
            yes = db.execute("SELECT COUNT(*) FROM votes WHERE ask = ? AND approve = 1", (number,)).fetchone()[0]
            state = "rejected" if not approve else "approved" if yes >= row["needed"] else "waiting"
            if state != "waiting":
                db.execute("UPDATE asks SET state = ?, changed_ms = ? WHERE id = ?", (state, now, number))
        if state != "waiting" and row["brake_id"]:
            self.brake.review(row["brake_id"], person["name"], approve)  # a trusted recipient from now on, or not
        self._note("approved" if approve else "refused", payment=number, by=person["name"])
        return self.one(number)

    # -- showing it -------------------------------------------------------
    def _public(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        service = db.execute("SELECT name, unit FROM services WHERE id = ?", (row["service"],)).fetchone()
        votes = db.execute("SELECT p.name, v.approve FROM votes v JOIN people p ON p.id = v.person WHERE v.ask = ? ORDER BY v.rowid",
                           (row["id"],)).fetchall()
        state = "expired" if row["state"] == "waiting" and self.clock() - row["created_ms"] > WAIT_MS else row["state"]
        return {"id": row["id"], "app": service["name"], "request": f"{row['method']} {row['address']}", "amount_paise": row["amount_paise"],
                "who": row["who"], "fields": read_body(row["body"], service["unit"])[2], "state": state, "needed": row["needed"],
                "reasons": json.loads(row["reasons"]), "by_rule": bool(row["by_rule"]), "created_ms": row["created_ms"],
                "approved_by": [v["name"] for v in votes if v["approve"]], "refused_by": [v["name"] for v in votes if not v["approve"]]}

    def one(self, number: int) -> dict:
        with self._db() as db:
            return self._public(db, db.execute("SELECT * FROM asks WHERE id = ?", (number,)).fetchone())

    def state(self) -> dict:
        with self._db() as db:
            rows = [self._public(db, r) for r in db.execute(
                "SELECT * FROM (SELECT * FROM asks WHERE state = 'waiting' ORDER BY id DESC LIMIT 100) UNION "
                "SELECT * FROM (SELECT * FROM asks ORDER BY id DESC LIMIT 30) ORDER BY id DESC")]
            people = [r["name"] for r in db.execute("SELECT name FROM people ORDER BY id")]
            services = [dict(r) for r in db.execute("SELECT id, name, unit, mode FROM services ORDER BY name")]
        log = self.log.entries()
        return {"people": people, "apps": services, "waiting": [r for r in rows if r["state"] == "waiting"],
                "done": [r for r in rows if r["state"] != "waiting"][:20], "two_people_from_paise": TWO_PEOPLE_PAISE,
                "log": [{**e["event"], "id": e["id"], "at": e["at"], "seal": e["seal"][:12]} for e in log[-15:]][::-1],
                "log_intact": self.log.first_problem() is None}
