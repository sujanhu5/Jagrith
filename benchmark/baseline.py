"""A simple baseline: looks at each settings line by itself and never connects them.

It is meant to be a fair, ordinary settings linter. It flags a change when a new or edited
config line breaks one of these rules:
1. a service that sounds like it pays is opened to the internet
2. a check is switched off
3. an amount limit is above the policy limit
4. a test or sandbox service mentions "live"
5. a cloud firewall or function address is open to everyone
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


def flags(folder: Path) -> set[tuple]:
    limit = yaml.safe_load((folder / "moneypath.yaml").read_text("utf-8"))["max_amount_paise"]
    return _compose(folder, limit) | _terraform(folder, limit)


def blocks(before: Path, after: Path) -> bool:
    return bool(flags(after) - flags(before))
