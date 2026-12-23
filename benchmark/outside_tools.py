"""Tools of AI agents, tried on projects written by other people.

    python benchmark/outside_tools.py --save first_outside_tools_run.json

Same rules as outside.py: the code is only read, the expected answers stay in external/,
and only neutral names and counts are published. No setup is given to MoneyPath.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from run import engine_fingerprint  # noqa: E402

EXPECTED = ROOT / "external" / "_setup" / "expected_tools.json"
CHECKS = {"limit": "amount_limit", "approval": "approval"}


def look(folder: str) -> dict:
    from moneypath_check.workspace import CheckError, Checks
    with tempfile.TemporaryDirectory(prefix="moneypath-outside-") as work:
        try:
            check = Checks(Path(work)).from_folder(str(ROOT / "external" / folder))
        except CheckError as error:
            return {"result": "ERROR", "doors": {}, "why": error.message}
        if check.report is None:
            return {"result": "NO VERDICT", "doors": {}, "why": check.found.problem}
        doors = {d["address"]: {k: "no" if g in d["missing"] else "unsure" if g in d["unconfirmed"] else "yes" for k, g in CHECKS.items()}
                 for d in check.doors if d["status"] != "SAFE" or d["address"].startswith("TOOL ")}
        return {"result": check.report["result"], "doors": doors, "payouts": check.choice["payouts"], "guards": check.choice["guards"],
                "why": [i["message"] for i in check.report["issues"]]}


def score(name: str, facts: dict, seen: dict) -> tuple[dict, dict]:
    truth, found = facts["doors"], {d: v for d, v in seen["doors"].items() if d not in facts["either"]}
    hit = [d for d in truth if d in found]
    pairs = [(found[d][k], truth[d][k]) for d in hit for k in CHECKS]
    # A project where nothing moves money is right when MoneyPath does not call it unsafe.
    right = seen["result"] in ("SAFE", "NO VERDICT") if facts["result"] == "NONE" else seen["result"] == facts["result"]
    public = {"id": name, "kind": facts["kind"], "expected": facts["result"], "result": seen["result"], "right": right,
              "false_safe": seen["result"] == "SAFE" and facts["result"] == "UNSAFE", "doors": len(truth), "found": len(hit),
              "false_alarms": len(set(found) - set(truth)), "checks_right": sum(a == b for a, b in pairs),
              "checks_unsure": sum(a == "unsure" for a, _ in pairs), "checks_wrong": sum(a != b and a != "unsure" for a, b in pairs)}
    return public, {**seen, "missed": sorted(set(truth) - set(hit)), "false_alarms": sorted(set(found) - set(truth))}


def main() -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--save", help="file name inside benchmark/results")
    args = options.parse_args()
    if not EXPECTED.is_file():
        print("The outside projects are not on this computer, so there is nothing to run.", file=sys.stderr)
        return 2
    raw = EXPECTED.read_bytes()
    projects = json.loads(raw)["projects"]
    with ProcessPoolExecutor(max_workers=3) as pool:  # nothing here is timed
        seen = dict(zip(projects, pool.map(look, [p["folder"] for p in projects.values()])))
    rows, notes = [], {}
    for name, facts in projects.items():
        public, notes[name] = score(name, facts, seen[name])
        rows.append(public)
    keys = ("right", "false_safe", "doors", "found", "false_alarms", "checks_right", "checks_unsure", "checks_wrong")
    out = {"engine_fingerprint": engine_fingerprint(), "expected_sha256": hashlib.sha256(raw).hexdigest(),
           "total": {"projects": len(rows), **{k: sum(r[k] for r in rows) for k in keys}}, "projects": rows}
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
