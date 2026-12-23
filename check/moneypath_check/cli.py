"""moneypath-review BEFORE AFTER: judge a change without a setup file.

Exit codes: 0 no new way to move money (or nothing to check), 1 the change is blocked, 2 the tool could not run.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from moneypath.model import ToolError

from . import comment
from .review import BLOCKED, review
from .workspace import CheckError


def main(argv: list[str] | None = None) -> int:
    options = argparse.ArgumentParser(
        prog="moneypath-review", description="Does this change open a way to move money? No setup file is needed.",
        epilog="Exit codes: 0 no new way to move money, 1 blocked, 2 tool error.")
    options.add_argument("before", metavar="BEFORE", type=Path)
    options.add_argument("after", metavar="AFTER", type=Path)
    options.add_argument("--format", choices=("text", "json", "markdown", "github"), default="text",
                         help="github prints marks for the lines of a pull request")
    options.add_argument("--comment-file", type=Path, help="also write the pull request comment to this file")
    options.add_argument("--fail-on", choices=("new", "any"), default="new",
                         help="new: only what this change opens (default). any: old problems too")
    options.add_argument("--limit", type=int, default=5_000_000, help="largest amount allowed, in the units the code uses")
    options.add_argument("--prefix", default="", help="folder of this project inside the repository, for the marks")
    args = options.parse_args(argv)
    try:
        for folder in (args.before, args.after):
            if not folder.is_dir():
                raise CheckError(f"{folder} is not a folder")
        if args.limit <= 0:
            raise CheckError("--limit must be above zero")
        found = review(args.before, args.after, args.limit, args.fail_on)
        words = comment.markdown(found)
        if args.comment_file:
            args.comment_file.write_text(words, "utf-8", newline="\n")
        prefix = args.prefix.strip("/").removeprefix("./")
        sys.stdout.write({"text": lambda: comment.text(found), "markdown": lambda: words,
                          "json": lambda: json.dumps(found.to_dict(), indent=2, sort_keys=True) + "\n",
                          "github": lambda: comment.marks(found, f"{prefix}/" if prefix not in ("", ".") else "")}[args.format]())
        return 1 if found.verdict == BLOCKED else 0
    except (CheckError, ToolError) as error:
        print(f"moneypath-review: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like a pass
        print(f"moneypath-review: internal error ({error.__class__.__name__}: {error})", file=sys.stderr)
        return 2


def entry() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    raise SystemExit(main())


if __name__ == "__main__":
    entry()
