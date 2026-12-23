"""The examples on the website say what Jagrith answers, for the code as it is and for every change that is offered."""
import json
from pathlib import Path

import pytest

from moneypath_check.workspace import CheckError, Checks

ROOT = Path(__file__).resolve().parents[2] / "demo" / "examples"
ALL = json.loads((ROOT / "examples.json").read_text("utf-8"))
CASES = [(e, None) for e in ALL] + [(e, t) for e in ALL for t in e["tweaks"]]


@pytest.mark.parametrize("example,change", CASES, ids=[f"{e['id']}: {t['name'] if t else 'as it is'}" for e, t in CASES])
def test_an_example_gets_the_answer_that_it_promises(tmp_path, example, change):
    files = {n: (ROOT / example["id"] / n).read_text("utf-8") for n in example["files"]}
    if change:
        assert files[change["file"]].count(change["find"]) == 1
        files[change["file"]] = files[change["file"]].replace(change["find"], change["replace"])
    check = Checks(tmp_path).from_text(files, example["title"])
    assert check.report["result"] == (change or example)["result"], [(d["address"], d["missing"], d["unconfirmed"]) for d in check.doors]


def test_all_changes_of_the_refund_desk_together_are_safe(tmp_path):
    desk = next(e for e in ALL if e["id"] == "refund-desk")
    files = {n: (ROOT / "refund-desk" / n).read_text("utf-8") for n in desk["files"]}
    for change in desk["tweaks"][:2]:
        files["main.py"] = files["main.py"].replace(change["find"], change["replace"])
    assert Checks(tmp_path).from_text(files, "x").report["result"] == "SAFE"


def test_every_file_of_an_example_is_listed():
    for e in ALL:
        on_disk = {p.relative_to(ROOT / e["id"]).as_posix() for p in (ROOT / e["id"]).rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        assert on_disk == set(e["files"]) and e["look"] in on_disk


HEAD = """import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
app = FastAPI()
S, A = {}, {}
def who_is_there(authorization: str = Header("")):
    if S.get(authorization) is None: raise HTTPException(401)
    return S[authorization]
def not_too_much(amount: int):
    if amount > 1000: raise HTTPException(400)
def boss_said_yes(number: str):
    if number not in A or A[number]["status"] != "approved": raise HTTPException(403)
def give(iban: str, amount: int): httpx.post("https://bank.example/x", json={"iban": iban, "amount": amount})
def note(iban: str, amount: int): httpx.post("https://chat.example/x", json={"text": f"{amount} to {iban}"})
"""


def look(tmp_path, body, args="iban: str, amount: int, number: str, user=Depends(who_is_there)"):
    check = Checks(tmp_path).from_text({"main.py": f"{HEAD}@app.post('/go')\ndef go({args}):\n    {body}\n"}, "x")
    return check, check.report and check.report["result"]


def test_checks_and_payments_are_known_by_what_they_do_and_not_by_their_names(tmp_path):
    check, result = look(tmp_path, "not_too_much(amount); boss_said_yes(number); give(iban, amount)")
    assert result == "SAFE" and check.choice["payouts"] == ["give"]
    assert check.choice["guards"] == {"who_is_there": "authentication", "not_too_much": "amount_limit", "boss_said_yes": "approval"}
    for less, missing in (("boss_said_yes(number); give(iban, amount)", "amount_limit"), ("not_too_much(amount); give(iban, amount)", "approval")):
        door, = look(tmp_path, less)[0].doors
        assert door["missing"] == [missing]


def test_a_message_about_a_payment_is_not_a_payment(tmp_path):
    assert "note" not in look(tmp_path, "note(iban, amount); give(iban, amount)")[0].choice["payouts"]


@pytest.mark.parametrize("name", ["../x.py", "/etc/x.py", "a b.py", "C:\\x.py", ""])
def test_strange_file_names_are_refused(tmp_path, name):
    with pytest.raises(CheckError):
        Checks(tmp_path).from_text({name: "x = 1"}, "x")
