"""The live rooms on the hosted site decide in JavaScript (cloud/room.js). These steps make sure that both brakes agree.

Record them again after changing a rule: python api/tests/test_live_room_rules.py
"""
import json
import random
import tempfile
from dataclasses import asdict
from pathlib import Path

from moneypath_api.app import HISTORY
from moneypath_api.brake import Brake

FILE = Path(__file__).resolve().parents[2] / "web" / "src" / "tests" / "brake_steps.json"
START = 1_800_000_000_000


def steps() -> dict:
    dice, clock, out = random.Random(1042), [START], []
    with tempfile.TemporaryDirectory() as folder:
        brake = Brake(Path(folder) / "b.db", clock=lambda: clock[0])
        brake.reset("room", HISTORY)
        waiting: list[int] = []
        for number in range(220):
            clock[0] += dice.choice([0, 40, 900, 9_000, 59_999, 60_000, 400_000, 9_000_000])
            if waiting and dice.random() < 0.45:
                index, yes = waiting.pop(dice.randrange(len(waiting))), dice.random() < 0.6
                brake.review(index, "Priya", yes)
                out.append({"at": clock[0], "answer": index - len(HISTORY), "yes": yes})
                continue
            who = dice.choice(["Asha Traders", "Kiran Print House", "New Name 1", "New Name 2", "New Name 3", " Asha   Traders "])
            amount = dice.choice([100, 50_000, 499_999, 500_000, 500_001, 1_234_567, 2_499_999, 2_500_000, 4_000_000])
            made = brake.request("room", f"step-{number}-key", who, amount, "app")
            if made["status"] == "paused":
                waiting.append(made["id"])
            out.append({"at": clock[0], "recipient": who, "amount_paise": amount, "status": made["status"], "reasons": made["reasons"]})
        return {"rules": asdict(brake.rules), "history": HISTORY, "start": START, "steps": out}


def test_the_recorded_steps_are_what_the_brake_does():
    assert json.loads(FILE.read_text("utf-8")) == json.loads(json.dumps(steps()))


if __name__ == "__main__":
    FILE.write_text(json.dumps(steps(), ensure_ascii=False, indent=0) + "\n", "utf-8", newline="\n")
