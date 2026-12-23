"""Tries MoneyPath on projects written by other people.

    python benchmark/outside.py --save first_outside_run.json

The projects and the expected answers live in external/, which Git ignores: some of the
projects have no licence, and naming a stranger's weak spots in public would be unfair.
Only neutral names (A to N) and counts are written to benchmark/results.
The code is read and never run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from run import engine_fingerprint  # noqa: E402

from moneypath.model import ToolError  # noqa: E402
from moneypath.report import to_dict  # noqa: E402
from moneypath.scan import scan  # noqa: E402

OUTSIDE = ROOT / "external"
SETS = {"first": "expected.json", "second": "expected_second.json", "flask": "expected_flask.json"}


def doors_found(report: dict) -> dict[str, str]:
    """{door: how MoneyPath reads its login}. A door is the first address on a route."""
    found: dict[str, str] = {}
    rank = {"yes": 0, "unsure": 1, "no": 2}
    for route in [*report["routes"], *report["protected_routes"]]:
        door = next((s["label"] for s in route["steps"] if s["kind"] == "endpoint"), None)
        if door is None:
            continue
        door = door.replace(" {?}", " ", 1)  # a prefix that only the server's settings know
        login = ("no" if "authentication" in route["missing_guards"]
                 else "unsure" if "authentication" in route["unconfirmed_guards"] else "yes")
        found[door] = max(found.get(door, "yes"), login, key=rank.__getitem__)
    return found


def scan_without_setup(folder: Path) -> dict:
    """As a person would use it: no moneypath.yaml, so the money functions have to be found first."""
    from moneypath_check.workspace import CheckError, Checks
    with tempfile.TemporaryDirectory(prefix="moneypath-outside-") as work:
        try:
            check = Checks(Path(work)).from_folder(str(folder))
        except CheckError as error:
            raise ToolError(error.message) from None
        if check.report is None:
            raise ToolError(f"no verdict: {check.found.problem}")
        print(f"{folder.name}: looked for {check.choice['payouts']}, checks {sorted(check.choice['guards'])}", file=sys.stderr)
        return check.report


def check(name: str, facts: dict, auto: bool = False) -> tuple[dict, dict]:
    """(what may be published, details that stay on this computer)"""
    start = time.perf_counter()
    try:
        report = scan_without_setup(OUTSIDE / facts["folder"]) if auto else to_dict(scan(OUTSIDE / facts["folder"]))
        answer, found, issues = report["result"], doors_found(report), report["issues"]
    except ToolError as error:
        answer, found, issues = "ERROR", {}, [{"message": str(error)}]
    took = (time.perf_counter() - start) * 1000
    truth = facts["doors"]
    found = {d: v for d, v in found.items() if d not in facts.get("either", ())}
    hit = [d for d in truth if d in found]
    public = {
        "id": name, "kind": facts["kind"], "expected": facts["result"], "result": answer,
        "doors": len(truth), "found": len(hit), "false_alarms": len(set(found) - set(truth)),
        "login_right": sum(found[d] == truth[d] for d in hit),
        "login_unsure": sum(found[d] == "unsure" for d in hit),
        "login_wrong": sum(found[d] not in (truth[d], "unsure") for d in hit),
        "said_login_but_none": sum(found[d] == "yes" and truth[d] == "no" for d in hit),
        "could_not_check": len(issues), "ms": round(took),
    }
    private = {"missed": sorted(set(truth) - set(hit)), "false_alarms": sorted(set(found) - set(truth)),
               "logins": {d: f"said {found[d]}, really {truth[d]}" for d in hit if found[d] != truth[d]},
               "issues": issues}
    return public, private


def total(rows: list[dict]) -> dict:
    keys = ("doors", "found", "false_alarms", "login_right", "login_unsure", "login_wrong", "said_login_but_none")
    return {"projects": len(rows), "results_right": sum(r["result"] == r["expected"] for r in rows),
            **{k: sum(r[k] for r in rows) for k in keys}}


def main() -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--save", help="file name inside benchmark/results")
    options.add_argument("--set", choices=sorted(SETS), default="first")
    args = options.parse_args()
    expected = OUTSIDE / "_setup" / SETS[args.set]
    if not expected.is_file():
        print("The outside projects are not on this computer, so there is nothing to run.", file=sys.stderr)
        return 2
    raw = expected.read_bytes()
    rows, notes = [], {}
    data = json.loads(raw)
    for name, facts in data["projects"].items():
        public, notes[name] = check(name, facts, data.get("auto", False))
        rows.append(public)
    out = {"engine_fingerprint": engine_fingerprint(), "expected_sha256": hashlib.sha256(raw).hexdigest(),
           "total": total(rows), "projects": rows}
    print(json.dumps({**out, "private": notes}, indent=1, ensure_ascii=False))
    if args.save:
        path = HERE / "results" / Path(args.save).name
        if path.name.startswith("first_") and path.exists():
            print("The first run is kept as it was and cannot be replaced.", file=sys.stderr)
            return 2
        path.write_text(json.dumps(out, indent=2) + "\n", "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
