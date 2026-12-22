"""The live demo: one settings change at a time, on a temporary copy of PayNest."""
from __future__ import annotations

import shutil
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from moneypath import fix, report
from moneypath.scan import diff, scan


@dataclass(frozen=True)
class Change:
    id: str
    title: str
    detail: str
    find: str
    replace: str
    file: str = "docker-compose.yml"


CHANGES = [
    Change("test-server-live", "Point the test server at live payouts",
           "A partner wants to try the real thing. One address changes.",
           "PAYOUT_URL: http://payout-sandbox:8000", "PAYOUT_URL: http://payout-live:8000"),
    Change("approval-off", "Turn off approval on the gateway",
           "Someone switches a check off to get through a busy day.",
           'REQUIRE_APPROVAL: "true"', 'REQUIRE_APPROVAL: "false"'),
    Change("limit-raised", "Raise the gateway amount limit",
           "The limit goes from Rs 50,000 to Rs 90,00,000.",
           'MAX_PAYOUT_PAISE: "5000000"', 'MAX_PAYOUT_PAISE: "900000000"'),
    Change("approval-outside", "Move the approval switch outside the project",
           "The value will come from the machine, so nobody can read it here.",
           'REQUIRE_APPROVAL: "true"', "REQUIRE_APPROVAL: ${REQUIRE_APPROVAL}"),
    Change("sandbox-open", "Open the sandbox to the internet",
           "This looks risky, but the sandbox cannot move live money.",
           "  payout-sandbox:\n", "  payout-sandbox:\n    ports:\n      - \"8003:8000\"\n"),
    Change("log-level", "Show more detail in the logs",
           "An everyday change with nothing to do with money.", "LOG_LEVEL: info", "LOG_LEVEL: debug"),
]
BY_ID = {change.id: change for change in CHANGES}


class Demo:
    def __init__(self, base: Path):
        self.base = base

    def options(self) -> list[dict]:
        out = []
        for change in CHANGES:
            text = (self.base / change.file).read_text("utf-8")
            at = text.index(change.find)
            line = text[:at].count("\n") + 1
            out.append({
                "id": change.id, "title": change.title, "detail": change.detail, "file": change.file, "line": line,
                "before": change.find.strip(), "after": change.replace.strip(),
            })
        return out

    @contextmanager
    def _changed(self, change: Change):
        with tempfile.TemporaryDirectory(prefix="moneypath-demo-") as folder:
            copy = Path(folder) / "paynest"
            shutil.copytree(self.base, copy, ignore=shutil.ignore_patterns("__pycache__"))
            path = copy / change.file
            text = path.read_text("utf-8")
            if text.count(change.find) != 1:
                raise RuntimeError(f"demo change {change.id} no longer matches PayNest")
            path.write_text(text.replace(change.find, change.replace), "utf-8", newline="\n")
            yield copy

    @staticmethod
    def _timed(work) -> tuple[object, float]:
        start = time.perf_counter()
        result = work()
        return result, round((time.perf_counter() - start) * 1000, 1)

    def baseline(self) -> dict:
        result, took = self._timed(lambda: scan(self.base))
        return {"report": report.to_dict(result), "scan_ms": took}

    def scan(self, change_id: str) -> dict:
        with self._changed(BY_ID[change_id]) as copy:
            result, took = self._timed(lambda: diff(self.base, copy))
            found = fix.suggest(copy, result, self.base)
            return {"change_id": change_id, "report": report.to_dict(result), "scan_ms": took,
                    "fix": found.to_dict() if found else None}

    def fix(self, change_id: str) -> dict:
        """Apply the suggested fix to the copy, then run a completely new scan."""
        with self._changed(BY_ID[change_id]) as copy:
            found = fix.suggest(copy, diff(self.base, copy), self.base)
            if found is None:
                return {"change_id": change_id, "fix": None, "report": None, "scan_ms": None}
            fix.apply(found.files, copy)
            result, took = self._timed(lambda: diff(self.base, copy))
            return {"change_id": change_id, "fix": found.to_dict(), "report": report.to_dict(result),
                    "scan_ms": took}
