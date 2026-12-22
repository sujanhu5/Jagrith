"""Reads Docker Compose files into services."""
from __future__ import annotations

import ipaddress
import posixpath
import re

from . import yamlload
from .model import Loc, ToolError
from .project import Project
from .services import Exposure, Service, Setting

BASES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
_VAR = re.compile(r"\$\$|\$\{(\w+)(?:(:?[-?+])([^}]*))?\}|\$(\w+)")


def read_env_file(text: str) -> dict[str, tuple[str, int]]:
    out = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        else:
            value = re.sub(r"\s+#.*$", "", value)
        out[key.strip()] = (value, number)
    return out


def substitute(text: str, dotenv: dict[str, tuple[str, int]]) -> tuple[str | None, str]:
    """Fill in ${NAME}. Returns (value or None if unknown, outside name)."""
    names: list[str] = []
    unknown = False

    def fill(match: re.Match) -> str:
        nonlocal unknown
        if match[0] == "$$":
            return "$"
        name = match[1] or match[4]
        names.append(name)
        operator = match[2] or ""
        if name in dotenv:
            value = dotenv[name][0]
            if operator.endswith("+"):
                return match[3]
            return value if value or not operator.startswith(":-") else match[3]
        if operator.endswith("-"):
            return match[3]
        unknown = True
        return ""

    value = _VAR.sub(fill, text)
    return (None if unknown else value), "+".join(names)


def _merge(base: dict, extra: dict, file_of: dict) -> None:
    """Compose rules for an override file: mappings merge, port lists add up."""
    for key, value in extra.items():
        if key in ("environment", "networks") and key in base:
            base[key] = list(base[key]) + list(value)
        elif key in ("ports", "secrets", "env_file") and key in base:
            base[key] = list(base[key]) + list(value)
        else:
            base[key] = value


def _items(value: object, file: str) -> list[tuple[object, object, Loc]]:
    """Mapping or list -> [(key, value, loc)] with one shape for both."""
    if isinstance(value, dict):
        return [(k, v, Loc(file, value.lines.get(k, value.line))) for k, v in value.items()]
    if isinstance(value, list):
        return [(None, v, Loc(file, line)) for v, line in zip(value, value.lines)]
    if value is None:
        return []
    return [(None, value, Loc(file, 1))]


def _port(item: object, loc: Loc, dotenv: dict) -> Exposure | None:
    host_ip = ""
    if isinstance(item, dict):
        if item.get("published") is None:
            return Exposure(loc)  # a random host port is still a public port
        host_ip = str(item.get("host_ip") or "")
        raw = host_ip
    else:
        raw = str(item)
        protocol_free = raw.split("/")[0]
        # Split off "container" and "host" ports from the right; the rest is an address.
        parts = re.split(r":(?![^{]*\})(?![^\[]*\])", protocol_free)
        host_ip = ":".join(parts[:-2]) if len(parts) > 2 else ""
    value, _ = substitute(host_ip, dotenv)
    if value is None:
        return Exposure(loc, False, f"the port address {host_ip} is decided outside the project")
    value = value.strip("[]")
    if value == "localhost":
        return None
    try:
        if value and ipaddress.ip_address(value).is_loopback:
            return None
    except ValueError:
        return Exposure(loc, False, f"the port address {value} could not be understood")
    return Exposure(loc)


def _dockerfile(project: Project, code: str) -> dict[str, Setting]:
    path = posixpath.join(code, "Dockerfile")
    out: dict[str, Setting] = {}
    if project.exists(path):
        for number, line in enumerate(project.read(path).splitlines(), 1):
            if match := re.match(r"\s*ENV\s+(.+)", line, re.I):
                pairs = re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|\S+)", match[1])
                if not pairs and len(words := match[1].split(None, 1)) == 2:
                    pairs = [tuple(words)]
                for key, value in pairs:
                    value = value.strip("'\"")
                    out[key] = Setting(None if "$" in value else value, Loc(path, number), key)
    return out


def load(project: Project) -> tuple[dict[str, Service], set[tuple[str, Loc]]]:
    base = next((name for name in BASES if project.exists(name)), None)
    if base is None:
        return {}, set()
    issues: set[tuple[str, Loc]] = set()
    stem, ext = base.rsplit(".", 1)
    files = [base] + [f for f in (f"{stem}.override.yml", f"{stem}.override.yaml") if project.exists(f)]
    dotenv = read_env_file(project.read(".env")) if project.exists(".env") else {}

    merged: dict[str, dict] = {}
    locs: dict[str, Loc] = {}
    for file in files:
        data = yamlload.load(project.read(file), file)
        if "include" in data:
            issues.add(("Compose 'include' is not supported, so part of the system is unseen",
                        Loc(file, data.lines["include"])))
        services = data.get("services") or {}
        if not isinstance(services, dict):
            raise ToolError(f"{file}: services must be a mapping")
        for name, body in services.items():
            name = str(name)
            if not isinstance(body, dict):
                raise ToolError(f"{file}: service {name} must be a mapping")
            loc = Loc(file, services.lines[name] if name in services.lines else services.line)
            locs.setdefault(name, loc)
            if "extends" in body:
                issues.add((f"Compose 'extends' in {name} is not supported",
                            Loc(file, body.lines["extends"])))
            shaped = {}
            for key, value in body.items():
                key_loc = Loc(file, body.lines.get(key, loc.line))
                if key in ("environment", "networks", "ports", "secrets", "env_file"):
                    shaped[key] = _items(value, file)
                else:
                    shaped[key] = (value, key_loc)
            _merge(merged.setdefault(name, {}), shaped, {})

    result: dict[str, Service] = {}
    for name in sorted(merged):
        body = merged[name]
        service = Service(name, locs[name])
        service.aliases = {name}
        if "container_name" in body:
            service.aliases.add(str(body["container_name"][0]))
        build = body.get("build", (None, None))[0]
        context = build.get("context", ".") if isinstance(build, dict) else build
        if context is not None:
            service.code = posixpath.normpath(str(context))
            if service.code.startswith("..") or posixpath.isabs(service.code):
                issues.add((f"{name} is built from outside the project", locs[name]))
                service.code = None
        service.image = str(body.get("image", ("", None))[0] or "")

        if service.code:
            service.env.update(_dockerfile(project, service.code))
        for _, item, loc in body.get("env_file", []):
            path = item.get("path") if isinstance(item, dict) else item
            path = posixpath.normpath(str(path))
            if project.exists(path):
                for key, (value, number) in read_env_file(project.read(path)).items():
                    service.env[key] = Setting(value, Loc(path, number), key)
            else:
                service.env_incomplete = f"{path} is not in the project"
        for key, value, loc in body.get("environment", []):
            if key is None:  # list form: "KEY=value" or just "KEY"
                key, equals, value = str(value).partition("=")
                value = value if equals else None
            key = str(key)
            if value is None:
                filled, source = (dotenv[key][0], key) if key in dotenv else (None, key)
            else:
                value = str(value).lower() if isinstance(value, bool) else str(value)
                filled, source = substitute(value, dotenv)
            service.env[key] = Setting(filled, loc, source or key)
        for _, item, loc in body.get("secrets", []):
            source = str(item.get("source")) if isinstance(item, dict) else str(item)
            target = str(item.get("target") or source) if isinstance(item, dict) else source
            service.secrets[target.rsplit("/", 1)[-1]] = Setting(None, loc, f"secret {source}")

        for key, value, _ in body.get("networks", []):
            service.networks.add(str(key if key is not None else value))
            if isinstance(value, dict):
                service.aliases.update(str(a) for a in value.get("aliases") or [])
        mode = body.get("network_mode")
        if mode and str(mode[0]) == "host":
            service.networks = {"*"}
            service.exposures.append(Exposure(mode[1], False, "host networking may open every port"))
        elif mode and str(mode[0]) == "none":
            service.networks = set()
        elif mode:
            service.networks = {"*"}
            issues.add((f"network_mode {mode[0]} in {name} is not supported", mode[1]))
        elif not service.networks:
            service.networks = {"default"}
        for _, item, loc in body.get("ports", []):
            if exposure := _port(item, loc, dotenv):
                service.exposures.append(exposure)
        result[name] = service
    return result, issues
