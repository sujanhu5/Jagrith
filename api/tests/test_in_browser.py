"""The same API without a server or threads, as the hosted website uses it. It runs in its own process, because it changes how threads work."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = '''
import asyncio, json, sys, threading
from moneypath_api.in_browser import start
ask = start(sys.argv[1], sys.argv[2])
own = {"X-MoneyPath": "1", "Content-Type": "application/json"}

def get(method, path, body=b"", headers=own):
    status, answered, data = asyncio.run(ask(method, path, headers, body))
    return status, answered, json.loads(data) if "json" in answered.get("content-type", "") else data

before = threading.active_count()
assert get("GET", "/api/health")[0] == 200
assert get("GET", "/api/demo?system=compose")[2]["system"] == "compose"
assert get("POST", "/api/desk/people", json.dumps({"name": "Ravi", "pin": "test-pin-1"}).encode())[0] == 200
assert get("POST", "/api/desk/try", json.dumps({"recipient": "Asha Traders", "amount_paise": 180000}).encode())[2]["paid"]
assert get("POST", "/api/desk/people", b"{}")[0] == 422
assert get("POST", "/api/desk/people", b"{}", {})[0] == 403
assert get("GET", "/api/review/example/risky")[2]["verdict"] == "blocked"
assert get("GET", "/api/nothing")[0] == 404
assert threading.active_count() == before
print("fine")
'''


def test_the_api_answers_without_threads(tmp_path):
    done = subprocess.run([sys.executable, "-c", CODE, str(ROOT), str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "fine", done.stderr[-1500:]
