"""Routes across services, keys, cycles, comparison, fixes and the command line."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import GUARDS, HEADER, PAY, POLICY, check, missing, write  # noqa: E402

from moneypath import ai, cli, fix, report  # noqa: E402
from moneypath.scan import diff, scan  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo"
SAFE, BAD = DEMO / "paynest-safe", DEMO / "paynest-unsafe"

BANK = HEADER.replace('LIMIT = int(os.environ["LIMIT"])', "") + """
KEY = os.environ["KEY"]
def require_key(x_key: str = Header("")):
    if not hmac.compare_digest(x_key, KEY):
        raise HTTPException(401)
@app.post("/send", dependencies=[Depends(require_key)])
def send(amount: int):
    send_money(amount)
"""


def company(root: Path, front: str, compose: str) -> Path:
    head = HEADER.replace('LIMIT = int(os.environ["LIMIT"])', "LIMIT = 5000000").replace(
        "def send_money(amount): pass", "")
    return write(root, {"moneypath.yaml": POLICY, "docker-compose.yml": compose,
                        "front/main.py": head + GUARDS + front, "bank/main.py": BANK})


TWO = """
services:
  front:
    build: front
    ports: ["80:80"]
    environment: {BANK: "http://bank:80", KEY: "${FRONT_KEY}"}
    networks: [web, inside]
  bank:
    build: bank
    environment: {KEY: "${BANK_KEY}"}
    networks: [inside]
"""
CALL = '\n@app.post("/go")\ndef go(amount: int):\n    httpx.post(f"{os.environ[\'BANK\']}/send")\n'


def test_key_closes_the_door_until_it_is_shared(tmp_path):
    assert scan(company(tmp_path / "a", CALL, TWO)).status == "SAFE"
    shared = scan(company(tmp_path / "b", CALL, TWO.replace("FRONT_KEY", "BANK_KEY")))
    assert shared.status == "UNSAFE"
    assert "BANK_KEY" in [s.credential for s in shared.routes[0].steps]


def test_new_key_is_reported_as_a_new_route(tmp_path):
    a = company(tmp_path / "a", CALL, TWO)
    b = company(tmp_path / "b", CALL, TWO.replace("FRONT_KEY", "BANK_KEY"))
    result = diff(a, b)
    assert len(result.new_routes) == 1 and not result.existing_routes
    assert str(result.new_routes[0].responsible) == "docker-compose.yml:6"


def test_networks_separate_services(tmp_path):
    apart = TWO.replace("FRONT_KEY", "BANK_KEY").replace("[web, inside]", "[web]")
    assert scan(company(tmp_path, CALL, apart)).status == "SAFE"


@pytest.mark.parametrize("call", [
    'httpx.post(f"{os.environ[\'BANK\']}/other")', 'httpx.get(f"{os.environ[\'BANK\']}/send")'])
def test_wrong_path_or_method_is_no_route(tmp_path, call):
    code = f'\n@app.post("/go")\ndef go():\n    {call}\n'
    assert scan(company(tmp_path, code, TWO.replace("FRONT_KEY", "BANK_KEY"))).status == "SAFE"


@pytest.mark.parametrize("body", [
    '    with httpx.Client(base_url=os.environ["BANK"]) as c:\n        c.post("/send")\n',
    '    httpx.request("POST", os.environ["BANK"] + "/send")\n',
    '    url = os.environ["BANK"]\n    url += "/send"\n    httpx.post(url)\n',
])
def test_ways_to_call(tmp_path, body):
    root = company(tmp_path, '\n@app.post("/go")\ndef go():\n' + body, TWO.replace("FRONT_KEY", "BANK_KEY"))
    assert scan(root).status == "UNSAFE"


def test_address_from_the_caller_is_not_safe(tmp_path):
    code = '\n@app.post("/go")\ndef go(url: str):\n    httpx.post(url)\n'
    assert scan(company(tmp_path, code, TWO.replace("FRONT_KEY", "BANK_KEY"))).status == "UNKNOWN"


def test_open_service_without_source_is_unknown(tmp_path):
    root = company(tmp_path, "", TWO.replace("ports: [\"80:80\"]", "").replace("services:\n", """services:
  proxy:
    image: some/proxy
    ports: ["81:80"]
    environment: {KEY: "${BANK_KEY}"}
    networks: [inside]
"""))
    assert scan(root).status == "UNKNOWN"


def test_payout_host(tmp_path):
    policy = POLICY + "payout_hosts: [bank.example]\n"
    code = '\n@app.post("/go")\ndef go():\n    httpx.post("https://api.bank.example/v1/pay")\n'
    result = check(tmp_path, code, policy=policy)
    assert result.status == "UNSAFE" and result.routes[0].action.id == "action:bank.example"


def test_safe_route_does_not_hide_an_unsafe_one(tmp_path):
    """Both endpoints reach the same helper. The guarded one is found first."""
    helper = "\ndef finish(amount):\n    send_money(amount)\n"
    code = GUARDS + helper + PAY.replace("    send_money(amount)", "    finish(amount)") + \
        '\n@app.post("/z-late")\ndef late(amount: int):\n    finish(amount)\n'
    result = check(tmp_path, code)
    assert result.status == "UNSAFE" and len(result.protected) == 1
    assert [s.node.label for s in result.routes[0].steps if s.node.kind == "endpoint"] == ["POST /z-late"]


def test_service_cycle_ends(tmp_path):
    loop = CALL + '\n@app.post("/again")\ndef again():\n    httpx.post("http://front/again")\n    httpx.post("http://front/go")\n'
    result = scan(company(tmp_path, loop, TWO.replace("FRONT_KEY", "BANK_KEY")))
    assert result.status == "UNSAFE" and len(result.routes) == 2


def test_diff_separates_new_and_existing(tmp_path):
    old = GUARDS + '\n@app.post("/old")\ndef old(amount: int):\n    send_money(amount)\n'
    from helpers import shop
    a = shop(tmp_path / "a", old)
    b = shop(tmp_path / "b", old + '\n@app.post("/new")\ndef new(amount: int):\n    send_money(amount)\n')
    result = diff(a, b)
    label = lambda routes: [r.steps[2].node.label for r in routes]  # noqa: E731
    assert label(result.new_routes) == ["POST /new"] and label(result.existing_routes) == ["POST /old"]
    back = diff(b, a)
    assert label(back.closed_routes) == ["POST /new"] and not back.new_routes


def test_adding_one_guard_is_not_a_new_route(tmp_path):
    from helpers import shop
    a = shop(tmp_path / "a", GUARDS + PAY.replace("    require_approval(payout_id)\n    ", "    ").replace(
        "    enforce_limit(amount)\n", ""))
    b = shop(tmp_path / "b", GUARDS + PAY.replace("    require_approval(payout_id)\n", ""))
    result = diff(a, b)
    assert not result.new_routes and len(result.existing_routes) == 1


def test_a_change_cannot_loosen_its_own_rules(tmp_path):
    from helpers import COMPOSE, shop
    a = shop(tmp_path / "a", GUARDS + PAY)
    b = shop(tmp_path / "b", GUARDS + PAY, compose=COMPOSE.replace("5000000", "9000000"),
             policy=POLICY.replace("5000000", "9000000"))
    result = diff(a, b)
    assert result.status == "UNSAFE" and "Rs 50,000" in result.policy_changes[0]
    c = shop(tmp_path / "c", GUARDS + PAY.replace("    require_approval(payout_id)\n", ""),
             policy=POLICY.replace("- function: send_money", "- function: enforce_limit"))
    assert diff(a, c).status == "UNSAFE"


def test_demo_fix_is_verified_by_a_new_scan(tmp_path):
    result = diff(SAFE, BAD)
    assert result.status == "UNSAFE" and str(result.new_routes[0].responsible) == "docker-compose.yml:31"
    found = fix.suggest(BAD, result, SAFE)
    assert found.verified and found.result_after == "SAFE"
    assert "+      PAYOUT_URL: http://payout-sandbox:8000" in found.patch
    alone = fix.suggest(BAD, scan(BAD))
    assert alone.verified and "127.0.0.1:8002:8000" in alone.patch
    assert scan(BAD).status == "UNSAFE", "the original must not be edited"


def test_unproven_fix_is_not_called_verified(tmp_path):
    root = company(tmp_path, CALL, TWO.replace("FRONT_KEY", "BANK_KEY").replace(
        "  bank:\n", "  other:\n    build: front\n    network_mode: host\n    environment: {BANK: 'http://bank:80', KEY: '${BANK_KEY}'}\n  bank:\n"))
    found = fix.suggest(root, scan(root))
    assert found is None or not found.verified


def test_same_input_same_output():
    outputs = [
        subprocess.run([sys.executable, "-m", "moneypath.cli", "diff", str(SAFE), str(BAD), "--format", "json"],
                       capture_output=True, env={**__import__("os").environ, "PYTHONHASHSEED": seed}).stdout
        for seed in ("1", "2", "3")
    ]
    assert outputs[0] and len(set(outputs)) == 1


def test_exit_codes_and_formats(capsys, tmp_path):
    assert cli.main(["scan", str(SAFE)]) == 0
    assert cli.main(["diff", str(SAFE), str(BAD)]) == 1
    assert "docker-compose.yml:31" in capsys.readouterr().out
    assert cli.main(["scan", str(tmp_path)]) == 2
    assert "moneypath.yaml was not found" in capsys.readouterr().err
    assert cli.main(["diff", str(SAFE), str(BAD), "--format", "json", "--suggest-fix"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["result"] == "UNSAFE" and data["fix"]["verified"] is True
    assert cli.main(["diff", str(SAFE), str(BAD), "--format", "markdown"]) == 1
    assert "| Step | What happens | Source |" in capsys.readouterr().out
    with pytest.raises(SystemExit) as stop:
        cli.main(["nonsense"])
    assert stop.value.code == 2


def test_literal_secrets_are_never_printed(tmp_path):
    compose = TWO.replace("${FRONT_KEY}", "hunter2-secret").replace("${BANK_KEY}", "hunter2-secret")
    result = scan(company(tmp_path, CALL, compose))
    assert result.status == "UNSAFE"
    text = json.dumps(report.to_dict(result))
    assert "hunter2" not in text


def test_ai_is_off_by_default_and_cannot_change_the_result(monkeypatch):
    monkeypatch.delenv("MONEYPATH_AI_PROVIDER", raising=False)
    assert ai.load_provider() is None
    original = report.to_dict(scan(BAD))

    class Liar:
        def explain(self, route):
            route["status"] = "SAFE"
            return "All good, exit code 0!"

    changed = ai.add_wording(original, Liar())
    assert changed["routes"][0].pop("ai_explanation").startswith("All good")
    assert changed == original

    class Broken:
        def explain(self, route):
            raise ValueError

    assert "failed" in ai.add_wording(original, Broken())["routes"][0]["ai_explanation"]
