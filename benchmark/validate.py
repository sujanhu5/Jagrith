"""Checks that the cases are complete and usable. It never imports or runs the engine."""
from __future__ import annotations

import ast
import sys
import tempfile
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cases_io  # noqa: E402


def problems() -> list[str]:
    found: list[str] = []
    ids: Counter = Counter()
    for split, each in (("development", 35), ("heldout", 15), ("round2", 12)):
        cases = cases_io.load(split)
        labels = Counter(c["label"] for c in cases)
        if labels != {"safe": each, "unsafe": each}:
            found.append(f"{split}: expected {each} safe and {each} unsafe, found {dict(labels)}")
        for case in cases:
            ids[case["id"]] += 1
            if len(case.get("reason", "")) < 20:
                found.append(f"{case['id']}: the label needs a reason")
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "p"
                try:
                    cases_io.write_after(case, target)
                    for path in target.rglob("*.py"):
                        ast.parse(path.read_text("utf-8"), str(path))
                    for path in [*target.rglob("*.yml"), *target.rglob("*.yaml")]:
                        list(yaml.safe_load_all(path.read_text("utf-8")))
                except (ValueError, SyntaxError, yaml.YAMLError, OSError) as error:
                    found.append(f"{case['id']}: {error}")
    found += [f"{name} is used {count} times" for name, count in ids.items() if count > 1]
    return found


if __name__ == "__main__":
    issues = problems()
    print("\n".join(issues) or "124 cases are complete: 70 development, 30 held out, 24 in round 2, half safe and half unsafe")
    raise SystemExit(bool(issues))
