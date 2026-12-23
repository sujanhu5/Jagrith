"""Plain-language explanations from fixed templates. No AI and no key is needed."""
from __future__ import annotations

from .model import GUARD_LABELS, UNSAFE, Route

ADVICE = {
    "authentication": "make the caller log in before this point",
    "amount_limit": "refuse amounts above the limit before this point",
    "approval": "check for an approval of this exact payout before this point",
}


def join(words: list[str], last: str = "and") -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + f" {last} " + words[-1] if words else ""


def step_text(route: Route, index: int) -> str:
    step = route.steps[index]
    if step.edge is None:
        return "A stranger on the internet starts here."
    before, kind = route.steps[index - 1].node, step.node.kind
    if kind == "service":
        verb = "is open to the internet" if before.kind == "internet" else f"can be called by {before.label}"
        return f"{step.node.label} {verb}."
    if kind == "agent":
        return "An AI agent reads text that a stranger wrote, such as an email or a ticket."
    if kind == "endpoint" and before.kind == "agent":
        return f"That text can talk the AI into calling its tool {step.node.label.split(' ', 1)[1]}."
    if kind == "endpoint":
        if step.edge.label == "serves":
            text = f"It answers {step.node.label}."
        else:
            text = f"That code calls {step.node.label} on {step.node.id.split(' ')[0].removeprefix('endpoint:')}."
        if step.credential:
            text += f" The door opens because the caller holds the key {step.credential}."
        return text
    return f"{step.node.label.split(' (')[0]} runs, and money leaves."


def title(route: Route) -> str:
    entry = next((s.node.label for s in route.steps if s.node.kind == "service"), "the internet")
    tool = next((s.node.label.split(" ", 1)[1] for i, s in enumerate(route.steps) if s.node.kind == "endpoint" and route.steps[i - 1].node.kind == "agent"), "")
    entry = f"the AI tool {tool}" if tool else entry
    if route.status == UNSAFE:
        lacking = join([GUARD_LABELS[g] for g in route.missing], "or")
        return f"Money can leave through {entry} without {lacking}"
    return f"MoneyPath cannot confirm that the route through {entry} is protected"


def summary(route: Route) -> str:
    parts = []
    if route.missing:
        parts.append(f"Nothing on this route enforces {join([GUARD_LABELS[g] for g in route.missing])}.")
    if route.unconfirmed:
        parts.append(f"The {join([GUARD_LABELS[g] for g in route.unconfirmed])} on this route could not be confirmed "
                     f"in the code.")
    for note in route.notes:
        parts.append(f"A claimed {GUARD_LABELS[note.guard]} check does not count: {note.reason} ({note.loc}).")
    for reason in route.uncertain:
        parts.append(f"Part of the route is uncertain: {reason}.")
    return " ".join(parts)


def advice(route: Route) -> str:
    lacking = [*route.missing, *route.unconfirmed]
    return f"Close the route at {route.responsible}, or {join([ADVICE[g] for g in lacking])}."


def weak_approvals(protected: list[Route]) -> list[str]:
    """Routes that pass, but where the approval is not proven to be about who and how much is paid."""
    out = []
    for route in protected:
        loose = [name for name, state in sorted(route.ties.items()) if state != "tied"]
        if loose:
            entry = next((s for s in route.steps if s.node.kind == "endpoint"), route.steps[-1])
            where = next(e.loc for e in route.edges if e.ties)
            out.append(f"On {entry.node.id.removeprefix('endpoint:')}, nothing shows that the approval is about the "
                       f"{join(loose)} that is paid. Someone could get one payout approved and send another ({where}).")
    return sorted(set(out))
