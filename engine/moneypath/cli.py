"""Command line tool.

Exit codes: 0 safe, 1 unsafe or unknown, 2 the tool could not run.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__, ai, fix, report
from .model import SAFE, UNKNOWN, ToolError
from .scan import diff, scan


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(
        prog="moneypath", description="Can money leave without the required approval?",
        epilog="Exit codes: 0 safe, 1 unsafe or unknown, 2 tool error.")
    main.add_argument("--version", action="version", version=f"moneypath {__version__}")
    commands = main.add_subparsers(dest="command", required=True)
    one = commands.add_parser("scan", help="check one project folder")
    one.add_argument("path", metavar="PATH")
    two = commands.add_parser("diff", help="compare two versions of a project")
    two.add_argument("before", metavar="BEFORE")
    two.add_argument("after", metavar="AFTER")
    for sub in (one, two):
        sub.add_argument("--format", choices=("text", "json", "markdown", "sarif"), default="text")
        sub.add_argument("--suggest-fix", action="store_true", help="try a fix on a temporary copy and scan again")
        sub.add_argument("--strict-approvals", action="store_true",
                         help="also fail when an approval is not proven to be about the recipient and amount paid")
    return main


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "scan":
            result, before, after = scan(args.path), None, args.path
        else:
            result, before, after = diff(args.before, args.after), args.before, args.after
        output = report.to_dict(result)
        failed = result.status != SAFE
        if args.strict_approvals and output["weak_approvals"] and not failed:
            output["result"], failed = UNKNOWN, True
        if args.suggest_fix and (found := fix.suggest(after, result, before)):
            output["fix"] = found.to_dict()
        try:
            provider = ai.load_provider()
        except Exception as error:
            print(f"moneypath: the AI provider could not start ({error.__class__.__name__})", file=sys.stderr)
            provider = None
        output = ai.add_wording(output, provider)
        if args.format in ("json", "sarif"):
            if args.format == "sarif":
                output = report.to_sarif(output)
            text = json.dumps(output, indent=2, sort_keys=True) + "\n"
        else:
            text = report.to_text(output) if args.format == "text" else report.to_markdown(output)
        sys.stdout.write(text)
        return 1 if failed else 0
    except ToolError as error:
        print(f"moneypath: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like SAFE or like a finding
        print(f"moneypath: internal error ({error.__class__.__name__}: {error})", file=sys.stderr)
        return 2


def entry() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    raise SystemExit(main())


if __name__ == "__main__":
    entry()
