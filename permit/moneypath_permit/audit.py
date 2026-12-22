"""An audit log where each line seals the one before it, so quiet edits show up."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import closing

START = "0" * 64


def _seal(before: str, at: int, event: str) -> str:
    return hashlib.sha256(f"{before}\n{at}\n{event}".encode()).hexdigest()


class AuditLog:
    def __init__(self, path: str):
        self.path = str(path)
        with closing(self._db()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at INTEGER NOT NULL, event TEXT NOT NULL, "
                       "seal TEXT NOT NULL)")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30, isolation_level=None)

    def add(self, event: dict, now: int | None = None) -> str:
        at = int(time.time()) if now is None else now
        text = json.dumps(event, sort_keys=True, ensure_ascii=False)
        with closing(self._db()) as db:
            db.execute("BEGIN IMMEDIATE")  # one writer at a time keeps the chain in one line
            last = db.execute("SELECT id, seal FROM log ORDER BY id DESC LIMIT 1").fetchone() or (0, START)
            seal = _seal(last[1], at, text)
            db.execute("INSERT INTO log VALUES (?, ?, ?, ?)", (last[0] + 1, at, text, seal))
            db.execute("COMMIT")
        return seal

    def entries(self) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT id, at, event, seal FROM log ORDER BY id").fetchall()
        return [{"id": i, "at": at, "event": json.loads(event), "seal": seal} for i, at, event, seal in rows]

    def first_problem(self, last_seal: str | None = None) -> int | None:
        """The first line that was changed or removed, or None.

        Someone who can rewrite the whole file can also make new seals. To catch that, keep the newest
        seal somewhere else and pass it as last_seal.
        """
        with closing(self._db()) as db:
            rows = db.execute("SELECT id, at, event, seal FROM log ORDER BY id").fetchall()
        before = START
        for expected, (number, at, event, seal) in enumerate(rows, 1):
            if number != expected or seal != _seal(before, at, event):
                return expected
            before = seal
        return len(rows) + 1 if last_seal is not None and last_seal != before else None
