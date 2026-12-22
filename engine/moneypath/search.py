"""Breadth-first search over (place, guards collected so far).

Searching places alone would be wrong: if a guarded route reached a place first, a later
unguarded route to the same place would be skipped. Keeping the collected guards in the
state keeps both. The state space is finite, so cycles end by themselves.
"""
from __future__ import annotations

from collections import deque
from dataclasses import replace

from .builder import INTERNET
from .model import REQUIRED_GUARDS, SAFE, UNKNOWN, UNSAFE, Edge, Graph, Loc, Route, Step

CONFIG_SUFFIXES = (".yml", ".yaml", ".tf", ".tfvars", ".env")


def _is_new_edge(edge: Edge, before: dict[tuple, list[Edge]]) -> bool:
    """Old if the earlier version had the same edge with the same or weaker protection."""
    for old in before.get((edge.src, edge.dst, edge.kind), []):
        if (old.confirmed <= edge.confirmed
                and old.confirmed | old.maybe <= edge.confirmed | edge.maybe
                and (old.certain or not edge.certain)
                and (not old.needs or (edge.needs and edge.needs <= old.needs))):
            return False
    return True


def find_routes(graph: Graph, before: Graph | None = None) -> tuple[list[Route], list[Route], list[Route]]:
    """Returns (bad routes possible before too, bad routes needing the change, protected routes).

    Without `before`, every bad route is in the first list.
    """
    outgoing: dict[str, list[Edge]] = {}
    for edge in graph.edges:
        if edge.walk:
            outgoing.setdefault(edge.src, []).append(edge)
    earlier: dict[tuple, list[Edge]] = {}
    if before is not None:
        for edge in before.edges:
            earlier.setdefault((edge.src, edge.dst, edge.kind), []).append(edge)
    new_edges = {id(e) for e in graph.edges if before is not None and _is_new_edge(e, earlier)}
    labels = {next(iter(e.needs)): graph.nodes[e.dst].label for e in graph.edges if e.label == "holds"}

    empty: frozenset[str] = frozenset()
    # place, confirmed, unconfirmed, certain, first endpoint, who called this place, used something new
    start = (INTERNET, empty, empty, True, "", INTERNET, False)
    parent: dict[tuple, tuple | None] = {start: None}
    arrived: dict[tuple, tuple[Edge, str]] = {}
    queue = deque([start])
    ends: list[tuple] = []
    while queue:
        state = queue.popleft()
        place, confirmed, maybe, certain, origin, caller, changed = state
        if graph.nodes[place].kind == "action":
            ends.append(state)
            continue
        for edge in outgoing.get(place, []):
            sure, credential, fresh = certain and edge.certain, "", changed or id(edge) in new_edges
            if edge.needs:
                held = edge.needs & graph.holds.get(caller, empty)
                if not held:
                    if caller not in graph.holds_unknown:
                        continue  # the caller has no key for this door
                    sure = False
                else:
                    credential = labels.get(sorted(held)[0], "")
                    if before is not None and not edge.needs & before.holds.get(caller, empty):
                        fresh = True
            now = confirmed | edge.confirmed
            next_caller = caller
            if graph.nodes[edge.dst].kind != "action" and edge.label != "serves" and place != INTERNET:
                next_caller = graph.service_of[place]
            following = (edge.dst, now, (maybe | edge.maybe) - now, sure,
                         origin or (edge.dst if edge.dst.startswith("endpoint:") else ""), next_caller, fresh)
            if following not in parent:
                parent[following] = state
                arrived[following] = (edge, credential)
                queue.append(following)

    old_bad, new_bad, good = [], [], []
    for end in ends:
        lacking = set(REQUIRED_GUARDS) - end[1]
        missing = tuple(g for g in REQUIRED_GUARDS if g in lacking - end[2])
        unconfirmed = tuple(g for g in REQUIRED_GUARDS if g in lacking & end[2])
        steps: list[Step] = []
        state = end
        while state is not None:
            edge, credential = arrived.get(state, (None, ""))
            steps.insert(0, Step(graph.nodes[state[0]], edge, credential))
            state = parent[state]
        # The key opens the endpoint, so show it there and not on the step that follows.
        steps = [replace(s, credential=steps[i + 1].credential if i + 1 < len(steps) else "")
                 for i, s in enumerate(steps)]
        reasons = tuple(dict.fromkeys(s.edge.why_uncertain for s in steps if s.edge and not s.edge.certain))
        if not end[3] and not reasons:
            reasons = ("the caller's credentials are not known",)
        status = SAFE if not lacking else UNSAFE if end[3] and missing else UNKNOWN
        route = Route(status, tuple(steps), missing, unconfirmed, reasons)
        (good if status == SAFE else new_bad if end[6] else old_bad).append(route)
    return _tidy(old_bad), [r for r in _tidy(new_bad) if not _repeats(r, old_bad)], _tidy(good)


def _first(route: Route) -> str:
    return next(s.node.id for s in route.steps if s.node.kind != "internet")


def _repeats(route: Route, old: list[Route]) -> bool:
    places = [s.node.id for s in route.steps]
    return any(places == [s.node.id for s in o.steps] and o.status == route.status
               and set(route.missing) <= set(o.missing) for o in old)


def _tidy(routes: list[Route]) -> list[Route]:
    """Keep the shortest route per entry and payout; drop ones that another route already covers."""
    order = {UNSAFE: 0, UNKNOWN: 1, SAFE: 2}
    kept: list[Route] = []
    for route in sorted(routes, key=lambda r: (order[r.status], len(r.steps), r.key())):
        entry = next((s.node.id for s in route.steps if s.node.kind == "endpoint"), _first(route))
        covered = any(
            entry == next((s.node.id for s in k.steps if s.node.kind == "endpoint"), _first(k))
            and k.action == route.action
            and (k.status == UNSAFE or k.status == route.status)
            and set(route.missing) | set(route.unconfirmed) <= set(k.missing) | set(k.unconfirmed)
            for k in kept)
        if not covered:
            kept.append(route)
    return kept


def blame(route: Route, graph: Graph, changed: dict[str, set[int]] | None = None) -> Loc:
    """The one line to look at first."""
    spots: list[Loc] = [n.loc for n in route.notes]
    for step in route.steps[1:]:
        if step.credential:
            holder = next((e for e in graph.edges if e.label == "holds"
                           and graph.nodes[e.dst].label == step.credential
                           and e.src == f"service:{_caller(route, step, graph)}"), None)
            if holder:
                spots.append(holder.loc)
    middle = [loc for edge in route.edges[1:] for loc in (*edge.evidence, edge.loc)]
    front = [route.edges[0].loc]
    if changed:
        for loc in [*spots, *middle, *front]:
            if loc.line in changed.get(loc.file, ()):
                return loc
    for loc in [*(n.loc for n in route.notes), *middle]:
        if loc.file.endswith(CONFIG_SUFFIXES) and loc.line:
            return loc
    for step in route.steps[1:]:
        if step.node.kind == "endpoint" and step.edge:
            return step.edge.loc
    return front[0]


def _caller(route: Route, step: Step, graph: Graph) -> str:
    """The service that called the endpoint of this step."""
    for earlier in reversed(route.steps[: route.steps.index(step)]):
        if earlier.node.id in graph.service_of:
            return graph.service_of[earlier.node.id]
    return ""
