"""Records real API answers for the frontend tests: python web/src/tests/record.py"""
import io
import json
import tempfile
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from moneypath_api.app import create_app

ROOT = Path(__file__).resolve().parents[3]
with tempfile.TemporaryDirectory() as folder:
    client = TestClient(create_app(ROOT, Path(folder) / "b.db"))
    change = {"system": "compose", "change_ids": ["test-server-live"]}
    pair = {"system": "cloud", "change_ids": ["partner-url", "partner-network"]}
    cloud, together = client.get("/api/demo").json(), client.post("/api/demo/scan", json=pair).json()
    permits = client.get("/api/permits").json()
    cheat = client.post("/api/permits/try", json={"attempt_id": "more-money"}).json()
    demo, scan = client.get("/api/demo?system=compose").json(), client.post("/api/demo/scan", json=change).json()
    fixed = client.post("/api/demo/fix", json=change).json()
    brake = client.get("/api/brake").json()
    payout = client.post("/api/brake/payouts", headers={"Idempotency-Key": "recorded-1"},
                         json={"recipient": "Asha Traders", "amount_paise": 3_200_050}).json()
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as store:
        for path in sorted((ROOT / "demo" / "paynest-unsafe").rglob("*")):
            if path.suffix in (".py", ".yml", ".yaml"):
                store.write(path, f"shop/{path.relative_to(ROOT / 'demo' / 'paynest-unsafe').as_posix()}")
    site = {"X-MoneyPath": "1"}
    check = client.post("/api/check/zip?name=shop.zip", content=packed.getvalue(), headers=site).json()
    check_fixed = client.post(f"/api/check/{check['id']}/fix", json={}, headers=site).json()
    door = check["doors"][0]
    code = client.get(f"/api/check/{check['id']}/code", params={"file": door["file"], "line": door["line"]}).json()
    pull, pull_fine, pull_owner = (client.get(f"/api/review/example/{name}").json() for name in ("risky", "harmless", "someone-else"))
    client.post("/api/desk/try", json={"recipient": "Asha Traders", "amount_paise": 180_000}, headers=site)
    client.post("/api/desk/try", json={"recipient": "Meera Logistics", "amount_paise": 3_200_000}, headers=site)
    desk_new = client.get("/api/desk").json()
    client.post("/api/desk/people", json={"name": "Ravi", "pin": "recorded-pin"}, headers=site)
    desk = client.get("/api/desk").json()
    agent = client.get("/api/agent").json()
    agent_trick = client.post("/api/agent/try", json={"ticket": "trick"}, headers=site).json()
for one in (desk_new, desk):
    for row in [*one["waiting"], *one["done"]]:
        row["created_ms"] = 0
    for row in one["log"]:
        row["at"], row["seal"] = 0, "0" * 12
    for row in one["apps"]:
        row["id"] = "00000000"
for one in (check, check_fixed):
    one["id"], one["scan_ms"] = "0123456789abcdef", 50
demo["baseline"]["scan_ms"] = scan["scan_ms"] = fixed["scan_ms"] = cloud["baseline"]["scan_ms"] = \
    together["scan_ms"] = 50  # times differ on every run
for row in [payout, *brake["payouts"]]:
    row["created_ms"] = 0
cheat["token"], cheat["log"] = "recorded.token", []  # new keys on every run
data = {"demo": demo, "scan": scan, "fixed": fixed, "brake": brake, "payout": payout,
        "cloud": cloud, "together": together, "permits": permits, "cheat": cheat,
        "check": check, "checkFixed": check_fixed, "code": code, "pull": pull, "pullFine": pull_fine, "pullOwner": pull_owner,
        "agent": agent, "agentTrick": agent_trick, "deskNew": desk_new, "desk": desk}
(Path(__file__).parent / "recorded.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8", newline="\n")
