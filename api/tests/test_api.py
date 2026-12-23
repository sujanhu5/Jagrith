import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneypath_api.app import create_app
from moneypath_api.demo import SYSTEMS

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {
    "compose": {"test-server-live": "UNSAFE", "approval-off": "UNSAFE", "limit-raised": "UNSAFE",
                "approval-outside": "UNKNOWN", "sandbox-open": "SAFE", "log-level": "SAFE"},
    "cloud": {"partner-url": "SAFE", "partner-network": "SAFE", "pay-the-note": "UNSAFE", "fail-open": "UNKNOWN",
              "more-copies": "SAFE"},
}
ALL = [(system, change) for system, changes in EXPECTED.items() for change in changes]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(ROOT, tmp_path / "b.db"))


@pytest.mark.parametrize("system", EXPECTED)
def test_demo_start(client, system):
    data = client.get(f"/api/demo?system={system}").json()
    assert data["baseline"]["report"]["result"] == "SAFE"
    assert {c["id"] for c in data["changes"]} == set(EXPECTED[system])
    for change in data["changes"]:
        lines = (ROOT / "demo" / SYSTEMS[system][1] / change["file"]).read_text("utf-8").splitlines()
        if change["before"]:
            assert change["before"].splitlines()[0] in lines[change["line"] - 1]


@pytest.mark.parametrize("system,change", ALL)
def test_scan_then_fix_then_rescan(client, system, change):
    body = {"system": system, "change_ids": [change]}
    data = client.post("/api/demo/scan", json=body).json()
    assert data["report"]["result"] == EXPECTED[system][change]
    fixed = client.post("/api/demo/fix", json=body).json()
    if EXPECTED[system][change] == "SAFE":
        assert data["fix"] is None and fixed["fix"] is None
    else:
        assert data["fix"]["verified"] is True and fixed["report"]["result"] == "SAFE"


def test_two_safe_changes_are_unsafe_together(client):
    body = {"system": "cloud", "change_ids": ["partner-url", "partner-network"]}
    data = client.post("/api/demo/scan", json=body).json()
    assert data["report"]["result"] == "UNSAFE"
    assert [a["result"] for a in data["alone"]] == ["SAFE", "SAFE"]
    assert client.post("/api/demo/fix", json=body).json()["report"]["result"] == "SAFE"


def test_changes_to_the_same_line_cannot_be_combined(client):
    body = {"system": "compose", "change_ids": ["approval-off", "approval-outside"]}
    reply = client.post("/api/demo/scan", json=body)
    assert reply.status_code == 409 and "same line" in reply.json()["detail"]


@pytest.mark.parametrize("body,status", [
    ({"change_ids": ["../../etc"]}, 404), ({"path": "C:/", "change_ids": ["partner-url"]}, 422), ({"change_ids": []}, 422),
    ({"system": "../x", "change_ids": ["partner-url"]}, 422)])
def test_demo_accepts_only_known_changes(client, body, status):
    assert client.post("/api/demo/scan", json=body).status_code == status


def test_every_cheat_is_refused_and_honest_payouts_pass(client):
    codes = {}
    for item in client.get("/api/permits").json()["attempts"]:
        data = client.post("/api/permits/try", json={"attempt_id": item["id"]}).json()
        codes[item["id"]] = data["payments"][-1]["code"]
        assert data["payments"][-1]["paid"] is not item["cheat"] and data["log_intact"]
    assert codes == {"honest": "paid", "two-people": "paid", "more-money": "other_amount", "other-person": "other_recipient",
                     "twice": "already_used", "edited": "bad_signature", "fake-key": "bad_signature",
                     "own-request": "self_approval", "one-approval": "need_two"}
    assert client.post("/api/permits/try", json={"attempt_id": "x"}).status_code == 404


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
    assert client.get("/api/outside").status_code == 404
    missing = client.get("/api/results")
    assert missing.status_code == 404 and "benchmark/run.py" in missing.json()["detail"]


def test_outside_results_hold_counts_and_no_project_names(client):
    reply = client.get("/api/outside").json()
    assert set(reply) == {"first", "today", "unseen", "flask", "flask_today", "risks", "risks_today", "tools", "tools_today"}
    allowed = {"id", "kind", "expected", "result", "doors", "found", "false_alarms", "login_right", "login_unsure",
               "login_wrong", "said_login_but_none", "could_not_check", "ms"}
    for name in ("risks", "risks_today"):
        assert all(set(p) == {"id", "owner", "twice"} and len(p["id"]) == 1 for p in reply.pop(name)["projects"])
    for name in ("tools", "tools_today"):
        assert all(set(p) == {"id", "kind", "expected", "result", "right", "false_safe", "doors", "found", "false_alarms", "checks_right",
                              "checks_unsure", "checks_wrong"} and len(p["id"]) == 1 for p in reply.pop(name)["projects"])
    for run in reply.values():
        assert run["total"]["doors"] == sum(p["doors"] for p in run["projects"])
        assert all(set(p) == allowed and len(p["id"]) == 1 for p in run["projects"])


def test_two_versions_as_zips(client):
    """The hosted site fetches both versions in the browser and sends them in one piece."""
    def pack(folder):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as box:
            for path in sorted((ROOT / "demo" / "pull-request" / folder).rglob("*.py")):
                box.write(path, f"p/{path.name}")
        return out.getvalue()
    old, new = pack("before"), pack("risky")
    site = {"X-MoneyPath": "1"}
    reply = client.post("/api/review/zips", params={"first": len(old), "name": "o/p#1", "title": "Quick"}, content=old + new, headers=site)
    assert reply.status_code == 200 and reply.json()["verdict"] == "blocked" and reply.json()["name"] == "o/p#1"
    assert client.post("/api/review/zips", params={"first": len(old), "name": "x"}, content=old, headers=site).status_code == 422
    assert client.post("/api/review/zips", params={"first": 3, "name": "x"}, content=old + new, headers=site).status_code in (400, 422)
    assert client.post("/api/review/zips", params={"first": 1, "name": "x"}, content=b"ab").status_code == 403
