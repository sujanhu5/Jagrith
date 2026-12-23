"""Turns a review into words: a pull request comment, plain text, and marks on the changed lines.

Names and code come from the project being judged, so nothing in them may act as Markdown, as HTML
or as a command to GitHub Actions.
"""
from __future__ import annotations

import re

from moneypath.explain import join
from moneypath.report import _cell

from .review import BLOCKED, LABEL, NOT_CHECKED, Review

MARK = "<!-- moneypath-review -->"
MOST = 20
RISK = {"owner": "Somebody else's money", "twice": "The same money twice"}
MAX_PATCH = 20_000


def _code(text: str) -> str:
    """Inline code. Backticks and line breaks would end it early."""
    return "`" + re.sub(r"[`\r\n]", " ", str(text)) + "`"


def _place(look: dict) -> str:
    return f"{look['file']}, line {look['line']}" if look["file"] else "an unknown place"


def says(door: dict) -> str:
    """One plain sentence about an opened address, without its name."""
    lacks = join([LABEL[g] for g in door["missing"]], "or")
    unsure = join([LABEL[g] for g in door["unconfirmed"]])
    if door["is_new"]:
        text = f"is new and can move money without {lacks}" if lacks else "is new and can move money"
    elif door["lost"]:
        text = f"has lost its {join([LABEL[g] for g in door['lost']])}"
        rest = [LABEL[g] for g in door["missing"] if g not in door["lost"]]
        text += f". It already had no {join(rest, 'or')}" if rest else ""
    else:
        text = f"can now move money without {lacks}" if lacks else "can now move money"
    if unsure:
        text += f". MoneyPath cannot prove its {unsure}"
    return text + "."


def title(review: Review) -> str:
    if review.verdict == NOT_CHECKED:
        return "MoneyPath did not check this change"
    if review.opened:
        many = len(review.opened)
        return "This change opens a way to move money" if many == 1 else f"This change opens {many} ways to move money"
    if review.unread:
        return "MoneyPath can no longer read part of this project"
    if review.verdict == BLOCKED:
        return "This project has open ways to move money"
    return "This change opens no new way to move money"


def markdown(review: Review) -> str:
    out = [MARK, f"## {title(review)}", ""]
    for door in review.opened[:MOST]:
        out += [f"**{_code(door['address'])} {_cell(says(door))}**", "", f"Look at {_code(_place(door['look']))}.", ""]
        out += [f"{n}. {_cell(text)}" for n, text in enumerate(door["steps"], 1)]
        if door["why"]:
            out += ["", _cell(door["why"])]
        out.append("")
    if len(review.opened) > MOST:
        out += [f"And {len(review.opened) - MOST} more.", ""]
    if review.risks:
        out += ["### Worth a look", "", "These do not block the change. MoneyPath reads the code and can be wrong here.", ""]
        for risk in review.risks[:MOST]:
            out += [f"**{RISK[risk['kind']]}: {_code(risk['door'])}**", "", _cell(risk["text"]), "", f"Look at {_code(_place(risk))}. {_cell(risk['advice'])}", ""]
    if review.unread:
        out += ["This change adds something MoneyPath cannot read, so it cannot say that the change is safe:", ""]
        out += [f"- {_cell(i['message'])}" + (f" ({_code(_place(i))})" if i["file"] else "") for i in review.unread[:MOST]] + [""]
    # The new file with the checks is long and always the same, so only the edits are shown.
    edits = "".join(p for p in re.split(r"(?m)^(?=--- )", review.patch) if p and not p.startswith("--- /dev/null"))
    if edits and len(edits) <= MAX_PATCH:
        fence = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", edits)), default=0))
        proof = "A new scan found these addresses closed after it." if review.fixed else "It closes only part of the problem."
        out += ["<details><summary>Suggested fix</summary>", "", proof + " The new checks refuse every payment until their keys are set.",
                "", f"{fence}diff", edits.rstrip("\n"), fence, "",
                "It also adds `moneypath_guards.py`. Open this pull request in MoneyPath to get the whole fix.", "", "</details>", ""]
    if review.closed:
        out += [f"**Closed by this change:** {', '.join(_code(a) for a in review.closed[:MOST])}", ""]
    if review.existing:
        tail = "" if review.verdict == BLOCKED and not review.opened and not review.unread else " They do not block this change."
        out += [f"<details><summary>Already open before this change: {len(review.existing)}</summary>", ""]
        out += [f"- {_code(d['address'])} without {join([LABEL[g] for g in d['missing'] + d['unconfirmed']], 'or')}" for d in review.existing[:MOST]]
        out += ["", f"These need care too.{tail}", "", "</details>", ""]
    out += [f"- {_cell(n)}" for n in review.notes] + ([""] if review.notes else [])
    if review.verdict != NOT_CHECKED:
        out.append(f"<sub>Changed files: {len(review.changed)}. Addresses that reach money: {review.ways}. "
                   "MoneyPath reads code and never runs it.</sub>")
    return "\n".join(out).rstrip() + "\n"


def text(review: Review) -> str:
    out = [title(review)]
    for door in review.opened:
        out += [f"  {door['address']} {says(door)}", f"    Look at {_place(door['look'])}"]
    for risk in review.risks:
        out += [f"  Worth a look, does not block. {RISK[risk['kind']]}: {risk['door']}", f"    {risk['text']} ({_place(risk)})"]
    out += [f"  Cannot read: {i['message']} ({_place(i)})" for i in review.unread]
    out += [f"  Closed: {a}" for a in review.closed]
    if review.existing:
        out.append(f"  Already open before this change: {len(review.existing)}")
        out += [f"    {d['address']} without {join([LABEL[g] for g in d['missing'] + d['unconfirmed']], 'or')}" for d in review.existing]
    return "\n".join(re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", line) for line in out + [f"  Note: {n}" for n in review.notes]) + "\n"


def _escape(value: str, extra: bool = False) -> str:
    value = str(value).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if extra else value


def marks(review: Review, prefix: str = "") -> str:
    """GitHub Actions commands that show an error beside the line in the pull request."""
    out = []
    for door in review.opened[:MOST]:
        look = door["look"]
        out.append(f"::error file={_escape(prefix + look['file'], True)},line={int(look['line'])},title={_escape(title(review), True)}"
                   f"::{_escape(door['address'] + ' ' + says(door))}")
    for risk in review.risks[:MOST]:
        out.append(f"::warning file={_escape(prefix + risk['file'], True)},line={int(risk['line'])},title={_escape(RISK[risk['kind']], True)}"
                   f"::{_escape(risk['door'] + ': ' + risk['text'])}")
    for item in review.unread[:MOST]:
        where = f"file={_escape(prefix + item['file'], True)},line={int(item['line'])}," if item["file"] else ""
        out.append(f"::error {where}title=MoneyPath cannot read this::{_escape(item['message'])}")
    return "".join(line + "\n" for line in out)
