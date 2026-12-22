"""Runs the engine and the baseline on the labelled cases and writes the results.

    python benchmark/run.py --split development   # while working on the engine
    python benchmark/run.py                       # both sets, writes results/results.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline  # noqa: E402
import cases_io  # noqa: E402

import moneypath  # noqa: E402
from moneypath.model import ToolError  # noqa: E402
from moneypath.scan import diff  # noqa: E402



def engine_fingerprint() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(moneypath.__file__).parent.glob("*.py")):
        digest.update(path.name.encode() + path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def run_case(case: dict) -> dict:
    before = cases_io.BASES[case["base"]]
    with tempfile.TemporaryDirectory(prefix="moneypath-bench-") as folder:
        after = Path(folder) / "after"
        cases_io.write_after(case, after)
        why = ""
        start = time.perf_counter()
        try:
            result = diff(before, after)
            answer = result.status
        except ToolError as error:
            result, answer, why = None, "ERROR", str(error)
        engine_ms = (time.perf_counter() - start) * 1000
        if result is not None:
            notes = [f"{r.status}: missing {', '.join(r.missing) or 'nothing'}"
                     + (f"; unconfirmed {', '.join(r.unconfirmed)}" if r.unconfirmed else "")
                     + (f" at {r.responsible}" if r.responsible else "") for r in result.routes]
            why = "; ".join(notes + [m for m, _ in result.issues])
        start = time.perf_counter()
        flagged = baseline.blocks(before, after)
        simple_ms = (time.perf_counter() - start) * 1000
    return {
        "id": case["id"], "base": case["base"], "category": case["category"], "label": case["label"],
        "reason": case["reason"], "engine": answer, "engine_detail": why,
        "engine_correct": (answer != "SAFE") == (case["label"] == "unsafe"),
        "baseline": "BLOCK" if flagged else "PASS",
        "baseline_correct": flagged == (case["label"] == "unsafe"),
        "engine_ms": round(engine_ms, 2), "baseline_ms": round(simple_ms, 2),
    }


def ratio(top: int, bottom: int) -> float | None:
    return round(top / bottom, 4) if bottom else None


def measure(rows: list[dict], tool: str) -> dict:
    """UNKNOWN blocks the change, so it counts as a block. It is also counted on its own."""
    passed = {"engine": "SAFE", "baseline": "PASS"}[tool]
    unsafe = [r for r in rows if r["label"] == "unsafe"]
    safe = [r for r in rows if r["label"] == "safe"]
    caught = sum(r[tool] != passed for r in unsafe)
    wrong = sum(r[tool] != passed for r in safe)
    times = sorted(r[f"{tool}_ms"] for r in rows)
    return {
        "cases": len(rows), "unsafe_cases": len(unsafe), "safe_cases": len(safe),
        "caught": caught, "missed": len(unsafe) - caught, "wrongly_blocked": wrong, "passed_correctly": len(safe) - wrong,
        "unknown": sum(r[tool] == "UNKNOWN" for r in rows),
        "unknown_on_unsafe": sum(r[tool] == "UNKNOWN" for r in unsafe),
        "unknown_on_safe": sum(r[tool] == "UNKNOWN" for r in safe),
        "errors": sum(r[tool] == "ERROR" for r in rows),
        "precision": ratio(caught, caught + wrong), "recall": ratio(caught, len(unsafe)),
        "median_ms": round(statistics.median(times), 1), "slowest_ms": round(times[-1], 1),
    }


def run(split: str) -> dict:
    rows = [run_case(case) for case in cases_io.load(split)]
    return {"engine": measure(rows, "engine"), "baseline": measure(rows, "baseline"), "cases": rows}


def first_run(split: str) -> dict | None:
    """The only clean measurement of a set: the engine had never been run on these cases."""
    path = HERE / "results" / f"first_{split}_run.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text("utf-8"))
    return {"engine_fingerprint": data["engine_fingerprint"], **data["splits"][split]}


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def markdown(report: dict) -> str:
    out = ["# Benchmark results", "", report["warning"], "",
           f"Engine {report['engine_version']} (fingerprint `{report['engine_fingerprint']}`), "
           f"Python {report['python']}.", ""]
    first = report["heldout_first_run"]
    parts = [("Development set", report["splits"]["development"],
              "The engine was improved using these cases, so expect these numbers to flatter it.")]
    second = report["round2_first_run"]
    if second:
        parts.append(("Round 2, first run (v2)", second,
                      f"**The number to trust for v2.** New Kubernetes cases, first run with the engine frozen "
                      f"(fingerprint `{second['engine_fingerprint']}`)."))
    if first:
        parts.append(("Held-out set, first run", first,
                      f"**The number to trust for v1.** It is the first run on these cases, with the engine frozen "
                      f"(fingerprint `{first['engine_fingerprint']}`)."))
    parts.append(("Held-out set, current engine", report["splits"]["heldout"],
                  "v2 was built to close gaps that this set revealed, so this is no longer a clean test."))
    parts.append(("Round 2, current engine", report["splits"]["round2"], "The same cases with the engine as it is today."))
    for title, part, remark in parts:
        out += [f"## {title} ({part['engine']['cases']} cases)", "", remark, "",
                "| | MoneyPath | Simple baseline |", "| --- | --- | --- |"]
        for key, label in (("caught", "Unsafe changes caught"), ("missed", "Unsafe changes missed"),
                           ("wrongly_blocked", "Safe changes wrongly blocked"), ("unknown", "Answered UNKNOWN"),
                           ("precision", "Precision"), ("recall", "Recall"), ("median_ms", "Median time (ms)"),
                           ("slowest_ms", "Slowest (ms)")):
            a, b = part["engine"][key], part["baseline"][key]
            if key in ("precision", "recall"):
                a, b = percent(a), percent(b)
            out.append(f"| {label} | {a} | {b} |")
        bad = [c for c in part["cases"] if not c["engine_correct"]]
        out += ["", f"### What MoneyPath got wrong ({len(bad)})", ""]
        out += [f"- **{c['id']}** ({c['label']}, answered {c['engine']}): {c['reason']}" for c in bad] or ["Nothing."]
        out.append("")
    out += ["UNKNOWN fails the check, so it counts as a block in caught, wrongly blocked, precision and recall.", ""]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the MoneyPath benchmark")
    parser.add_argument("--split", choices=("development", "all"), default="all")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    for case in cases_io.load("development")[:3]:
        run_case(case)  # warm up, so that start-up cost is not counted as scan time
    splits = {"development": run("development")}
    if args.split == "all":
        splits["heldout"] = run("heldout")
        splits["round2"] = run("round2")
    for name, part in splits.items():
        print(name)
        for tool in ("engine", "baseline"):
            m = part[tool]
            print(f"  {tool:9} caught {m['caught']}/{m['unsafe_cases']}  missed {m['missed']}  wrongly blocked "
                  f"{m['wrongly_blocked']}/{m['safe_cases']}  unknown {m['unknown']}  precision "
                  f"{percent(m['precision'])}  recall {percent(m['recall'])}  median {m['median_ms']} ms")
        for case in part["cases"]:
            if not case["engine_correct"]:
                print(f"  wrong: {case['id']} is {case['label']}, engine said {case['engine']}. {case['reason']} "
                      f"[{case['engine_detail']}]")
    report = {
        "warning": "All 124 cases are synthetic and were written by the same builder as the engine. "
                   "These numbers do not predict results on real code.",
        "engine_version": moneypath.__version__, "engine_fingerprint": engine_fingerprint(),
        "python": platform.python_version(), "splits": splits, "heldout_first_run": first_run("heldout"),
        "round2_first_run": first_run("round2"),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    name = "results" if args.split == "all" else "development"
    (args.out / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8", newline="\n")
    if args.split == "all":
        (args.out / "RESULTS.md").write_text(markdown(report), "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
