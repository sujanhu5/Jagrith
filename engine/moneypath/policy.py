"""Reads moneypath.yaml: where money leaves, and which functions claim to be guards."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import yamlload
from .model import GUARD_TYPES, Loc, ToolError
from .project import Project

FILE = "moneypath.yaml"
KNOWN_KEYS = {"version", "payouts", "payout_hosts", "max_amount_paise", "guards", "services"}


@dataclass(frozen=True)
class Payout:
    function: str
    service: str | None
    live_when: tuple[tuple[str, str], ...]
    loc: Loc


@dataclass
class Policy:
    payouts: list[Payout] = field(default_factory=list)
    hosts: dict[str, Loc] = field(default_factory=dict)
    guards: dict[str, str] = field(default_factory=dict)
    guard_locs: dict[str, Loc] = field(default_factory=dict)
    max_amount: int = 0
    max_amount_loc: Loc = Loc(FILE, 1)
    code: dict[str, str] = field(default_factory=dict)

    @property
    def functions(self) -> set[str]:
        return {p.function for p in self.payouts}


def _text(value: object) -> str:
    # YAML reads `true` as a boolean; settings are always compared as text.
    return str(value).lower() if isinstance(value, bool) else str(value)


def load(project: Project) -> Policy:
    if not project.exists(FILE):
        raise ToolError(f"{FILE} was not found, so MoneyPath does not know where money leaves")
    data = yamlload.load(project.read(FILE), FILE)
    unknown = sorted(str(k) for k in set(data) - KNOWN_KEYS)
    if unknown:
        raise ToolError(f"{FILE}: unknown setting {', '.join(unknown)}")
    if data.get("version") != 1:
        raise ToolError(f"{FILE}: version must be 1")
    policy = Policy()

    payouts = data.get("payouts") or []
    if not isinstance(payouts, list):
        raise ToolError(f"{FILE}: payouts must be a list")
    for item in payouts:
        if not isinstance(item, dict) or not isinstance(item.get("function"), str):
            raise ToolError(f"{FILE}: every payout needs a function name")
        live = item.get("live_when") or {}
        if not isinstance(live, dict):
            raise ToolError(f"{FILE}: live_when must be a mapping")
        policy.payouts.append(Payout(
            item["function"], item.get("service"),
            tuple(sorted((str(k), _text(v)) for k, v in live.items())), Loc(FILE, item.line),
        ))
    hosts = data.get("payout_hosts") or []
    if not isinstance(hosts, list):
        raise ToolError(f"{FILE}: payout_hosts must be a list")
    for host, line in zip(hosts, getattr(hosts, "lines", [])):
        policy.hosts[str(host).lower()] = Loc(FILE, line)
    if not policy.payouts and not policy.hosts:
        raise ToolError(f"{FILE}: list at least one payout function or payout host")

    limit = data.get("max_amount_paise")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ToolError(f"{FILE}: max_amount_paise must be a whole number of paise above zero")
    policy.max_amount = limit
    policy.max_amount_loc = Loc(FILE, data.lines["max_amount_paise"])

    guards = data.get("guards") or []
    if not isinstance(guards, list):
        raise ToolError(f"{FILE}: guards must be a list")
    for item in guards:
        if not isinstance(item, dict) or item.get("type") not in GUARD_TYPES or not item.get("function"):
            raise ToolError(f"{FILE}: every guard needs a function and a type from {', '.join(GUARD_TYPES)}")
        policy.guards[str(item["function"])] = item["type"]
        policy.guard_locs[str(item["function"])] = Loc(FILE, item.line)

    services = data.get("services") or {}
    if not isinstance(services, dict):
        raise ToolError(f"{FILE}: services must be a mapping")
    for name, item in services.items():
        if not isinstance(item, dict) or not isinstance(item.get("code"), str):
            raise ToolError(f"{FILE}: services.{name} needs a code folder")
        policy.code[str(name)] = item["code"]
    return policy


def strictest(before: Policy, after: Policy) -> Policy:
    """A change may not loosen the rules it is judged by.

    Payouts known to either version count, and the lower amount limit wins.
    """
    merged = Policy(
        payouts=list(after.payouts), hosts=dict(after.hosts), guards=dict(after.guards),
        guard_locs=dict(after.guard_locs), max_amount=after.max_amount,
        max_amount_loc=after.max_amount_loc, code=dict(after.code),
    )
    known = {(p.function, p.service, p.live_when) for p in after.payouts}
    merged.payouts += [p for p in before.payouts if (p.function, p.service, p.live_when) not in known]
    for host, loc in before.hosts.items():
        merged.hosts.setdefault(host, loc)
    merged.max_amount = min(before.max_amount, after.max_amount)
    return merged
