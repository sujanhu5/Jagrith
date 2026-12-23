"""Joins config, code and policy into one graph of who can reach what."""
from __future__ import annotations

import ast
import re
from urllib.parse import urlsplit

from . import agents, compose, kubernetes, terraform
from . import policy as policy_file
from .flow import Endpoint, Flow, Sink
from .model import (AUTHENTICATION, GUARD_LABELS, MAYBE, NO, REQUIRED_GUARDS, SERVICE_KEY, YES, Edge, Graph, Loc, Node, ToolError)
from .policy import Payout, Policy
from .project import Project
from .pycode import CONFIG_HOLE, HOLE, Code, Scope, hidden
from .services import Service

INTERNET = "internet"
# Well-known data stores, message brokers and test mail boxes. They answer requests but do not call other services.
PASSIVE_IMAGES = {"postgres", "mysql", "mariadb", "redis", "mongo", "memcached", "valkey",
                  "activemq", "rabbitmq", "kafka", "cp-kafka", "zookeeper", "nats", "elasticsearch", "mailhog", "mailpit"}
SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL", re.I)


def _services(project: Project) -> tuple[dict[str, Service], set, set[str]]:
    services, issues = compose.load(project)
    cloud, cloud_issues, info = terraform.load(project)
    for name, extra in cloud.items():
        if name in services:
            base = services[name]
            base.exposures += extra.exposures
            base.allowed_from |= extra.allowed_from
            base.env.update(extra.env)
        else:
            services[name] = extra
            if not extra.env:
                extra.env_incomplete = "its settings are not in the project"
    cluster, cluster_issues, cluster_info = kubernetes.load(project)
    for name, extra in cluster.items():
        if name in services:  # the same service described twice, such as Compose for laptops
            extra.name = name = f"{name} (kubernetes)"
        services[name] = extra
    if not services:
        raise ToolError("no services were found: MoneyPath needs Docker Compose, Kubernetes or Terraform files")
    return dict(sorted(services.items())), issues | cloud_issues | cluster_issues, info | cluster_info


def _code_default(code: Code, name: str) -> object:
    """The value used by os.environ.get(name, default) when the setting is absent."""
    for module in code.modules.values():
        for node in module.nodes:
            if isinstance(node, ast.Call) and len(node.args) == 2 and isinstance(node.args[0], ast.Constant) \
                    and node.args[0].value == name:
                return Scope(code, module).eval(node.args[1])
    return None


def _live(payout: Payout, service: Service, code: Code) -> tuple[int, tuple[Loc, ...]]:
    """Does this function move real money when it runs in this service?"""
    if payout.service and payout.service != service.name:
        return NO, ()
    level, evidence = YES, []
    for key, wanted in payout.live_when:
        setting = service.env.get(key)
        value = setting.value if setting else (None if service.env_incomplete else _code_default(code, key))
        if setting:
            evidence.append(setting.loc)
        if not isinstance(value, (str, int)) or hidden(value):
            level = min(level, MAYBE)
        elif str(value).strip().lower() != wanted.strip().lower():
            return NO, ()
    return level, tuple(evidence)


def _mentions(code: Code, name: str) -> tuple[bool, bool]:
    """(defined here, mentioned here)"""
    defined = mentioned = False
    if "." in name:  # Class.method: only the method itself counts, because its short name says too little
        owner, _, method = name.rpartition(".")
        return any(isinstance(node, ast.ClassDef) and node.name == owner and any(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == method for n in node.body)
            for module in code.modules.values() for node in module.nodes), False
    for module in code.modules.values():
        for node in module.nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                defined = True
            elif isinstance(node, ast.alias) and node.name.rsplit(".", 1)[-1] == name:
                mentioned = True
            elif isinstance(node, ast.Attribute) and node.attr == name:
                mentioned = True
    return defined, mentioned


def _reach(a: Service, b: Service) -> int:
    """Can service a open a connection to service b?"""
    if a.name == b.name:
        return YES
    if a.networks and b.networks and ("*" in a.networks | b.networks or a.networks & b.networks):
        return YES
    if "*" in b.allowed_from or a.name in b.allowed_from:
        return YES
    return MAYBE if b.firewall_unknown and not b.networks else NO


def _path_matches(called: str, template: str) -> bool:
    called = called.split("?")[0].split("#")[0]
    pattern = ""
    for piece in re.split(r"(\{[^}]*\}|[\x00\x01])", template.rstrip("/") or "/"):
        if piece.startswith("{"):
            pattern += ".+" if ":path" in piece else "[^/]+"
        else:
            pattern += ".*" if piece in (HOLE, CONFIG_HOLE) else re.escape(piece)
    target = called.rstrip("/") or "/"
    if HOLE not in target and CONFIG_HOLE not in target:
        return re.fullmatch(pattern, target) is not None
    # Compare piece by piece: an unknown piece can be anything, including several segments.
    wild = "".join(".*" if c in (HOLE, CONFIG_HOLE) else re.escape(c) for c in target)
    sample = re.sub(r"\{[^}]*\}|[\x00\x01]", "x", template.rstrip("/") or "/")
    if re.fullmatch(wild, sample):
        return True
    return re.fullmatch(pattern, re.sub(r"[\x00\x01]", "x", target)) is not None


def build(project: Project, policy: Policy | None = None) -> Graph:
    policy = policy or policy_file.load(project)
    graph = Graph()
    graph.add_node(Node(INTERNET, "internet", "Internet"))
    services, issues, info = _services(project)
    graph.issues |= issues
    graph.info |= info

    for name in sorted(set(policy.code) - set(services)):
        raise ToolError(f"{policy_file.FILE}: services.{name} is not in the Compose, Kubernetes or Terraform files")

    codes: dict[str, Code] = {}
    endpoints: dict[str, list[Endpoint]] = {}
    flows: dict[str, Flow] = {}
    live: dict[str, dict[str, tuple[int, tuple[Loc, ...]]]] = {}
    seen_payouts: set[str] = set()
    read: dict[tuple, Code] = {}
    followed: dict[tuple, tuple[Flow, list[Endpoint]]] = {}

    for name, service in services.items():
        folder = policy.code.get(name.removesuffix(" (kubernetes)"), service.code)
        graph.add_node(Node(f"service:{name}", "service", name))
        graph.holds[name] = frozenset(
            s.identity for s in [*service.env.values(), *service.secrets.values()])
        if service.env_incomplete:
            graph.holds_unknown.add(name)
        if folder is None or not project.find(folder, ".py"):
            endpoints[name] = []
            continue
        service.code = folder
        # Several services often run the same code with the same settings, so read it once.
        same = (folder, tuple(sorted(service.env.items())), tuple(sorted(service.secrets.items())),
                bool(service.env_incomplete))
        code = codes[name] = read.get(same) or read.setdefault(same, Code(project, service))
        live[name] = {}
        for payout in policy.payouts:
            defined, mentioned = _mentions(code, payout.function)
            if defined and (payout.service in (None, name)):
                seen_payouts.add(payout.function)
            if defined or mentioned:
                level, evidence = _live(payout, service, code)
                old = live[name].get(payout.function, (NO, ()))
                live[name][payout.function] = max(old, (level, evidence), key=lambda x: x[0])
                if level and mentioned and not defined:
                    seen_payouts.add(payout.function)
        known = (same, tuple(sorted(live[name].items())))
        if known not in followed:
            flow = Flow(code, policy, live[name])
            followed[known] = flow, flow.endpoints()
        flows[name], endpoints[name] = followed[known]

    for payout in policy.payouts:
        if payout.function not in seen_payouts:
            graph.issues.add((f"The payout function {payout.function} was not found in the code, "
                              f"so its routes cannot be checked", payout.loc))
        if payout.service and payout.service not in services:
            graph.issues.add((f"The payout service {payout.service} was not found", payout.loc))

    ids = {(name, e.method, e.path): f"endpoint:{name} {e.method} {_show(e.path)}"
           for name, found in endpoints.items() for e in found}
    for (name, method, path), node_id in ids.items():
        graph.add_node(Node(node_id, "endpoint", f"{method} {_show(path)}"))
        graph.service_of[node_id] = name
    for name, found in endpoints.items():
        graph.service_of[f"service:{name}"] = name
        for e in found:
            if e.method != agents.METHOD:
                graph.edges.append(Edge(f"service:{name}", ids[name, e.method, e.path], "can reach", e.loc, "serves"))
        _tools(graph, name, services[name], [e for e in found if e.method == agents.METHOD], codes.get(name), ids)

    # Who the internet can talk to.
    for name, service in services.items():
        for exposure in service.exposures:
            graph.edges.append(Edge(
                INTERNET, f"service:{name}", "can reach", exposure.loc, "is open to the internet",
                certain=exposure.certain, why_uncertain=exposure.why))

    # Services MoneyPath cannot follow: anything they can connect to, they may call.
    for name, service in services.items():
        if endpoints[name] or (name in flows and flows[name].has_app):
            continue
        why = (f"{name} has no FastAPI or Flask endpoints or AI tools that MoneyPath can read" if name in codes
               else f"{name} has no source code that MoneyPath can read")
        for payout, (level, _) in sorted(live.get(name, {}).items()):
            if level:
                node = Node(f"action:{name}.{payout}", "action", f"{payout} (money leaves)")
                graph.add_node(node)
                graph.edges.append(Edge(f"service:{name}", node.id, "can use", service.loc, "may run the payout",
                                        certain=False, why_uncertain=why))
        image = service.image.rsplit("/", 1)[-1].split(":")[0].split("@")[0]
        if image in PASSIVE_IMAGES:
            continue
        for other in services.values():
            if other.name != name and _reach(service, other):
                graph.edges.append(Edge(
                    f"service:{name}", f"service:{other.name}", "can reach", service.loc, "may call", certain=False,
                    why_uncertain=why))

    needed: dict[str, set[str]] = {}
    for name, flow in flows.items():
        for e in endpoints[name]:
            src = ids[name, e.method, e.path]
            for sink in flow.follow(e):
                for edge in _edges(src, sink, services[name], services, endpoints, ids, live, policy, graph):
                    graph.edges.append(edge)
                    if edge.needs:
                        needed.setdefault(src, set()).update(edge.needs)
        graph.issues |= flow.issues | codes[name].issues

    if seen_payouts and not any(graph.nodes[e.dst].kind == "action" for e in graph.edges) \
            and not any(flow.follow(e) for flow in flows.values() for e in flow.unserved):
        # Nothing at all leads to the money. A gap in what MoneyPath can read is likelier than a safe system.
        for payout in policy.payouts:
            graph.issues.add((f"No web address was found that leads to {payout.function}, and no AI tool, "
                              f"so MoneyPath may not understand how this code is put together", payout.loc))
    _credentials(graph, services, needed)
    return graph.finish()


def _tools(graph: Graph, name: str, service: Service, tools: list[Endpoint], code: Code | None, ids: dict) -> None:
    """Text written by a stranger reaches the AI agent, and the agent may call any tool it was given."""
    if not tools or code is None:
        return
    first = min(t.loc for t in tools)
    agent = Node(f"agent:{name}", "agent", "AI agent")
    graph.add_node(agent)
    graph.service_of[agent.id] = name
    graph.edges.append(Edge(INTERNET, agent.id, "can reach", first, "writes text that it reads"))
    # The agent uses its own access, so a login stops nobody here. It matters when strangers can call the tools directly.
    level = agents.login(code) if service.exposures else YES
    for tool in tools:
        graph.edges.append(Edge(agent.id, ids[name, tool.method, tool.path], "can use", tool.loc, "offers",
                                confirmed=frozenset({AUTHENTICATION}) if level == YES else frozenset()))


def _show(path: str) -> str:
    return path.replace(HOLE, "{?}").replace(CONFIG_HOLE, "{?}")


def _edges(src: str, sink: Sink, service: Service, services: dict[str, Service], endpoints, ids, live,
           policy: Policy, graph: Graph) -> list[Edge]:
    confirmed = frozenset(g for g in REQUIRED_GUARDS if sink.levels[g] == YES)
    maybe = frozenset(g for g in REQUIRED_GUARDS if sink.levels[g] == MAYBE)
    certain, why, needs = sink.certain, sink.why, frozenset()
    if sink.levels[SERVICE_KEY] == YES and sink.keys:
        needs = frozenset(k.identity for k in sink.keys)
    elif sink.levels[SERVICE_KEY] != NO:
        certain, why = False, "the service key check could not be confirmed"

    def edge(dst: str, label: str, sure: bool = True, reason: str = "", kind: str = "can reach") -> Edge:
        evidence = (*sink.evidence, sink.loc)
        return Edge(src, dst, kind, evidence[0] if sink.kind == "http" else sink.loc, label, evidence,
                    confirmed, maybe, certain and sure, why if not certain else reason, needs, sink.notes,
                    ties=sink.ties)

    def action(name: str, label: str) -> str:
        node = Node(f"action:{name}", "action", label)
        graph.add_node(node)
        return node.id

    if sink.kind == "payout":
        return [edge(action(f"{service.name}.{sink.name}", f"{sink.name} (money leaves)"), "runs the payout",
                     kind="can use")]
    if sink.kind == "dynamic":
        return [edge(action(f"{service.name}.{name}", f"{name} (money leaves)"), "may run the payout", False,
                     "this code picks a function by name while running", "can use")
                for name, (level, _) in sorted(live[service.name].items()) if level]

    url = sink.url if isinstance(sink.url, str) else HOLE
    match = re.match(r"^[A-Za-z]*://([^/?#]*)(.*)$", url, re.S)
    host, path = (match[1], match[2]) if match else (HOLE, HOLE)
    if not match and sink.own_host and re.match(f"^[{HOLE}{CONFIG_HOLE}]/", url):
        # f"{url}/health" for a url from the project's own list. A caller could cut the end off with "?", so only then.
        path = url
    found: list[Edge] = []
    if HOLE in host or CONFIG_HOLE in host:
        reason = ("the address of this call is chosen while running" if HOLE in host
                  else "the address of this call is set outside the project")
        targets = [(s, False, reason) for s in services.values() if s.name != service.name and _reach(service, s)]
        path = path or HOLE
        if policy.hosts and sink.method != "GET":
            for bank in sorted(policy.hosts):
                found.append(edge(action(bank, f"{bank} (money leaves)"), "may pay through", False, reason, "can use"))
    else:
        name = (urlsplit(f"//{host}").hostname or "").lower()
        for bank in sorted(policy.hosts):
            if (name == bank or name.endswith("." + bank)) and sink.method != "GET":
                found.append(edge(action(bank, f"{bank} (money leaves)"), "pays through", kind="can use"))
        targets = []
        for other in services.values():
            local = other.name == service.name and name in ("localhost", "127.0.0.1")
            if local or name in {a.lower() for a in other.aliases}:
                if reach := _reach(service, other):
                    targets.append((other, reach == YES, "" if reach == YES else "the firewall rules are not known"))
    for other, sure, reason in targets:
        if not endpoints[other.name]:
            found.append(edge(f"service:{other.name}", "calls", sure, reason))
        for e in endpoints[other.name]:
            if e.method in ("WEBSOCKET", agents.METHOD) or (sink.method not in ("ANY", e.method) and e.method != "ANY"):
                continue
            if _path_matches(path or "/", e.path):
                found.append(edge(ids[other.name, e.method, e.path], "calls", sure, reason))
    return found


def _credentials(graph: Graph, services: dict[str, Service], needed: dict[str, set[str]]) -> None:
    """Draws credentials, who holds them and what they unlock. Values are never shown."""
    names: dict[str, set[str]] = {}
    holders: dict[str, list[tuple[str, Loc]]] = {}
    for service in services.values():
        for key, setting in [*service.env.items(), *service.secrets.items()]:
            names.setdefault(setting.identity, set()).add(setting.source or key)
            holders.setdefault(setting.identity, []).append((service.name, setting.loc))
    for identity in sorted(set().union(*needed.values()) if needed else ()):
        label = sorted(names.get(identity, {"credential"}))[0]
        node = Node(f"credential:{label}", "credential", label)
        graph.add_node(node)
        for name, loc in holders.get(identity, []):
            graph.edges.append(Edge(f"service:{name}", node.id, "can use", loc, "holds",
                                    needs=frozenset({identity}), walk=False))
        for endpoint, wanted in needed.items():
            if identity in wanted:
                loc = next(e.loc for e in graph.edges if e.dst == endpoint and e.label == "serves")
                graph.edges.append(Edge(node.id, endpoint, "can use", loc, "unlocks", walk=False))
