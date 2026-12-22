"""Records real API answers for the frontend tests: python web/src/tests/record.py"""
import json
import tempfile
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
demo["baseline"]["scan_ms"] = scan["scan_ms"] = fixed["scan_ms"] = cloud["baseline"]["scan_ms"] = \
    together["scan_ms"] = 50  # times differ on every run
for row in [payout, *brake["payouts"]]:
    row["created_ms"] = 0
cheat["token"], cheat["log"] = "recorded.token", []  # new keys on every run
data = {"demo": demo, "scan": scan, "fixed": fixed, "brake": brake, "payout": payout,
        "cloud": cloud, "together": together, "permits": permits, "cheat": cheat}
(Path(__file__).parent / "recorded.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8", newline="\n")
