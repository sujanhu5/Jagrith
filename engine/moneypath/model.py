"""Plain data types shared by every part of the engine."""
from __future__ import annotations

from dataclasses import dataclass, field

SAFE, UNSAFE, UNKNOWN = "SAFE", "UNSAFE", "UNKNOWN"
AUTHENTICATION, AMOUNT_LIMIT, APPROVAL = "authentication", "amount_limit", "approval"
REQUIRED_GUARDS = (AUTHENTICATION, AMOUNT_LIMIT, APPROVAL)
SERVICE_KEY = "service_key"
GUARD_TYPES = REQUIRED_GUARDS + (SERVICE_KEY,)
GUARD_LABELS = {
    AUTHENTICATION: "authentication",
    AMOUNT_LIMIT: "amount limit",
    APPROVAL: "approval",
}

# How sure we are that a guard always runs and can really refuse.
NO, MAYBE, YES = 0, 1, 2


class ToolError(Exception):
    """MoneyPath could not run at all (exit code 2)."""


@dataclass(frozen=True, order=True)
class Loc:
    file: str
    line: int

    def __str__(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass(frozen=True, order=True)
class Node:
    id: str
    kind: str  # internet | service | credential | endpoint | action
    label: str


@dataclass(frozen=True, order=True)
class Note:
    """Why a claimed guard does not count."""

    guard: str
    reason: str
    loc: Loc


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: str  # "can reach" | "can use"
    loc: Loc
    label: str
    evidence: tuple[Loc, ...] = ()
    confirmed: frozenset[str] = frozenset()
    maybe: frozenset[str] = frozenset()
    certain: bool = True
    why_uncertain: str = ""
    # The caller must hold one of these credentials, or the edge is closed.
    needs: frozenset[str] = frozenset()
    notes: tuple[Note, ...] = ()
    # Informational edges are drawn but are not walked by the search.
    walk: bool = True
    ties: tuple[tuple[str, str], ...] = ()  # is the approval about the recipient and the amount?

    def sort_key(self) -> tuple:
        return (
            self.src, self.dst, self.kind, not self.certain, sorted(self.confirmed),
            sorted(self.maybe), sorted(self.needs), self.loc, self.label,
        )


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    issues: set[tuple[str, Loc]] = field(default_factory=set)
    info: set[str] = field(default_factory=set)
    holds: dict[str, frozenset[str]] = field(default_factory=dict)
    holds_unknown: set[str] = field(default_factory=set)
    service_of: dict[str, str] = field(default_factory=dict)

    def add_node(self, node: Node) -> None:
        self.nodes.setdefault(node.id, node)

    def finish(self) -> "Graph":
        """Sort everything so that the same input always gives the same output."""
        self.nodes = dict(sorted(self.nodes.items()))
        self.edges = sorted(set(self.edges), key=Edge.sort_key)
        return self


@dataclass(frozen=True)
class Step:
    node: Node
    edge: Edge | None  # the edge used to arrive here
    credential: str = ""


@dataclass(frozen=True)
class Route:
    status: str
    steps: tuple[Step, ...]
    missing: tuple[str, ...]
    unconfirmed: tuple[str, ...]
    uncertain: tuple[str, ...] = ()
    responsible: Loc | None = None

    @property
    def action(self) -> Node:
        return self.steps[-1].node

    @property
    def edges(self) -> tuple[Edge, ...]:
        return tuple(s.edge for s in self.steps if s.edge)

    @property
    def notes(self) -> tuple[Note, ...]:
        wanted = set(self.missing) | set(self.unconfirmed)
        found: list[Note] = []
        for edge in self.edges:
            for note in edge.notes:
                if note.guard in wanted and note not in found:
                    found.append(note)
        return tuple(found)

    @property
    def ties(self) -> dict[str, str]:
        """For the approval on this route: which paid values it is proven to be about."""
        out: dict[str, str] = {}
        for edge in self.edges:
            if "approval" in edge.confirmed:
                for name, state in edge.ties:
                    out[name] = "tied" if "tied" in (state, out.get(name)) else state
        return out

    def key(self) -> tuple:
        return (self.status, tuple(s.node.id for s in self.steps), self.missing, self.unconfirmed)
