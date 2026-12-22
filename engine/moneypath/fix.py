"""Suggests a fix, tries it on a temporary copy, and scans again before calling it verified."""
from __future__ import annotations

import difflib
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .model import SAFE, ToolError
from .project import Project
from .scan import DiffResult, Result, diff, scan

MAX_TRIES = 24
_IGNORE = shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "__pycache__")


@dataclass
class Fix:
    description: str
    files: dict[str, str | None]  # new content for each file; None deletes it
    patch: str
    verified: bool = False
    result_after: str = ""

    def to_dict(self) -> dict:
        return {"description": self.description, "patch": self.patch, "verified": self.verified,
                "result_after": self.result_after, "files": sorted(self.files)}


def apply(files: dict[str, str | None], folder: Path) -> None:
    root = folder.resolve()
    for name, content in files.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ToolError("a fix may only touch files inside the project")
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, "utf-8", newline="\n")


def _patch(name: str, old: str, new: str) -> str:
    return "".join(
        line if line.endswith("\n") else line + "\n"
        for line in difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{name}", f"b/{name}", n=1))


def _reverts(before: Project, after: Project, result: DiffResult) -> list[Fix]:
    """Undo one edited spot at a time, nearest to the responsible line first."""
    ranked: list[tuple[tuple, Fix]] = []
    blamed = [r.responsible for r in result.new_routes if r.responsible]
    everything: dict[str, str | None] = {}
    whole_patch = ""
    for name in result.changed_files:
        old = before.read(name) if before.exists(name) else None
        new = after.read(name) if after.exists(name) else None
        everything[name] = old
        patch = _patch(name, new or "", old or "")
        whole_patch += patch
        ranked.append(((2, name, 0), Fix(f"Undo the change to {name}.", {name: old}, patch)))
        if old is None or new is None:
            continue
        a, b = old.splitlines(True), new.splitlines(True)
        spots = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        for _, i1, i2, j1, j2 in spots:
            text = "".join(b[:j1] + a[i1:i2] + b[j2:])
            near = any(loc.file == name and j1 + 1 <= loc.line <= max(j2, j1 + 1) for loc in blamed)
            if j2 == j1 + 1 and i2 == i1 + 1:
                what = f"Change line {j1 + 1} of {name} back to: {a[i1].strip()}"
            elif i1 == i2:
                what = f"Remove the new lines at line {j1 + 1} of {name}."
            else:
                what = f"Put back the earlier lines at line {j1 + 1} of {name}."
            ranked.append(((0 if near else 1, name, j1), Fix(what, {name: text}, _patch(name, new, text))))
    if everything:
        ranked.append(((3, "", 0), Fix("Undo the whole change.", everything, whole_patch)))
    return [fix for _, fix in sorted(ranked, key=lambda item: item[0])]


def _close_ports(after: Project, result: Result) -> list[Fix]:
    """Without an earlier version: take the entry service off the public internet."""
    out = []
    for route in result.routes:
        loc, service = route.edges[0].loc, route.steps[1].node.label
        if not loc.file.endswith((".yml", ".yaml")):
            continue
        old = after.read(loc.file)
        lines = old.splitlines(True)
        line = re.sub(r"(-\s*[\"']?)(?:0\.0\.0\.0:)?(\d+:\d+)", r"\g<1>127.0.0.1:\2", lines[loc.line - 1], count=1)
        if line == lines[loc.line - 1]:
            continue
        new = "".join([*lines[: loc.line - 1], line, *lines[loc.line:]])
        out.append(Fix(f"Take {service} off the public internet: open its port on this computer only. "
                       f"Do this only if outsiders do not need {service}.", {loc.file: new},
                       _patch(loc.file, old, new)))
    return out


def suggest(after_path: str | Path, result: Result, before_path: str | Path | None = None) -> Fix | None:
    """The first candidate that a fresh scan proves, or else the best unproven one."""
    if result.status == SAFE:
        return None
    after = Project(after_path)
    is_diff = isinstance(result, DiffResult) and before_path is not None
    options = (_reverts(Project(before_path), after, result) if is_diff else []) + _close_ports(after, result)
    for option in options[:MAX_TRIES]:
        with tempfile.TemporaryDirectory(prefix="moneypath-") as folder:
            copy = Path(folder) / "project"
            shutil.copytree(after.root, copy, ignore=_IGNORE, symlinks=True)
            apply(option.files, copy)
            try:
                again = diff(before_path, copy) if is_diff else scan(copy)
            except ToolError:
                continue
            option.result_after = again.status
            if again.status == SAFE:
                option.verified = True
                return option
    return options[0] if options else None
