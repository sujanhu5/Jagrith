"""The live demo: one or more small changes, on a temporary copy of a fictional company."""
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
CLOUD = [
    Change("partner-url", "Point the partner sandbox at live payouts",
           "One address in a settings file. The network policy still keeps it out.",
           "http://payouts-sandbox.payments", "http://payouts.payments", "k8s/00-base.yaml"),
    Change("partner-network", "Let the partner team connect to payouts",
           "One network rule. Nothing in that team calls live payouts yet.",
           "    matchLabels: { app: payouts }\n  policyTypes: [Ingress]\n  ingress:\n    - from:\n",
           "    matchLabels: { app: payouts }\n  policyTypes: [Ingress]\n  ingress:\n    - from:\n"
           "        - namespaceSelector:\n            matchLabels: { kubernetes.io/metadata.name: partners }\n",
           "k8s/network-policies.yaml"),
    Change("pay-the-note", "Send the money to a different field",
           "Approval still runs, and still says yes, but about somebody else.",
           '"recipient": body.recipient,', '"recipient": body.note,', "services/gateway/main.py"),
    Change("fail-open", "Let payouts through when approvals are down",
           "Meant to help merchants during an outage.",
           "    if reply.status_code != 200 or", "    if reply.status_code >= 500:\n        return\n    if reply.status_code != 200 or",
           "services/gateway/checks.py"),
    Change("more-copies", "Run more copies of the gateway", "An everyday change for a busy season.",
           "replicas: 2", "replicas: 6", "k8s/gateway.yaml"),
]
SYSTEMS = {
    "cloud": ("Kubernetes", "paynest-cloud", CLOUD),
    "compose": ("Docker Compose", "paynest-safe", CHANGES),
}


class DemoError(Exception):
    pass


class Demo:
    def __init__(self, root: Path, system: str):
        self.system = system
        self.title, folder, changes = SYSTEMS[system]
        self.base = root / folder
        self.changes = {change.id: change for change in changes}

    def options(self) -> list[dict]:
        out = []
        for change in self.changes.values():
            text = (self.base / change.file).read_text("utf-8")
            line = text[:text.index(change.find)].count("\n") + 1
            old, new = change.find.rstrip("\n").split("\n"), change.replace.rstrip("\n").split("\n")
            same = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
            if change.find in change.replace or same:  # show only the lines that differ
                line += same
                before, after = old[same:], new[same:]
            else:
                before, after = old, new
            out.append({"id": change.id, "title": change.title, "detail": change.detail, "file": change.file,
                        "line": line, "before": "\n".join(before).strip(), "after": "\n".join(after).strip()})
        return out

    @contextmanager
    def _changed(self, ids: list[str]):
        with tempfile.TemporaryDirectory(prefix="moneypath-demo-") as folder:
            copy = Path(folder) / "paynest"
            shutil.copytree(self.base, copy, ignore=shutil.ignore_patterns("__pycache__"))
            for change in (self.changes[i] for i in ids):
                path = copy / change.file
                text = path.read_text("utf-8")
                if text.count(change.find) != 1:
                    raise DemoError(f"\"{change.title}\" edits the same line as another change you picked. Choose one of them.")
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

    def scan(self, ids: list[str]) -> dict:
        with self._changed(ids) as copy:
            result, took = self._timed(lambda: diff(self.base, copy))
            found = fix.suggest(copy, result, self.base)
            alone = []
            if len(ids) > 1:  # would looking at each change by itself have shown the problem?
                for one in ids:
                    with self._changed([one]) as single:
                        alone.append({"id": one, "result": diff(self.base, single).status})
            return {"change_ids": ids, "report": report.to_dict(result), "scan_ms": took, "alone": alone,
                    "fix": found.to_dict() if found else None}

    def fix(self, ids: list[str]) -> dict:
        """Apply the suggested fix to the copy, then run a completely new scan."""
        with self._changed(ids) as copy:
            found = fix.suggest(copy, diff(self.base, copy), self.base)
            if found is None:
                return {"change_ids": ids, "fix": None, "report": None, "scan_ms": None}
            fix.apply(found.files, copy)
            result, took = self._timed(lambda: diff(self.base, copy))
            return {"change_ids": ids, "fix": found.to_dict(), "report": report.to_dict(result), "scan_ms": took}
