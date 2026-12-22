"""A simple baseline: looks at each settings line by itself and never connects them.

It is meant to be a fair, ordinary settings linter. It flags a change when a new or edited
config line breaks one of these rules:
1. a service that sounds like it pays is opened to the internet
2. a check is switched off
3. an amount limit is above the policy limit
4. a test or sandbox service mentions "live"
5. a cloud firewall or function address is open to everyone
6. a network policy lets another namespace in
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

PAYS = re.compile(r"pay|bank|settle|worker|jobs", re.I)
TESTY = re.compile(r"test|sandbox|staging|dev", re.I)
CHECK = re.compile(r"APPROV|AUTH|VERIFY|LOGIN|CHECK", re.I)
LIMIT = re.compile(r"MAX|LIMIT", re.I)
OFF = {"false", "off", "no", "0", "disabled"}


def _compose(folder: Path, limit: int) -> set[tuple]:
    found = set()
    for path in sorted(folder.glob("docker-compose*.yml")):
        for name, service in (yaml.safe_load(path.read_text("utf-8")).get("services") or {}).items():
            for port in service.get("ports") or []:
                if PAYS.search(name) and not str(port).startswith(("127.0.0.1", "[::1]")):
                    found.add(("public port", name, str(port)))
            env = service.get("environment") or {}
            if isinstance(env, list):
                env = dict(item.partition("=")[::2] for item in env)
            for key, value in env.items():
                text = str(value).lower()
                if CHECK.search(key) and text in OFF:
                    found.add(("check off", name, key))
                if LIMIT.search(key) and text.isdigit() and int(text) > limit:
                    found.add(("high limit", name, key))
                if TESTY.search(name) and "live" in text and "${" not in text:
                    found.add(("live in test", name, key))
    return found


def _terraform(folder: Path, limit: int) -> set[tuple]:
    found = set()
    for path in sorted(folder.rglob("*.tf")):
        counts: dict[str, int] = {}
        for line in path.read_text("utf-8").splitlines():
            line = " ".join(line.split("#")[0].split())
            match = re.match(r'(\w+) = "?(\d+)"?$', line)
            if "0.0.0.0/0" in line or re.match(r'authorization_type = "NONE"', line) or (
                    match and LIMIT.search(match[1]) and int(match[2]) > limit):
                counts[line] = counts.get(line, 0) + 1
                found.add((line, counts[line]))
    return found


def _kubernetes(folder: Path, limit: int) -> set[tuple]:
    """The same rules for Kubernetes files, still one line at a time."""
    found = set()
    for path in sorted((folder / "k8s").glob("*.yaml")) if (folder / "k8s").is_dir() else []:
        for item in yaml.safe_load_all(path.read_text("utf-8")):
            kind, name = item["kind"], item["metadata"]["name"]
            if kind == "Service" and item["spec"].get("type") in ("LoadBalancer", "NodePort") and PAYS.search(name):
                found.add(("public service", name))
            if kind == "Ingress":
                for rule in item["spec"]["rules"]:
                    for entry in rule["http"]["paths"]:
                        if PAYS.search(entry["backend"]["service"]["name"]):
                            found.add(("public service", entry["backend"]["service"]["name"]))
            if kind == "ConfigMap":
                for key, value in item["data"].items():
                    if LIMIT.search(key) and str(value).isdigit() and int(value) > limit:
                        found.add(("high limit", name, key))
                    if CHECK.search(key) and str(value).lower() in OFF:
                        found.add(("check off", name, key))
            if kind == "Deployment" and TESTY.search(name):
                for env in item["spec"]["template"]["spec"]["containers"][0].get("env", []):
                    if "live" in str(env.get("value", "")).lower():
                        found.add(("live in test", name, env["name"]))
            if kind == "NetworkPolicy" and "namespaceSelector" in str(item["spec"]):
                found.add(("other namespace let in", name))
    return found


def flags(folder: Path) -> set[tuple]:
    limit = yaml.safe_load((folder / "moneypath.yaml").read_text("utf-8"))["max_amount_paise"]
    return _compose(folder, limit) | _terraform(folder, limit) | _kubernetes(folder, limit)


def blocks(before: Path, after: Path) -> bool:
    return bool(flags(after) - flags(before))
