"""Payout brake: slows down a thief who has a stolen login and uses the approved route.

Rules are fixed numbers, not AI. The answer is `allow` or `pause`. A paused payout waits for a
person. Every decision happens inside one SQLite write transaction, so requests that arrive at
the same moment are judged one after another and cannot slip past the totals together.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

MINUTE_MS, DAY_MS = 60_000, 86_400_000
MAX_PAISE = 10**12  # sanity bound, far above anything the demo needs


@dataclass(frozen=True)
class Rules:
    large_amount_paise: int = 2_500_000
    new_recipient_paise: int = 500_000
    speed_count: int = 5
    speed_window_ms: int = MINUTE_MS
    total_paise: int = 10_000_000
    total_window_ms: int = DAY_MS


class BrakeError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def rupees(paise: int) -> str:
    from moneypath.guards import rupees as text
    return text(paise)


SCHEMA = """
CREATE TABLE IF NOT EXISTS payouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    recipient TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise > 0),
    requested_by TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('allow', 'pause')),
    status TEXT NOT NULL CHECK (status IN ('allowed', 'paused', 'approved', 'rejected')),
    reasons TEXT NOT NULL,
    created_ms INTEGER NOT NULL,
    reviewed_by TEXT,
    reviewed_ms INTEGER,
    is_history INTEGER NOT NULL DEFAULT 0,
    UNIQUE (account, idempotency_key)
);
CREATE INDEX IF NOT EXISTS payouts_by_time ON payouts (account, created_ms);
"""


class Brake:
    def __init__(self, path: str | Path, rules: Rules = Rules(), clock: Callable[[], int] | None = None):
        self.path, self.rules = str(path), rules
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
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
        """One writer at a time: BEGIN IMMEDIATE takes the lock before anything is read."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @staticmethod
    def _public(row: sqlite3.Row, replayed: bool = False) -> dict:
        return {
            "id": row["id"], "account": row["account"], "recipient": row["recipient"],
            "amount_paise": row["amount_paise"], "requested_by": row["requested_by"], "decision": row["decision"],
            "status": row["status"], "reasons": json.loads(row["reasons"]), "created_ms": row["created_ms"],
            "reviewed_by": row["reviewed_by"], "is_history": bool(row["is_history"]), "replayed": replayed,
        }

    def _reasons(self, db: sqlite3.Connection, account: str, recipient: str, amount: int, now: int) -> list[dict]:
        rules, reasons = self.rules, []
        if amount >= rules.large_amount_paise:
            reasons.append(("large_amount", f"{rupees(amount)} is at or above the large payout line of "
                                            f"{rupees(rules.large_amount_paise)}."))
        known = db.execute(
            "SELECT 1 FROM payouts WHERE account = ? AND recipient = ? AND status IN ('allowed', 'approved') "
            "AND (is_history = 1 OR status = 'approved' OR amount_paise >= ?) LIMIT 1",
            (account, recipient, rules.new_recipient_paise)).fetchone()
        if not known and amount >= rules.new_recipient_paise:
            reasons.append(("new_recipient", f"{recipient} has no trusted payout history here, and "
                                             f"{rupees(amount)} is at or above {rupees(rules.new_recipient_paise)}."))
        recent = db.execute("SELECT COUNT(*) FROM payouts WHERE account = ? AND created_ms > ?",
                            (account, now - rules.speed_window_ms)).fetchone()[0]
        if recent + 1 > rules.speed_count:
            reasons.append(("sudden_speed", f"This is request {recent + 1} within {rules.speed_window_ms // 1000} "
                                            f"seconds. The usual most is {rules.speed_count}."))
        total = db.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) FROM payouts WHERE account = ? AND created_ms > ? "
            "AND status IN ('allowed', 'approved')", (account, now - rules.total_window_ms)).fetchone()[0]
        if total + amount > rules.total_paise:
            reasons.append(("unusual_total", f"This would bring the last {rules.total_window_ms // 3_600_000} hours to "
                                             f"{rupees(total + amount)}, above {rupees(rules.total_paise)}."))
        return [{"rule": rule, "text": text} for rule, text in reasons]

    def request(self, account: str, key: str, recipient: str, amount_paise: int, requested_by: str) -> dict:
        if type(amount_paise) is not int or not 0 < amount_paise <= MAX_PAISE:
            raise BrakeError(422, "amount_paise must be a whole number of paise above zero")
        recipient = " ".join(recipient.split())
        body = json.dumps([recipient, amount_paise, requested_by], ensure_ascii=False)
        digest = hashlib.sha256(body.encode()).hexdigest()
        with self._write() as db:
            old = db.execute("SELECT * FROM payouts WHERE account = ? AND idempotency_key = ?",
                             (account, key)).fetchone()
            if old:
                if old["request_hash"] != digest:
                    raise BrakeError(409, "This idempotency key was already used for a different payout")
                return self._public(old, replayed=True)
            now = self.clock()
            reasons = self._reasons(db, account, recipient, amount_paise, now)
            decision, status = ("pause", "paused") if reasons else ("allow", "allowed")
            cursor = db.execute(
                "INSERT INTO payouts (account, idempotency_key, request_hash, recipient, amount_paise, requested_by, "
                "decision, status, reasons, created_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (account, key, digest, recipient, amount_paise, requested_by, decision, status,
                 json.dumps(reasons), now))
            return self._public(db.execute("SELECT * FROM payouts WHERE id = ?", (cursor.lastrowid,)).fetchone())

    def review(self, payout_id: int, reviewer: str, approve: bool) -> dict:
        with self._write() as db:
            row = db.execute("SELECT * FROM payouts WHERE id = ?", (payout_id,)).fetchone()
            if row is None:
                raise BrakeError(404, "There is no such payout")
            if row["requested_by"].casefold() == reviewer.casefold():
                raise BrakeError(403, "The person who asked for a payout cannot review it")
            if row["status"] != "paused":
                raise BrakeError(409, f"This payout is already {row['status']}")
            db.execute("UPDATE payouts SET status = ?, reviewed_by = ?, reviewed_ms = ? WHERE id = ?",
                       ("approved" if approve else "rejected", reviewer, self.clock(), payout_id))
            return self._public(db.execute("SELECT * FROM payouts WHERE id = ?", (payout_id,)).fetchone())

    def list(self, account: str, limit: int = 50) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM payouts WHERE account = ? ORDER BY id DESC LIMIT ?", (account, limit))
            return [self._public(row) for row in rows]

    def reset(self, account: str, history: list[tuple[str, int]]) -> None:
        """Start one demo account again with a little fake history from two days ago."""
        with self._write() as db:
            db.execute("DELETE FROM payouts WHERE account = ?", (account,))
            then = self.clock() - 2 * DAY_MS
            for number, (recipient, amount) in enumerate(history):
                db.execute(
                    "INSERT INTO payouts (account, idempotency_key, request_hash, recipient, amount_paise, "
                    "requested_by, decision, status, reasons, created_ms, is_history) "
                    "VALUES (?, ?, 'history', ?, ?, 'owner', 'allow', 'allowed', '[]', ?, 1)",
                    (account, f"history-{number}", recipient, amount, then + number))

    def describe(self) -> dict:
        return asdict(self.rules)
