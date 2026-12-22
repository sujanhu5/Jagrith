from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneypath_api.app import create_app
from moneypath_api.demo import CHANGES

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {"test-server-live": "UNSAFE", "approval-off": "UNSAFE", "limit-raised": "UNSAFE",
            "approval-outside": "UNKNOWN", "sandbox-open": "SAFE", "log-level": "SAFE"}


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(ROOT, tmp_path / "b.db"))


def test_demo_start(client):
    data = client.get("/api/demo").json()
    assert data["baseline"]["report"]["result"] == "SAFE"
    lines = (ROOT / "demo/paynest-safe/docker-compose.yml").read_text("utf-8").splitlines()
    for change in data["changes"]:
        assert lines[change["line"] - 1].strip() == change["before"]


@pytest.mark.parametrize("change", [c.id for c in CHANGES])
def test_scan_then_fix_then_rescan(client, change):
    data = client.post("/api/demo/scan", json={"change_id": change}).json()
    assert data["report"]["result"] == EXPECTED[change]
    fixed = client.post("/api/demo/fix", json={"change_id": change}).json()
    if EXPECTED[change] == "SAFE":
        assert data["fix"] is None and fixed["fix"] is None
    else:
        assert data["fix"]["verified"] is True
        assert data["report"]["new_routes"][0]["responsible"]["file"] == "docker-compose.yml"
        assert fixed["report"]["result"] == "SAFE"


@pytest.mark.parametrize("body,status", [({"change_id": "../../etc"}, 404), ({"path": "C:/"}, 422), ({}, 422)])
def test_demo_accepts_only_known_changes(client, body, status):
    assert client.post("/api/demo/scan", json=body).status_code == status


def send(client, amount, key="key-00001", **extra):
    return client.post("/api/brake/payouts", json={"recipient": "Asha Traders", "amount_paise": amount, **extra},
                       headers={"Idempotency-Key": key})


def test_brake_over_http(client):
    assert send(client, 1000).json()["decision"] == "allow"
    assert send(client, 1000).json()["replayed"] is True
    assert send(client, 2000).status_code == 409
    paused = send(client, 3_000_000, "key-00002").json()
    assert paused["reasons"][0]["rule"] == "large_amount"
    url = f"/api/brake/payouts/{paused['id']}/review"
    assert client.post(url, json={"reviewer": "merchant login", "approve": True}).status_code == 403
    assert client.post(url, json={"reviewer": "Priya", "approve": True}).json()["status"] == "approved"
    assert client.post(url, json={"reviewer": "Priya", "approve": False}).status_code == 409
    assert len(client.post("/api/brake/reset").json()["payouts"]) == 3


@pytest.mark.parametrize("amount", [1.5, "1000", 0, -5, True, None, 10**13])
def test_money_must_be_whole_paise(client, amount):
    assert send(client, amount).status_code == 422


def test_idempotency_key_is_required(client):
    assert client.post("/api/brake/payouts", json={"recipient": "x", "amount_paise": 1}).status_code == 422


def test_strange_hosts_and_paths(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/nothing").status_code == 404


def test_website_does_not_serve_other_files(tmp_path):
    (tmp_path / "web/dist").mkdir(parents=True)
    (tmp_path / "web/dist/index.html").write_text("home")
    (tmp_path / "secret.txt").write_text("secret")
    client = TestClient(create_app(tmp_path, tmp_path / "b.db"))
    assert client.get("/live-demo").text == "home"
    assert "secret" not in client.get("/%2e%2e/%2e%2e/secret.txt").text
    missing = client.get("/api/results")
    assert missing.status_code == 404 and "benchmark/run.py" in missing.json()["detail"]
