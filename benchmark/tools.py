"""Tools of AI agents that pay: does Jagrith see whether a person really has to say yes?

    python benchmark/tools.py --split development          # while working on the engine
    python benchmark/tools.py --save first_tools_heldout_run.json --split heldout

Synthetic, and written by the same builder as the engine. The change is only read, never run.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import engine_fingerprint  # noqa: E402

from moneypath.model import ToolError  # noqa: E402
from moneypath.scan import scan  # noqa: E402

RULES = "version: 1\npayouts: [{function: send_money}]\nmax_amount_paise: 500000\nguards: [{function: need_approval, type: approval}]\n"
BANK = '''import httpx
def send_money(to, amount_paise):
    httpx.post("https://bank.example/pay", json={"to": to, "amount": amount_paise})
def balance(name):
    return 0
def approved_payment(payment_id, to, amount_paise):
    return DATABASE.find(payment_id, to, amount_paise)
'''


def load(split: str) -> list[dict]:
    return yaml.safe_load((HERE / "cases" / f"tools_{split}.yaml").read_text("utf-8"))


def run_case(case: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="moneypath-tools-") as folder:
        compose = "services:\n  bot:\n    build: .\n"
        if case.get("env"):
            compose += "    environment:\n" + "".join(f"      {k}: {json.dumps(v)}\n" for k, v in case["env"].items())
        for name, text in {"moneypath.yaml": RULES, "docker-compose.yml": compose, "bank.py": BANK, "main.py": case["code"]}.items():
            (Path(folder) / name).write_text(text, "utf-8", newline="\n")
        try:
            result = scan(Path(folder))
            answer, why = result.status, "; ".join([f"{r.status}: missing {', '.join(r.missing) or 'nothing'}" + (
                f"; unconfirmed {', '.join(r.unconfirmed)}" if r.unconfirmed else "") for r in result.routes] + [m for m, _ in result.issues])
        except ToolError as error:
            answer, why = "ERROR", str(error)
    return {"id": case["id"], "library": case["library"], "label": case["label"], "reason": case["reason"], "engine": answer, "engine_detail": why,
            "right": answer == case["label"].upper()}


def count(rows: list[dict]) -> dict:
    bad, good = [r for r in rows if r["label"] == "unsafe"], [r for r in rows if r["label"] == "safe"]
    return {"cases": len(rows), "right": sum(r["right"] for r in rows),
            "unsafe": len(bad), "unsafe_called_unsafe": sum(r["engine"] == "UNSAFE" for r in bad),
            "unsafe_called_safe": sum(r["engine"] == "SAFE" for r in bad),
            "safe": len(good), "safe_called_safe": sum(r["engine"] == "SAFE" for r in good)}


def main() -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--split", choices=["development", "heldout"], required=True)
    options.add_argument("--save", help="file name inside benchmark/results")
    args = options.parse_args()
    rows = [run_case(c) for c in load(args.split)]
    out = {"engine_fingerprint": engine_fingerprint(), "split": args.split, "total": count(rows), "cases": rows}
    for r in rows:
        if not r["right"] and args.split == "development":
            print(f"{r['id']} {r['label']:>6} -> {r['engine']:<8} {r['engine_detail'][:150]}")
    print(json.dumps(out["total"]))
    if args.save:
        path = HERE / "results" / Path(args.save).name
        if path.name.startswith("first_") and path.exists():
            print("The first run is kept as it was and cannot be replaced.", file=sys.stderr)
            return 2
        path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
