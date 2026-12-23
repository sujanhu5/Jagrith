"""Judges a change: which ways to the money does it open, and which were already there?

No setup file is needed. Both versions are read, never run, and every function that moves money in
either version counts, so a change cannot hide a payout by the way it is judged.
"""
from __future__ import annotations

import ast
import re
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from moneypath import policy
from moneypath.model import ToolError
from moneypath.project import Project
from moneypath.report import to_dict
from moneypath.scan import changed_lines, diff, scan

from . import risks
from .discover import Found, discover, parse
from .workspace import GUARDS, CheckError, Checks, collect, doors_of

BLOCKED, PASSED, NOT_CHECKED = "blocked", "passed", "not_checked"
LABEL = {"authentication": "login", "amount_limit": "amount limit", "approval": "approval"}


@dataclass
class Review:
    verdict: str
    opened: list[dict] = field(default_factory=list)  # new ways to the money
    existing: list[dict] = field(default_factory=list)  # there before this change too
    closed: list[str] = field(default_factory=list)
    unread: list[dict] = field(default_factory=list)  # parts this change made unreadable
    risks: list[dict] = field(default_factory=list)  # new, and only a warning: whose money, and can it be spent twice
    notes: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    patch: str = ""
    fixed: bool = False  # a new scan found the opened addresses closed after the patch
    ways: int = 0  # addresses that reach money, protected or not

    def to_dict(self) -> dict:
        return asdict(self)


def _merge(old: Found, new: Found) -> tuple[list[str], dict[str, str]]:
    payouts = list(dict.fromkeys(c.function for f in (new, old) for c in f.payouts if c.chosen))
    guards = {c.function: c.kind for f in (old, new) for c in f.guards if c.chosen}
    return payouts, guards


def _homes(found: Found, name: str, other: Found) -> list[str]:
    """A name counts only in some services if both versions agree that it does."""
    if name in found.homes and (name in other.homes or not any(c.function == name for c in other.payouts)):
        return sorted({*found.homes[name], *other.homes.get(name, [])})
    return []


def _rules(root: Path, found: Found, other: Found, payouts: list[str], guards: dict[str, str], limit: int) -> None:
    services = set(found.services)
    lines = ["version: 1", "payouts:"]
    for name in payouts:
        homes = [h for h in _homes(found, name, other) if h in services]
        lines += [f'  - {{function: {name}, service: "{h}"}}' for h in homes] if homes else [f"  - function: {name}"]
    lines.append(f"max_amount_paise: {limit}")
    if guards:
        lines += ["guards:", *(f"  - {{function: {n}, type: {k}}}" for n, k in sorted(guards.items()))]
    if found.code:
        lines += ["services:", *(f'  "{s}": {{code: "{f}"}}' for s, f in sorted(found.code.items()))]
    (root / policy.FILE).write_text("\n".join(lines) + "\n", "utf-8", newline="\n")


def _put(files: dict[str, bytes], root: Path) -> None:
    root.mkdir(parents=True)
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _rows(routes: list[dict], report: dict) -> list[dict]:
    rows = doors_of({**report, "routes": routes, "protected_routes": []})
    for row in rows:
        row["steps"] = [s["text"] for s in routes[row["routes"][0]]["steps"]]
        row["look"] = next((routes[i]["responsible"] for i in row["routes"] if routes[i]["responsible"]), None) \
            or {"file": row["file"], "line": row["line"]}
        for key in ("routes", "inner", "suggest", "id"):
            row.pop(key)
    return rows


def _changed_spot(door: dict, files: dict[str, bytes], lines: dict[str, set[int]]) -> dict:
    """The edited line to show: the one the engine blames, or else one inside the function that answers."""
    look, edited = door["look"], lines.get(door["file"], set())
    if look["line"] in lines.get(look["file"], ()):
        return look
    tree = parse(Checks._text(files.get(door["file"])) or "") if door["file"].endswith(".py") else None
    for node in tree.body if tree else []:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            if first <= door["line"] <= node.end_lineno and (inside := [n for n in edited if first <= n <= node.end_lineno]):
                return {"file": door["file"], "line": min(inside)}
    return look


def _names(tree: dict[str, bytes]) -> set[str]:
    text = b"\n".join(data for name, data in tree.items() if name.endswith(".py"))
    return {m.decode() for m in re.findall(rb"def[ \t]+(\w+)", text)}


def review(before: Path, after: Path, limit: int = 5_000_000, fail_on: str = "new") -> Review:
    """Compare two folders. fail_on "new" blocks only what this change opens, "any" also blocks old problems."""
    return review_files(collect(before.resolve())[0], collect(after.resolve())[0], limit, fail_on)


def review_files(old_files: dict[str, bytes], new_files: dict[str, bytes], limit: int = 5_000_000,
                 fail_on: str = "new") -> Review:
    with tempfile.TemporaryDirectory(prefix="moneypath-review-") as folder:
        old_root, new_root = Path(folder) / "before", Path(folder) / "after"
        _put(old_files, old_root)
        _put(new_files, new_root)
        changed = sorted(n for n in {*old_files, *new_files} if old_files.get(n) != new_files.get(n))
        old, new = discover(Project(old_root)), discover(Project(new_root))
        payouts, guards = _merge(old, new)
        own = policy.FILE in old_files
        if own:  # the project has its own rules, and the ones from before this change are kept
            rules = policy.load(Project(old_root))
            payouts, guards, limit = sorted(rules.functions), rules.guards, rules.max_amount
            if policy.FILE not in new_files:
                (new_root / policy.FILE).write_bytes(old_files[policy.FILE])
        apps_before, apps_now = old.problem != "no_app", new.problem != "no_app"
        if not new_files:
            return Review(PASSED, changed=changed, notes=["This project was removed."] if old_files else ["This folder is empty."])
        if not apps_now:
            if apps_before and payouts:
                return Review(BLOCKED, changed=changed, unread=[{
                    "message": "This project had an app that Jagrith could read, and after this change it does not", "file": "", "line": 0}])
            return Review(NOT_CHECKED, changed=changed, notes=["No FastAPI or Flask app and no AI tools were found, so nothing was checked."])
        if not payouts:
            return Review(NOT_CHECKED, changed=changed, notes=["No function that moves money was found, so nothing was checked."])
        if not own:
            _rules(old_root, old, new, payouts, guards, limit)
            _rules(new_root, new, old, payouts, guards, limit)

        if apps_before:
            earlier = to_dict(scan(old_root))
            known = {(i["message"], i["file"]) for i in earlier["issues"]}
            doors = {_spot(d): d for d in doors_of(earlier)}
            report = to_dict(diff(old_root, new_root))
            fresh, there = report["new_routes"], report["existing_routes"]
            closed = [_address(r) for r in report["closed_routes"]]
        else:
            known, report, there, closed, doors = set(), to_dict(scan(new_root)), [], [], {}
            fresh = report["routes"]
        out = Review(PASSED, changed=changed, notes=[n for n in new.notes if n not in old.notes])
        out.notes += report.get("policy_changes", [])
        gone = _names(old_files) - _names(new_files)
        for issue in report["issues"]:
            name = re.match(r"The payout function (\w+) was not found", issue["message"])
            if name and name[1] in gone and not own:
                out.notes.append(f"{name[1]} moved money before and is gone. If it only got a new name, make sure that Jagrith still lists it.")
            elif (issue["message"], issue["file"]) not in known and not (name and not own):
                out.unread.append(issue)
        out.opened, out.existing = [], _rows(there, report)
        lines = changed_lines(Project(old_root), Project(new_root))
        now = {_spot(d) for d in doors_of({**report, "routes": [*fresh, *there]})}
        for door in _rows(fresh, report):
            # The same address that is gone from its old file has only moved.
            past = doors.get(_spot(door)) or next((d for spot, d in doors.items() if d["address"] == door["address"] and spot not in now), None)
            door["is_new"] = past is None
            door["lost"] = [g for g in door["missing"] + door["unconfirmed"]
                            if past is None or g not in past["missing"] + past["unconfirmed"]]
            if past and past["status"] == door["status"] and not door["lost"]:
                out.existing.append(door)  # another way to a door that was just as open before
                continue
            door["look"] = _changed_spot(door, new_files, lines)
            out.opened.append(door)
        seen = {_spot(d) for d in out.opened}
        out.existing = [d for d in out.existing if _spot(d) not in seen]
        still = {d["address"] for d in [*out.opened, *out.existing]}
        out.closed = sorted(set(closed) - still - {""})
        old_risks = risks.find(Project(old_root), policy.load(Project(old_root)), list(doors.values())) if doors else []
        before_now = {(r["kind"], r["door"], r["file"]) for r in old_risks}
        out.risks = [r for r in risks.find(Project(new_root), policy.load(Project(new_root)), doors_of({**report, "routes": [*fresh, *there]})) if (r["kind"], r["door"], r["file"]) not in before_now]
        out.ways = len(now)
        if out.opened or out.unread or fail_on == "any" and out.existing:
            out.verdict = BLOCKED
        if out.opened:
            _suggest(out, new_files, payouts, guards, limit, own, Path(folder) / "fix")
        return out


def _spot(door: dict) -> tuple[str, str]:
    """Two services may have the same address, so an address alone does not say which door is meant."""
    return door["address"], door["file"]


def _address(route: dict) -> str:
    return next((s["label"].replace(" {?}", " ", 1) for s in route["steps"] if s["kind"] == "endpoint"), "")


def _suggest(out: Review, files: dict[str, bytes], payouts: list[str], guards: dict[str, str], limit: int, own: bool, work: Path) -> None:
    """A patch for the opened addresses only. Without one, the review is still complete."""
    checks = Checks(work)
    try:
        check = checks._new("change", "folder", dict(files), Counter())
        if not own:
            checks.rescan(check, payouts, guards, limit)
        spots = {_spot(d) for d in out.opened}
        wanted = [d["id"] for d in check.doors if _spot(d) in spots]
        checks.repair(check, wanted)
    except (CheckError, ToolError):
        return
    if check.files:
        out.patch = checks.whole_patch(check)
        after = {d["id"]: d["after"] for d in check.fix["doors"]}
        out.fixed = all(after.get(a, "SAFE") == "SAFE" for a in wanted)


__all__ = ["BLOCKED", "GUARDS", "LABEL", "NOT_CHECKED", "PASSED", "Review", "review", "review_files"]
