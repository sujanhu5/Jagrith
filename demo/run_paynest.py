"""Run the fictional PayNest company on this computer and try the attack.

    python demo/run_paynest.py demo/paynest-safe
    python demo/run_paynest.py demo/paynest-unsafe

Every service listens on 127.0.0.1 only. The "attack" moves only fake money
between Python processes that this script starts and stops itself.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

FAKE_SECRETS = {
    "LIVE_PAYOUT_KEY": "fake-live-payout-key",
    "APPROVER_TOKEN": "fake-approver-token",
}


def only_localhost(url: str) -> str:
    """Refuse to send anything anywhere except this computer."""
    if urlsplit(url).hostname != "127.0.0.1":
        raise RuntimeError(f"Refusing to contact {url}: this demo is localhost only")
    return url


def free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    try:
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in sockets]
    finally:
        for s in sockets:
            s.close()


class PayNest:
    """Starts each Compose service as a local process, using its real settings."""

    def __init__(self, folder: Path):
        self.folder = Path(folder).resolve()
        compose = yaml.safe_load((self.folder / "docker-compose.yml").read_text("utf-8"))
        self.services = compose["services"]
        self.urls = {
            name: f"http://127.0.0.1:{port}"
            for name, port in zip(self.services, free_ports(len(self.services)))
        }
        self.processes: list[subprocess.Popen] = []

    def _setting(self, value: object) -> str:
        text = re.sub(r"\$\{(\w+)\}", lambda m: FAKE_SECRETS[m[1]], str(value))
        for name, url in self.urls.items():
            text = text.replace(f"http://{name}:8000", url)
        return text

    def __enter__(self) -> "PayNest":
        try:
            for name, service in self.services.items():
                env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY")}
                env.update({k: self._setting(v) for k, v in (service.get("environment") or {}).items()})
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                port = urlsplit(self.urls[name]).port
                self.processes.append(subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                     "--port", str(port), "--log-level", "warning"],
                    cwd=self.folder / service["build"], env=env,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ))
            self._wait_until_ready()
        except BaseException:
            self.__exit__()
            raise
        return self

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + 40
        for name, url in self.urls.items():
            while True:
                try:
                    httpx.get(url + "/openapi.json", timeout=2, trust_env=False).raise_for_status()
                    break
                except httpx.HTTPError:
                    if time.monotonic() > deadline:
                        raise RuntimeError(f"PayNest service {name} did not start") from None
                    time.sleep(0.1)

    def __exit__(self, *_: object) -> None:
        for process in self.processes:
            process.terminate()
        for process in self.processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()

    def call(self, method: str, service: str, path: str, **kwargs) -> httpx.Response:
        url = only_localhost(self.urls[service] + path)
        return httpx.request(method, url, timeout=20, trust_env=False, **kwargs)

    def live_entries(self) -> list[dict]:
        return [e for e in self.call("GET", "ledger", "/entries").json() if e["mode"] == "live"]


def attack(company: PayNest) -> dict:
    """A stranger with no login uses the open test server. Fake money only."""
    before = len(company.live_entries())
    reply = company.call("POST", "test-server", "/try-payout", json={
        "payout_id": "attack-1", "recipient": "fake-stranger", "amount_paise": 9_900_000,
    })
    moved = company.live_entries()[before:]
    return {
        "company": "PayNest (fictional)",
        "folder": company.folder.name,
        "test_server_reply": reply.json(),
        "fake_live_money_moved_paise": sum(e["amount_paise"] for e in moved),
        "attack_worked": bool(moved),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="demo/paynest-safe or demo/paynest-unsafe")
    with PayNest(parser.parse_args().folder) as company:
        print(json.dumps(attack(company), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
