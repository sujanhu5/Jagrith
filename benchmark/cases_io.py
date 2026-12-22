"""Loads benchmark cases and applies them to a base project. Does not import the engine."""
from __future__ import annotations

import shutil
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
BASES = {
    "paynest": HERE.parent / "demo" / "paynest-safe",
    "cloud": HERE.parent / "demo" / "paynest-cloud",
    "minipay": HERE / "bases" / "minipay",
    "cloudpay": HERE / "bases" / "cloudpay",
}
SPLITS = {"development": "development.yaml", "heldout": "heldout.yaml", "round2": "round2.yaml"}


def load(split: str) -> list[dict]:
    return yaml.safe_load((HERE / "cases" / SPLITS[split]).read_text("utf-8"))


def write_after(case: dict, folder: Path) -> None:
    """Copy the base project and make the change. Fails loudly if an edit does not fit."""
    shutil.copytree(BASES[case["base"]], folder, ignore=shutil.ignore_patterns("__pycache__"))
    for edit in case["edits"]:
        path = folder / edit["file"]
        if "add" in edit:
            if path.exists():
                raise ValueError(f"{case['id']}: {edit['file']} already exists")
            path.parent.mkdir(parents=True, exist_ok=True)
            text = edit["add"]
        elif "add_end" in edit:
            text = path.read_text("utf-8").rstrip("\n") + "\n" + edit["add_end"]
        else:
            old = path.read_text("utf-8")
            if old.count(edit["find"]) != 1:
                raise ValueError(f"{case['id']}: text found {old.count(edit['find'])} times in {edit['file']}: "
                                 f"{edit['find'][:60]!r}")
            text = old.replace(edit["find"], edit["replace"])
        path.write_text(text, "utf-8", newline="\n")
