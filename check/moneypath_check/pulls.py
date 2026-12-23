"""Gets the two versions of a public pull request from GitHub, by its link."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

from . import comment
from .review import Review, review, review_files
from .workspace import CheckError, _download, unpack

PULL = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})/pull/([0-9]{1,9})(?:/[a-z]*)?/?(?:[?#].*)?$")
SHA = re.compile(r"^[0-9a-f]{40}$")
EXAMPLES = {
    "risky": ("Add quick refunds", "Support asked for faster refunds."),
    "someone-else": ("Transfer between accounts", "It has a login, an amount limit and an approval."),
    "lost-login": ("Let partners start payouts", "The login got in their way."),
    "raised-limit": ("Raise the payout limit", "The biggest sellers complained."),
    "late-check": ("Make payouts faster", "The same three lines, in another order."),
    "harmless": ("Show the account name with the balance", "A small change to what the app shows."),
}


def answer(found: Review, name: str, title: str, files: dict[str, bytes] | None = None) -> dict:
    """What the page needs: the review, the comment as GitHub would get it, and the code around each spot."""
    out = {**found.to_dict(), "name": name, "title": title, "headline": comment.title(found), "comment": comment.markdown(found)}
    for door, sent in zip(found.opened, out["opened"]):
        look = door["look"]
        lines = ((files or {}).get(look["file"], b"").decode("utf-8-sig", "replace")).splitlines()
        first = max(1, look["line"] - 4)
        sent["says"], sent["code"] = comment.says(door), {
            "file": look["file"], "line": look["line"], "first": first, "lines": [t[:400] for t in lines[first - 1:look["line"] + 5]]}
    return out


def example(folder: Path, name: str) -> dict:
    title, _ = EXAMPLES[name]
    after = {p.relative_to(folder / name).as_posix(): p.read_bytes() for p in sorted((folder / name).rglob("*")) if p.is_file()}
    return answer(review(folder / "before", folder / name), "quickpay (made up)", title, after)


def from_zips(before: bytes, after: bytes, name: str, title: str) -> dict:
    """Both versions were fetched by somebody else, as on the hosted site, where the browser does it."""
    old, _ = unpack(before)
    new, _ = unpack(after)
    return answer(review_files(old, new), name, title[:200], new)


def from_github(link: str, fetch: Callable[[str], bytes] = _download) -> dict:
    match = PULL.match(link.strip())
    if not match or match[2] in (".", ".."):
        raise CheckError("Give the link of a pull request, such as https://github.com/owner/project/pull/12")
    owner, project, number = match.groups()
    api = f"https://api.github.com/repos/{owner}/{project}"

    def ask(path: str) -> dict:
        try:
            data = json.loads(fetch(f"{api}/{path}"))
        except ValueError:
            raise CheckError("GitHub sent an answer that could not be read.", 502) from None
        return data if isinstance(data, dict) else {}

    pull = ask(f"pulls/{number}")
    base, head = ((pull.get(side) or {}).get("sha") or "" for side in ("base", "head"))
    if not SHA.match(str(base)) or not SHA.match(str(head)):
        raise CheckError("GitHub did not say which versions this pull request compares.", 502)
    # Compare with the point where the work started, so that newer work on the main branch is not blamed on it.
    start = (ask(f"compare/{base}...{head}?per_page=1").get("merge_base_commit") or {}).get("sha") or base
    if not SHA.match(str(start)):
        raise CheckError("GitHub did not say where this pull request started.", 502)
    zips = f"https://codeload.github.com/{owner}/{project}/zip"
    before, _ = unpack(fetch(f"{zips}/{start}"))
    after, _ = unpack(fetch(f"{zips}/{head}"))
    return answer(review_files(before, after), f"{owner}/{project}#{number}", str(pull.get("title") or "")[:200], after)
