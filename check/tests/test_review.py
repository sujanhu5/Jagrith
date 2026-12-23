"""What a change opens, closes or hides, and pull requests that try to trick the answer."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # the shared toy projects live beside this file

from moneypath_check import cli, comment, pulls
from moneypath_check.review import review_files
from moneypath_check.workspace import CheckError
from test_check import BANK, COMPOSE, GATE, SHOP, pack

DEMO = Path(__file__).resolve().parents[2] / "demo" / "pull-request"
LOGIN = "from fastapi import Header, HTTPException\n" + GATE[GATE.index("USERS"):GATE.index('@app.get("/me"')]


def tree(**files: str) -> dict[str, bytes]:
    return {name.replace("__", "/") + ".py": text.encode() for name, text in files.items()}


def test_a_lost_login_is_named_and_shown_at_the_edited_line():
    old = SHOP.replace("def transfer_money(body: Transfer):", "def transfer_money(\n    body: Transfer,\n    user=Depends(current_user),\n):") \
        .replace("import FastAPI,", "import Depends, FastAPI,").replace("app = FastAPI()", "from auth import current_user\napp = FastAPI()")
    new = old.replace("    user=Depends(current_user),", "    user=None,")
    found = review_files(tree(main=old, auth=LOGIN), tree(main=new, auth=LOGIN))
    door, = found.opened
    assert found.verdict == "blocked" and door["lost"] == ["authentication"]
    assert new.splitlines()[door["look"]["line"] - 1] == "    user=None,"
    assert "has lost its login. It already had no amount limit or approval" in comment.markdown(found)
    back = review_files(tree(main=new, auth=LOGIN), tree(main=old, auth=LOGIN))
    assert back.verdict == "passed"


def test_old_problems_are_listed_and_do_not_block_unless_asked():
    same = tree(main=SHOP), tree(main=SHOP + "# a comment\n")
    found = review_files(*same)
    assert found.verdict == "passed" and [d["address"] for d in found.existing] == ["POST /transfer"]
    assert "Already open before this change: 1" in comment.markdown(found)
    assert review_files(*same, fail_on="any").verdict == "blocked"


def test_a_door_opened_by_a_setting_is_found():
    old = {"docker-compose.yml": COMPOSE.replace('    ports:\n      - "8001:8000"\n', "").encode(), **tree(gate__main=GATE, bank__main=BANK)}
    found = review_files(old, {**old, "docker-compose.yml": COMPOSE.encode()})
    assert [d["address"] for d in found.opened] == ["POST /move"] and found.opened[0]["look"]["file"] == "docker-compose.yml"


@pytest.mark.parametrize("name,new,verdict,word", [
    ("removed payout", SHOP[:SHOP.index("@app.post(")], "passed", "is gone"),
    ("not Python any more", SHOP + "\ndef broken(:\n", "blocked", ""),
    ("another framework", "from flask import Flask\n", "blocked", "does not"),
])
def test_changes_that_hide_things(name, new, verdict, word):
    found = review_files(tree(main=SHOP), tree(main=new))
    assert found.verdict == verdict and word in comment.markdown(found)


def test_a_project_without_fastapi_is_not_called_safe():
    found = review_files({"a.py": b"x = 1\n"}, {"a.py": b"x = 2\n"})
    assert found.verdict == "not_checked" and "did not check" in comment.title(found)


def test_a_change_cannot_loosen_the_projects_own_rules():
    rules = b"version: 1\npayouts:\n  - function: transfer_money\nmax_amount_paise: 100\n"
    looser = rules.replace(b"transfer_money", b"health")
    found = review_files({**tree(main=SHOP), "moneypath.yaml": rules}, {**tree(main=SHOP), "moneypath.yaml": looser}, fail_on="any")
    assert "POST /transfer" in {d["address"] for d in found.existing + found.opened} and found.verdict == "blocked"


def test_names_in_a_pull_request_cannot_act_as_markup_or_commands():
    evil = "/x`</summary><img src=x>\\n::error::hi\\n@all [a](http://b)"
    code = SHOP + f'\n@app.post("{evil}")\ndef more(body: Transfer):\n    """```\n    </details>"""\n    transfer_money(body)\n'
    found = review_files(tree(main=SHOP), tree(main=code))
    assert found.opened
    words, marks = comment.markdown(found), comment.marks(found)
    outside = re.sub(r"(?s)(`{3,})diff\n.*?\n\1\n", "", words)
    assert not re.search(r"(?<!\\)<img", re.sub(r"`[^`\n]*`", "", outside))  # \\< is shown as a plain sign
    assert not re.search(r"(?m)^::", words.replace("::error file", ""))
    assert all(line.startswith("::error file=main.py,line=") for line in marks.splitlines()) and len(marks.splitlines()) == len(found.opened)


def test_command_line(tmp_path, capsys):
    before, risky, fine = (str(DEMO / n) for n in ("before", "risky", "harmless"))
    assert cli.main([before, fine]) == 0 and "no new way" in capsys.readouterr().out
    assert cli.main([before, risky, "--comment-file", str(tmp_path / "c.md")]) == 1
    assert "line 68" in capsys.readouterr().out and (tmp_path / "c.md").read_text("utf-8").startswith(comment.MARK)
    assert cli.main([before, risky, "--format", "json"]) == 1 and json.loads(capsys.readouterr().out)["verdict"] == "blocked"
    assert cli.main([before, str(tmp_path / "none")]) == 2 and "not a folder" in capsys.readouterr().err


def test_a_link_gets_the_two_right_versions():
    base, head, start = "a" * 40, "b" * 40, "c" * 40
    api, zips, asked = "https://api.github.com/repos/ann/shop", "https://codeload.github.com/ann/shop/zip", []
    answers = {f"{api}/pulls/12": json.dumps({"title": "Quick", "base": {"sha": base}, "head": {"sha": head}}).encode(),
               f"{api}/compare/{base}...{head}?per_page=1": json.dumps({"merge_base_commit": {"sha": start}}).encode(),
               f"{zips}/{start}": pack({"s/main.py": SHOP[:SHOP.index("@app.post(")]}), f"{zips}/{head}": pack({"s/main.py": SHOP})}
    out = pulls.from_github("https://github.com/ann/shop/pull/12/files", lambda url: asked.append(url) or answers[url])
    assert asked == list(answers) and out["verdict"] == "blocked" and out["name"] == "ann/shop#12" and out["title"] == "Quick"
    assert "/transfer" in out["opened"][0]["address"] and out["opened"][0]["code"]["lines"]


@pytest.mark.parametrize("link", ["https://github.com/a/b", "https://github.com/a/b/pull/x", "https://evil.com/github.com/a/b/pull/1",
                                  "https://github.com/a/../pull/1", "https://github.com@evil.com/a/b/pull/1"])
def test_other_links_are_refused(link):
    with pytest.raises(CheckError):
        pulls.from_github(link, lambda url: pytest.fail(url))


def test_strange_answers_from_github_are_refused():
    for reply in (b"[]", b"{}", b"<html>", json.dumps({"base": {"sha": "../x"}, "head": {"sha": "y"}}).encode()):
        with pytest.raises(CheckError):
            pulls.from_github("https://github.com/a/b/pull/1", lambda url, r=reply: r)



def test_an_open_address_in_another_service_does_not_hide_a_new_one():
    """Both services may have POST /transfer. That it was open in one says nothing about the other."""
    quiet = SHOP[:SHOP.index("@app.post(")]
    found = review_files(tree(one__main=quiet, two__main=SHOP), tree(one__main=SHOP, two__main=SHOP))
    assert found.verdict == "blocked"
    assert [(d["address"], d["file"]) for d in found.opened] == [("POST /transfer", "one/main.py")]
    assert [(d["address"], d["file"]) for d in found.existing] == [("POST /transfer", "two/main.py")]
    assert "one/main.py" in found.patch and "two/main.py" not in found.patch and found.fixed


def test_moving_an_open_address_to_another_file_is_not_a_new_hole():
    assert not review_files(tree(two__main=SHOP), tree(three__main=SHOP)).opened
