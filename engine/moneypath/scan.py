"""The two questions MoneyPath answers: is this project safe, and what did a change do?"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import builder, policy
from .guards import rupees
from .model import SAFE, UNKNOWN, UNSAFE, Graph, Loc, Route, ToolError
from .project import Project
from .search import blame, find_routes

READ_SUFFIXES = (".py", ".yml", ".yaml", ".tf", ".tfvars", ".env")


@dataclass
class Result:
    status: str
    graph: Graph
    routes: list[Route]
    protected: list[Route]
    issues: list[tuple[str, Loc]]


@dataclass
class DiffResult(Result):
    new_routes: list[Route] = field(default_factory=list)
    existing_routes: list[Route] = field(default_factory=list)
    closed_routes: list[Route] = field(default_factory=list)
    before_status: str = SAFE
    changed_files: list[str] = field(default_factory=list)
    policy_changes: list[str] = field(default_factory=list)


def _status(routes: list[Route], issues) -> str:
    if any(r.status == UNSAFE for r in routes):
        return UNSAFE
    return UNKNOWN if routes or issues else SAFE


def _guarded(work):
    """Unexpected input must end as a clean tool error, never as SAFE."""
    try:
        return work()
    except RecursionError:
        raise ToolError("the project is nested too deeply to check") from None
    except OSError as error:
        raise ToolError(f"a file could not be read ({error.__class__.__name__})") from None


def scan(path: str | Path, rules: policy.Policy | None = None) -> Result:
    def work() -> Result:
        graph = builder.build(Project(path), rules)
        routes, _, protected = find_routes(graph)
        routes = [replace(r, responsible=blame(r, graph)) for r in routes]
        issues = sorted(graph.issues)
        return Result(_status(routes, issues), graph, routes, protected, issues)

    return _guarded(work)


def changed_lines(before: Project, after: Project) -> dict[str, set[int]]:
    """Lines in the new version that were added or edited."""
    names = set()
    for project in (before, after):
        for path in project.root.rglob("*"):
            if path.is_file() and (path.suffix in READ_SUFFIXES or path.name in (".env", "Dockerfile")) \
                    and not {".git", ".venv", "node_modules", "__pycache__"} & set(path.parts):
                names.add(project.rel(path))
    out: dict[str, set[int]] = {}
    for name in sorted(names):
        old = before.read(name).splitlines() if before.exists(name) else []
        new = after.read(name).splitlines() if after.exists(name) else []
        if old != new:
            lines: set[int] = set()
            for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
                if tag != "equal":
                    lines.update(range(j1 + 1, j2 + 1))
            out[name] = lines
    return out


def _policy_changes(old: policy.Policy, new: policy.Policy) -> list[str]:
    out = []
    if new.max_amount > old.max_amount:
        out.append(f"The policy limit was raised from {rupees(old.max_amount)} to {rupees(new.max_amount)}. "
                   f"This check still uses the lower one.")
    for payout in old.payouts:
        if (payout.function, payout.service, payout.live_when) not in {
                (p.function, p.service, p.live_when) for p in new.payouts}:
            out.append(f"The payout rule for {payout.function} was removed or edited. "
                       f"This check still uses the old one as well.")
    for host in sorted(set(old.hosts) - set(new.hosts)):
        out.append(f"The payout host {host} was removed. This check still uses it.")
    for name in sorted(set(old.guards) - set(new.guards)):
        out.append(f"{name} is no longer listed as a guard.")
    return out


def diff(before_path: str | Path, after_path: str | Path) -> DiffResult:
    def work() -> DiffResult:
        before, after = Project(before_path), Project(after_path)
        old_policy, new_policy = policy.load(before), policy.load(after)
        rules = policy.strictest(old_policy, new_policy)
        old_graph, graph = builder.build(before, policy.strictest(new_policy, old_policy)), builder.build(after, rules)
        old_routes, _, _ = find_routes(old_graph)
        existing, new, protected = find_routes(graph, old_graph)
        lines = changed_lines(before, after)
        new = [replace(r, responsible=blame(r, graph, lines)) for r in new]
        existing = [replace(r, responsible=blame(r, graph)) for r in existing]
        routes = new + existing
        now = {r.key()[1:] for r in routes}
        issues = sorted(graph.issues)
        return DiffResult(
            _status(routes, issues), graph, routes, protected, issues, new, existing,
            [r for r in old_routes if r.key()[1:] not in now],
            _status(old_routes, old_graph.issues), sorted(lines), _policy_changes(old_policy, new_policy))

    return _guarded(work)
