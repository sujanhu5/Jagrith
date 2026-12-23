"""Whose money is it, and can it be spent twice: tried on the outside projects.

    python benchmark/outside_risks.py --save first_outside_risks_run.json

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
EXPECTED = ROOT / "external" / "_setup" / "expected_risks.json"
KINDS = ("owner", "twice")


def look(folder: str) -> dict:
    from moneypath_check.workspace import CheckError, Checks
    with tempfile.TemporaryDirectory(prefix="moneypath-outside-") as work:
        try:
            check = Checks(Path(work)).from_folder(str(ROOT / "external" / folder))
        except CheckError as error:
            return {"error": error.message, "risks": []}
        return {"risks": [{**r, "door": r["door"].replace(" {?}", " ", 1)} for r in check.risks]}


def score(name: str, facts: dict, seen: dict) -> tuple[dict, dict]:
    public, private = {"id": name}, {"error": seen.get("error"), "risks": seen["risks"]}
    for kind in KINDS:
        said, truth = {r["door"] for r in seen["risks"] if r["kind"] == kind}, set(facts[kind])
        public[kind] = {"real": len(truth), "found": len(said & truth), "false_alarms": len(said - truth)}
        private[kind] = {"missed": sorted(truth - said), "false_alarms": sorted(said - truth)}
    return public, private


def main() -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--save", help="file name inside benchmark/results")
    args = options.parse_args()
    if not EXPECTED.is_file():
        print("The outside projects are not on this computer, so there is nothing to run.", file=sys.stderr)
        return 2
    raw = EXPECTED.read_bytes()
    projects = json.loads(raw)["projects"]
    with ProcessPoolExecutor(max_workers=4) as pool:  # nothing here is timed
        seen = dict(zip(projects, pool.map(look, [p["folder"] for p in projects.values()])))
    rows, notes = [], {}
    for name, facts in projects.items():
        public, notes[name] = score(name, facts, seen[name])
        rows.append(public)
    detector = (ROOT / "check" / "moneypath_check" / "risks.py").read_bytes().replace(b"\r\n", b"\n")
    out = {"detector_sha256": hashlib.sha256(detector).hexdigest(), "expected_sha256": hashlib.sha256(raw).hexdigest(),
           "total": {k: {n: sum(r[k][n] for r in rows) for n in ("real", "found", "false_alarms")} for k in KINDS}, "projects": rows}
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
