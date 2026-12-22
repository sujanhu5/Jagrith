"""Reads plain Kubernetes manifests into services.

Understood: Deployment, StatefulSet, DaemonSet, Pod, Service, Ingress, NetworkPolicy (who may come in),
ConfigMap, Secret (names only are used) and Namespace. Helm charts, Kustomize overlays, Gateway API and
service-mesh routing are reported as unsupported, which gives UNKNOWN instead of a false SAFE.

Kubernetes keeps secrets per namespace, so teams copy them. The same secret name and key in two namespaces
is therefore treated as the same credential. Assuming they differ could hide an open door.
"""
from __future__ import annotations

import posixpath
import re

from . import yamlload
from .compose import BASES
from .model import Loc, ToolError
from .policy import FILE as POLICY_FILE
from .project import Project
from .services import Exposure, Service, Setting
from .terraform import _is_public

WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "Pod", "ReplicaSet"}
UNSUPPORTED = {"HTTPRoute", "TCPRoute", "GRPCRoute", "VirtualService", "IngressRoute", "HTTPProxy",
               "AuthorizationPolicy", "CiliumNetworkPolicy", "Rollout"}


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


def _line(node: object, key: object = None, default: int = 1) -> int:
    if key is not None and hasattr(node, "lines") and isinstance(node, dict):
        return node.lines.get(key, node.line)
    return getattr(node, "line", default)


def _matches(selector: dict, labels: dict) -> bool | None:
    """Kubernetes label selector. None: it uses rules MoneyPath does not read."""
    if selector.get("matchExpressions"):
        return None
    wanted = _dict(selector.get("matchLabels"))
    return all(str(labels.get(k)) == str(v) for k, v in wanted.items())


class _Object:
    def __init__(self, body: dict, file: str):
        self.body, self.file = body, file
        meta = _dict(body.get("metadata"))
        self.kind, self.name = str(body["kind"]), str(meta.get("name", ""))
        self.namespace = str(meta.get("namespace") or "default")
        self.labels = _dict(meta.get("labels"))
        self.annotations = _dict(meta.get("annotations"))
        self.spec = _dict(body.get("spec"))
        self.loc = Loc(file, _line(body))


def _objects(project: Project) -> tuple[list[_Object], set[tuple[str, Loc]]]:
    found: list[_Object] = []
    issues: set[tuple[str, Loc]] = set()
    for file in sorted(project.find(".", ".yaml") + project.find(".", ".yml")):
        name = posixpath.basename(file)
        if file.startswith(".github/") or name == POLICY_FILE or name in BASES or ".override." in name:
            continue
        text = project.read(file)
        if name == "Chart.yaml":
            issues.add(("Helm charts are not supported. Render the chart to plain files and check those", Loc(file, 1)))
            continue
        if "apiVersion" not in text or "kind" not in text:
            continue
        if "{{" in text:
            issues.add(("This file is a template. Render it to a plain file and check that", Loc(file, 1)))
            continue
        try:
            documents = yamlload.load_all(text, file)
        except ToolError as error:
            issues.add((str(error), Loc(file, 1)))
            continue
        pending = list(documents)
        while pending:
            body = pending.pop(0)
            kind = body.get("kind")
            if not isinstance(kind, str) or "apiVersion" not in body:
                continue
            if kind == "List":
                pending += [i for i in _list(body.get("items")) if isinstance(i, dict)]
            elif kind == "Kustomization":
                extra = sorted(set(body) - {"apiVersion", "kind", "resources", "metadata"})
                if extra:
                    issues.add((f"Kustomize {', '.join(map(str, extra))} is not supported. Render it to plain files",
                                Loc(file, _line(body, extra[0]))))
            else:
                found.append(_Object(body, file))
    return found, issues


def load(project: Project) -> tuple[dict[str, Service], set[tuple[str, Loc]], set[str]]:
    objects, issues = _objects(project)
    by_kind: dict[str, list[_Object]] = {}
    for item in objects:
        by_kind.setdefault(item.kind, []).append(item)
        if item.kind in UNSUPPORTED:
            issues.add((f"Kubernetes {item.kind} can change who reaches a service but is not supported", item.loc))
    workloads = [w for kind in sorted(WORKLOADS) for w in by_kind.get(kind, [])]
    if not workloads:
        return {}, (issues if objects else set()), set()

    maps = {(m.namespace, m.name): m for m in by_kind.get("ConfigMap", [])}
    secrets = {(s.namespace, s.name): s for s in by_kind.get("Secret", [])}
    spaces = {n.name: n.labels for n in by_kind.get("Namespace", [])}
    names = [w.name for w in workloads]
    services: dict[str, Service] = {}
    pods: dict[str, tuple[_Object, dict]] = {}

    for w in workloads:
        template = w.body if w.kind == "Pod" else _dict(w.spec.get("template"))
        labels = _dict(_dict(template.get("metadata")).get("labels"))
        spec = _dict(template.get("spec"))
        name = w.name if names.count(w.name) == 1 else f"{w.name}.{w.namespace}"
        if name in services:
            issues.add((f"{w.name} is defined twice", w.loc))
            continue
        service = services[name] = Service(name, w.loc)
        pods[name] = (w, labels)
        if spec.get("hostNetwork") is True:
            service.exposures.append(Exposure(Loc(w.file, _line(spec, "hostNetwork")), False,
                                              "host networking may open every port"))
        containers = [c for c in _list(spec.get("containers")) if isinstance(c, dict)]
        if len(containers) > 1:
            service.image = "several containers"
        elif containers:
            service.image = str(containers[0].get("image", ""))
        for container in containers:
            _environment(service, container, w, maps, secrets)
            for port in _list(container.get("ports")):
                if isinstance(port, dict) and port.get("hostPort"):
                    service.exposures.append(Exposure(Loc(w.file, _line(port, "hostPort")), False,
                                                      "a host port may be open to the internet"))
        for volume in _list(spec.get("volumes")):
            source = _dict(_dict(volume).get("secret"))
            if source.get("secretName"):
                holder = secrets.get((w.namespace, str(source["secretName"])))
                keys = [*_dict(holder.body.get("data")), *_dict(holder.body.get("stringData"))] if holder else []
                for key in keys:
                    service.secrets[str(key)] = Setting(None, Loc(w.file, _line(source, "secretName")),
                                                        f"{source['secretName']}/{key}")

    # Service objects give names to pods, and may open them to the outside.
    behind: dict[tuple[str, str], list[str]] = {}
    for s in by_kind.get("Service", []):
        selector = _dict(s.spec.get("selector"))
        targets = [n for n, (w, labels) in pods.items() if selector and w.namespace == s.namespace
                   and all(str(labels.get(k)) == str(v) for k, v in selector.items())]
        behind[(s.namespace, s.name)] = targets
        kind = str(s.spec.get("type", "ClusterIP"))
        loc = Loc(s.file, _line(s.spec, "type"))
        for target in targets:
            services[target].aliases |= {s.name, f"{s.name}.{s.namespace}", f"{s.name}.{s.namespace}.svc",
                                         f"{s.name}.{s.namespace}.svc.cluster.local"}
            if kind == "NodePort" or s.spec.get("externalIPs"):
                services[target].exposures.append(Exposure(loc))
            elif kind == "LoadBalancer" and not _internal(s):
                services[target].exposures.append(Exposure(loc))
    for i in by_kind.get("Ingress", []):
        private = "internal" in str(i.spec.get("ingressClassName", "")).lower() or _internal(i)
        for backend, line in _backends(i.spec):
            if (i.namespace, backend) not in behind:
                issues.add((f"The Ingress points at {backend}, which was not found", Loc(i.file, line)))
            for target in behind.get((i.namespace, backend), []):
                services[target].exposures.append(Exposure(
                    Loc(i.file, line), not private, "this Ingress looks internal, but that cannot be confirmed" if private else ""))

    _policies(by_kind.get("NetworkPolicy", []), services, pods, spaces)
    info = {"Kubernetes egress rules are not used, so a blocked outgoing call may still be shown"} if any(
        "Egress" in _list(p.spec.get("policyTypes")) for p in by_kind.get("NetworkPolicy", [])) else set()
    return services, issues, info


def _internal(item: _Object) -> bool:
    """Cloud load balancers that only listen inside the private network."""
    ranges = _list(item.spec.get("loadBalancerSourceRanges"))
    if ranges and all(_is_public(str(r)) is False for r in ranges):
        return True
    for key, value in item.annotations.items():
        key, value = str(key).lower(), str(value).lower()
        if ("internal" in key and value == "true") or (("scheme" in key or "load-balancer-type" in key) and value == "internal"):
            return True
    return False


def _backends(spec: dict) -> list[tuple[str, int]]:
    found = []
    default = _dict(_dict(spec.get("defaultBackend")).get("service"))
    if default.get("name"):
        found.append((str(default["name"]), _line(default, "name")))
    for rule in _list(spec.get("rules")):
        for path in _list(_dict(_dict(rule).get("http")).get("paths")):
            service = _dict(_dict(_dict(path).get("backend")).get("service"))
            if service.get("name"):
                found.append((str(service["name"]), _line(service, "name")))
    return found


def _environment(service: Service, container: dict, w: _Object, maps: dict, secrets: dict) -> None:
    for item in _list(container.get("envFrom")):
        item = _dict(item)
        prefix = str(item.get("prefix") or "")
        for ref, table, hide in (("configMapRef", maps, False), ("secretRef", secrets, True)):
            if ref not in item:
                continue
            name = str(_dict(item[ref]).get("name"))
            holder = table.get((w.namespace, name))
            if holder is None:
                service.env_incomplete = f"{name} is not in the project"
                continue
            for group in ("data", "stringData"):
                values = _dict(holder.body.get(group))
                for key, value in values.items():
                    service.env[prefix + str(key)] = Setting(
                        None if hide else _text(value), Loc(holder.file, _line(values, key)),
                        f"{name}/{key}" if hide else str(key))
    for item in _list(container.get("env")):
        item = _dict(item)
        key = str(item.get("name"))
        source = _dict(item.get("valueFrom"))
        loc = Loc(w.file, _line(item, "value" if "value" in item else "name"))
        if "secretKeyRef" in source:
            ref = _dict(source["secretKeyRef"])
            service.env[key] = Setting(None, Loc(w.file, _line(ref, "name")),
                                       f"{ref.get('name')}/{ref.get('key')}")
        elif "configMapKeyRef" in source:
            ref = _dict(source["configMapKeyRef"])
            holder = maps.get((w.namespace, str(ref.get("name"))))
            values = _dict(holder.body.get("data")) if holder else {}
            wanted = ref.get("key")
            if wanted in values:
                service.env[key] = Setting(_text(values[wanted]), Loc(holder.file, _line(values, wanted)), key)
            else:
                service.env[key] = Setting(None, Loc(w.file, _line(ref, "name")), f"{ref.get('name')}/{wanted}")
        elif source:
            service.env[key] = Setting(None, loc, key)
        else:
            text = _text(item.get("value", ""))
            for name in set(re.findall(r"\$\((\w+)\)", text)):
                known = service.env.get(name)
                text = text.replace(f"$({name})", known.value) if known and known.value is not None else None
                if text is None:
                    break
            service.env[key] = Setting(text, loc, key)


def _text(value: object) -> str:
    return str(value).lower() if isinstance(value, bool) else "" if value is None else str(value)


def _policies(policies: list[_Object], services: dict[str, Service], pods: dict, spaces: dict) -> None:
    """Without a policy a pod accepts everyone in the cluster. With one, only the listed callers."""
    for name, (w, labels) in pods.items():
        service, chosen = services[name], []
        for p in policies:
            types = _list(p.spec.get("policyTypes")) or ["Ingress"]
            if p.namespace != w.namespace or "Ingress" not in types:
                continue
            match = _matches(_dict(p.spec.get("podSelector")), labels)
            if match is None:
                service.firewall_unknown = True
            elif match:
                chosen.append(p)
        if not chosen:
            if not service.firewall_unknown:
                service.allowed_from = {"*"}
            continue
        for p in chosen:
            for rule in _list(p.spec.get("ingress")):
                peers = _list(_dict(rule).get("from"))
                if not peers:
                    service.allowed_from.add("*")
                for peer in peers:
                    _peer(_dict(peer), p.namespace, service, pods, spaces)


def _peer(peer: dict, namespace: str, service: Service, pods: dict, spaces: dict) -> None:
    if "ipBlock" in peer:
        return  # addresses outside the cluster; open ports are handled as exposures
    for other, (w, labels) in pods.items():
        near: bool | None = w.namespace == namespace
        if "namespaceSelector" in peer:
            space = {"kubernetes.io/metadata.name": w.namespace, **_dict(spaces.get(w.namespace))}
            near = _matches(_dict(peer["namespaceSelector"]), space)
        close = _matches(_dict(peer.get("podSelector")), labels)
        if near is None or close is None:
            service.firewall_unknown = True
        elif near and close:
            service.allowed_from.add(other)
