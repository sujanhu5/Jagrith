"""Reads a small, documented subset of Terraform.

Understood: variable (default), locals, terraform.tfvars, aws_instance,
aws_lambda_function, aws_lambda_function_url, aws_security_group (inline ingress)
and aws_security_group_rule / aws_vpc_security_group_ingress_rule.
Other public entry points (load balancers, API gateways, modules) are reported as
unsupported, which makes the result UNKNOWN instead of falsely SAFE.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

from .model import Loc, ToolError
from .project import Project
from .services import Exposure, Service, Setting

_TOKEN = re.compile(r"""
    (?P<space>[ \t\r]+|\#[^\n]*|//[^\n]*|/\*.*?\*/)
  | (?P<nl>\n)
  | (?P<heredoc><<-?(?P<tag>\w+)\n.*?\n[ \t]*(?P=tag)(?=\n|$))
  | (?P<string>"(?:\\.|\$\{[^}]*\}|[^"\\])*")
  | (?P<number>-?\d+(?:\.\d+)?)
  | (?P<name>[A-Za-z_][\w-]*(?:\.[A-Za-z_*][\w-]*|\[\d+\]|\.\d+)*)
  | (?P<punct>==|!=|&&|\|\||=>|[{}\[\]()=,:?!<>+*/%.-])
""", re.X | re.S)

EXPOSING = ("aws_lb", "aws_alb", "aws_elb", "aws_api_gateway", "aws_apigatewayv2", "aws_cloudfront",
            "aws_ecs_service", "aws_apprunner", "aws_eip", "aws_globalaccelerator", "aws_network_interface")


@dataclass(frozen=True)
class Ref:
    path: str


@dataclass(frozen=True)
class Opaque:
    """An expression outside the subset. Its value is not guessed."""


@dataclass
class Block:
    kind: str
    labels: list[str]
    loc: Loc
    attrs: dict[str, tuple[object, Loc]] = field(default_factory=dict)
    blocks: list["Block"] = field(default_factory=list)

    def get(self, name: str, default: object = None) -> object:
        return self.attrs[name][0] if name in self.attrs else default


class _Parser:
    def __init__(self, text: str, file: str):
        self.file, self.tokens, self.i = file, [], 0
        position, line = 0, 1
        while position < len(text):
            match = _TOKEN.match(text, position)
            if not match:
                raise ToolError(f"{file}:{line} uses Terraform syntax MoneyPath cannot read")
            kind = match.lastgroup if match.lastgroup != "tag" else "heredoc"
            if kind != "space":
                self.tokens.append((kind, match[0], line))
            line += match[0].count("\n")
            position = match.end()
        self.tokens.append(("end", "", line))

    def peek(self) -> tuple[str, str, int]:
        return self.tokens[self.i]

    def take(self) -> tuple[str, str, int]:
        token = self.tokens[self.i]
        self.i += token[0] != "end"
        return token

    def skip_lines(self) -> None:
        while self.peek()[0] == "nl":
            self.take()

    def fail(self) -> ToolError:
        return ToolError(f"{self.file}:{self.peek()[2]} is not valid Terraform")

    def body(self, block: Block, closing: str) -> Block:
        while True:
            self.skip_lines()
            kind, text, line = self.take()
            if text == closing and kind in ("punct", "end"):
                return block
            if kind == "punct" and text == ",":
                continue
            if kind not in ("name", "string"):
                self.i -= 1
                raise self.fail()
            name = text.strip('"')
            if self.peek()[1] in ("=", ":"):
                self.take()
                block.attrs[name] = (self.expression(), Loc(self.file, line))
                continue
            labels = []
            while self.peek()[0] in ("string", "name"):
                labels.append(self.take()[1].strip('"'))
            if self.take()[1] != "{":
                self.i -= 1
                raise self.fail()
            block.blocks.append(self.body(Block(name, labels, Loc(self.file, line)), "}"))

    def expression(self) -> object:
        value = self.value()
        # Anything after a complete value (?:, &&, +, for ...) is outside the subset.
        extra, depth = False, 0
        while True:
            kind, text, _ = self.peek()
            if kind == "end" or (depth == 0 and (kind == "nl" or text in (",", "}", "]", ")"))):
                break
            depth += text in ("{", "[", "(") and kind == "punct"
            depth -= text in ("}", "]", ")") and kind == "punct"
            self.take()
            extra = True
        return Opaque() if extra else value

    def value(self) -> object:
        self.skip_lines()
        kind, text, line = self.peek()
        if kind == "string":
            self.take()
            raw = text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            if whole := re.fullmatch(r"\$\{\s*([\w.-]+)\s*\}", raw):
                return Ref(whole[1])
            return raw
        if kind == "number":
            self.take()
            return float(text) if "." in text else int(text)
        if kind == "heredoc":
            self.take()
            return Opaque()
        if kind == "name":
            self.take()
            if text in ("true", "false", "null"):
                return {"true": True, "false": False, "null": None}[text]
            return Ref(text)
        if text == "[":
            self.take()
            items: list[object] = []
            while True:
                self.skip_lines()
                if self.peek()[1] == "]":
                    self.take()
                    return items
                if self.peek()[1] == ",":
                    self.take()
                    continue
                if self.peek()[0] == "end":
                    raise self.fail()
                before = self.i
                items.append(self.expression())
                if self.i == before:
                    raise self.fail()
        if text == "{":
            self.take()
            return self.body(Block("map", [], Loc(self.file, line)), "}")
        if kind in ("nl", "end"):
            raise self.fail()
        return Opaque()


def parse(text: str, file: str) -> Block:
    return _Parser(text, file).body(Block("file", [], Loc(file, 1)), "")


class _Values:
    def __init__(self, tops: list[Block], tfvars: Block | None):
        self.variables: dict[str, object] = {}
        self.locals: dict[str, object] = {}
        for top in tops:
            for block in top.blocks:
                if block.kind == "variable" and block.labels:
                    self.variables[block.labels[0]] = block.get("default", Opaque())
                if block.kind == "locals":
                    self.locals.update({k: v for k, (v, _) in block.attrs.items()})
        if tfvars:
            self.variables.update({k: v for k, (v, _) in tfvars.attrs.items()})

    def resolve(self, value: object, depth: int = 0) -> object:
        if depth > 20:
            return Opaque()
        if isinstance(value, Ref):
            head, _, name = value.path.partition(".")
            table = {"var": self.variables, "local": self.locals}.get(head)
            return value if table is None else self.resolve(table.get(name, Opaque()), depth + 1)
        if isinstance(value, list):
            out: list[object] = []
            for item in value:
                item = self.resolve(item, depth + 1)
                out.extend(item if isinstance(item, list) else [item])
            return out
        if isinstance(value, str) and "${" in value:
            unknown = False

            def fill(match: re.Match) -> str:
                nonlocal unknown
                inner = self.resolve(Ref(match[1].strip()), depth + 1)
                if isinstance(inner, (str, int)) and not isinstance(inner, bool):
                    return str(inner)
                unknown = True
                return ""

            text = re.sub(r"\$\{([^}]*)\}", fill, value)
            return Opaque() if unknown else text
        return value


# Written out on purpose: Python's is_private also covers documentation ranges.
_INTERNAL = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "100.64.0.0/10",
    "::1/128", "fc00::/7", "fe80::/10")]


def _is_public(cidr: str) -> bool | None:
    try:
        network = ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return None
    return not any(network.version == n.version and network.subnet_of(n) for n in _INTERNAL)


def load(project: Project) -> tuple[dict[str, Service], set[tuple[str, Loc]], set[str]]:
    files = project.find(".", ".tf")
    if not files:
        return {}, set(), set()
    tops, unread = [], set()
    for f in files:
        try:
            tops.append(parse(project.read(f), f))
        except ToolError as error:  # the rest is still checked, but the answer can no longer be SAFE
            unread.add((str(error), Loc(f, 1)))
    tfvars = parse(project.read("terraform.tfvars"), "terraform.tfvars") if project.exists("terraform.tfvars") else None
    values = _Values(tops, tfvars)
    issues: set[tuple[str, Loc]] = unread
    info: set[str] = set()
    resources: dict[str, dict[str, Block]] = {}
    for top in tops:
        for block in top.blocks:
            if block.kind == "module":
                issues.add(("Terraform modules are not supported, so part of the system is unseen", block.loc))
            if block.kind == "resource" and len(block.labels) == 2:
                resources.setdefault(block.labels[0], {})[block.labels[1]] = block
    for kind, blocks in resources.items():
        if kind.startswith(EXPOSING):
            for block in blocks.values():
                issues.add((f"{kind} can open a service to the internet but is not supported", block.loc))
        elif kind not in ("aws_instance", "aws_lambda_function", "aws_lambda_function_url", "aws_security_group",
                          "aws_security_group_rule", "aws_vpc_security_group_ingress_rule"):
            info.add(f"Terraform resource type {kind} is not analysed")

    # Which rules let traffic into each security group: (group name, source, loc)
    rules: dict[str, list[tuple[object, Loc]]] = {name: [] for name in resources.get("aws_security_group", {})}

    def sources(block: Block, cidr_names: tuple[str, ...], group_names: tuple[str, ...]) -> list[tuple[object, Loc]]:
        found: list[tuple[object, Loc]] = []
        for names in (cidr_names, group_names):
            for name in names:
                if name in block.attrs:
                    raw, loc = block.attrs[name]
                    value = values.resolve(raw)
                    found += [(v, loc) for v in (value if isinstance(value, list) else [value])]
        return found

    def group_of(value: object) -> str | None:
        if isinstance(value, Ref):
            match = re.fullmatch(r"aws_security_group\.([\w-]+)\.(?:id|arn)", value.path)
            return match[1] if match else None
        return None

    for name, block in resources.get("aws_security_group", {}).items():
        for inner in block.blocks:
            if inner.kind == "ingress":
                found = sources(inner, ("cidr_blocks", "ipv6_cidr_blocks"), ("security_groups",))
                if inner.get("self") is True:
                    found.append((Ref(f"aws_security_group.{name}.id"), inner.loc))
                rules[name] += found
            elif inner.kind == "dynamic":
                rules[name].append((Opaque(), inner.loc))
        if "ingress" in block.attrs:
            rules[name].append((Opaque(), block.attrs["ingress"][1]))
    for kind in ("aws_security_group_rule", "aws_vpc_security_group_ingress_rule"):
        for block in resources.get(kind, {}).values():
            if kind == "aws_security_group_rule" and block.get("type") == "egress":
                continue
            target = group_of(values.resolve(block.get("security_group_id")))
            if target is None or target not in rules:
                issues.add(("This firewall rule points at a group MoneyPath cannot find", block.loc))
                continue
            rules[target] += sources(
                block, ("cidr_blocks", "ipv6_cidr_blocks", "cidr_ipv4", "cidr_ipv6"),
                ("source_security_group_id", "referenced_security_group_id"))

    services: dict[str, Service] = {}
    groups: dict[str, set[str]] = {}

    def attach(service: Service, raw: object) -> None:
        value = values.resolve(raw)
        for item in value if isinstance(value, list) else [value]:
            group = group_of(item)
            if group is None or group not in rules:
                service.firewall_unknown = True
            else:
                groups.setdefault(service.name, set()).add(group)

    for label, block in sorted(resources.get("aws_instance", {}).items()):
        tags = values.resolve(block.get("tags"))
        name = values.resolve(tags.get("Service")) if isinstance(tags, Block) else None
        name = name if isinstance(name, str) else label.replace("_", "-")
        service = services.setdefault(name, Service(name, block.loc))
        attach(service, block.get("vpc_security_group_ids", Opaque()))
        if block.get("associate_public_ip_address") is False:
            service.aliases.add("__private__")
    for label, block in sorted(resources.get("aws_lambda_function", {}).items()):
        name = values.resolve(block.get("function_name"))
        name = name if isinstance(name, str) else label.replace("_", "-")
        service = services.setdefault(name, Service(name, block.loc))
        for inner in block.blocks:
            if inner.kind == "vpc_config":
                attach(service, inner.get("security_group_ids", Opaque()))
            if inner.kind == "environment" and "variables" in inner.attrs:
                table = values.resolve(inner.get("variables"))
                if not isinstance(table, Block):
                    service.env_incomplete = "its environment is computed"
                    continue
                for key, (raw, loc) in table.attrs.items():
                    value = values.resolve(raw)
                    source = raw.path if isinstance(raw, Ref) else key
                    if isinstance(value, bool):
                        value = str(value).lower()
                    known = str(value) if isinstance(value, (str, int, float)) else None
                    service.env[key] = Setting(known, loc, source if known is None else key)
        for url in resources.get("aws_lambda_function_url", {}).values():
            target = values.resolve(url.get("function_name"))
            if isinstance(target, Ref) and target.path.startswith(f"aws_lambda_function.{label}.") or target == name:
                kind = values.resolve(url.get("authorization_type"))
                loc = url.attrs.get("authorization_type", (None, url.loc))[1]
                if kind == "NONE":
                    service.exposures.append(Exposure(loc))
                elif kind != "AWS_IAM":
                    service.exposures.append(Exposure(loc, False, "the function URL access type is not known"))

    members = {group: {s for s, gs in groups.items() if group in gs} for group in rules}
    for name, service in services.items():
        service.aliases |= {name}
        private = "__private__" in service.aliases
        service.aliases.discard("__private__")
        for group in sorted(groups.get(name, ())):
            for source, loc in rules[group]:
                other = group_of(source)
                if other is not None:
                    service.allowed_from |= members.get(other, set())
                elif isinstance(source, str) and (public := _is_public(source)) is not None:
                    service.allowed_from.add("*")
                    if public and not private:
                        service.exposures.append(Exposure(loc))
                else:
                    service.firewall_unknown = True
                    service.exposures.append(Exposure(loc, False, "who may connect is decided outside the project"))
        if service.firewall_unknown and not service.exposures and service.name not in groups and not private:
            service.exposures.append(Exposure(service.loc, False, "its firewall group is not known"))
        if not groups.get(name):
            service.firewall_unknown = True
    return services, issues, info
