"""mpesa-analyser: read an M-Pesa statement PDF and see where the money went.

    mpesa-analyser report statement.pdf            writes statement-report.html
    mpesa-analyser summary statement.pdf           prints the main figures
    mpesa-analyser export statement.pdf -o out.xlsx (or .csv)

If the PDF is locked, you're asked for its password. It's never taken on the command line, where it would stay in
your shell history; for scripts, set MPESA_PDF_PASSWORD instead.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from . import __version__
from .analyse import analyse
from .charts import kes
from .classify import RuleError
from .parse import PasswordNeeded, StatementError, read_statement


def _load(path: Path, rules: Path | None, quiet: bool):
    if not path.exists():
        raise SystemExit(f"mpesa-analyser: {path} doesn't exist")
    password = os.environ.get("MPESA_PDF_PASSWORD")
    for attempt in range(3):
        try:
            statement = read_statement(path, password)
            break
        except PasswordNeeded as err:
            if password and attempt and not sys.stdin.isatty():
                raise SystemExit(f"mpesa-analyser: {err}")
            if not sys.stdin.isatty():
                raise SystemExit(f"mpesa-analyser: {err} Set MPESA_PDF_PASSWORD to give it without a prompt.")
            if attempt:
                print(err, file=sys.stderr)
            password = getpass.getpass("Statement password: ")
    else:
        raise SystemExit("mpesa-analyser: the password didn't open the statement after three tries")
    analysis = analyse(statement, rules)
    if not quiet:
        ok, checked = statement.balance_checks
        q = analysis.quality
        print(f"Read {q['rows']} transactions from {q['pages']} pages. {ok} of {checked} balances add up.", file=sys.stderr)
        if ok != checked:
            print("Some rows may have been misread; the figures could be off by those.", file=sys.stderr)
    return analysis


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mpesa-analyser", description="See where your M-Pesa money went.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("statement", type=Path, help="the statement PDF")
        p.add_argument("--rules", type=Path, help="a TOML file of your own category rules (see examples/rules.toml)")
        p.add_argument("-q", "--quiet", action="store_true", help="don't print progress")

    p = sub.add_parser("report", help="write an HTML report")
    common(p)
    p.add_argument("-o", "--output", type=Path, help="where to write it (default: next to the statement)")
    p.add_argument("--hide-names", action="store_true", help="show people as initials, for a report you'll share")
    p = sub.add_parser("summary", help="print the main figures")
    common(p)
    p = sub.add_parser("export", help="write the transactions as CSV or Excel")
    common(p)
    p.add_argument("-o", "--output", type=Path, required=True, help="a .csv or .xlsx file")
    args = parser.parse_args(argv)

    try:
        a = _load(args.statement, args.rules, args.quiet)
        if args.command == "report":
            from .report import render
            out = args.output or args.statement.with_name(args.statement.stem + "-report.html")
            out.write_text(render(a, hide_names=args.hide_names, custom_rules=bool(args.rules)), encoding="utf-8")
            print(f"Wrote {out}")
        elif args.command == "export":
            from .export import write
            print(f"Wrote {write(a, args.output)}")
        else:
            print_summary(a)
    except (StatementError, RuleError, ValueError) as err:
        print(f"mpesa-analyser: {err}", file=sys.stderr)
        return 1
    return 0


def print_summary(a) -> None:
    t = a.totals
    lines = [
        f"{t['start']:%d %b %Y} to {t['end']:%d %b %Y}, {t['count']:,} transactions",
        "",
        f"  Income        KES {kes(t['income']):>10}   ({kes(t['income_per_month'])} a month)",
        f"  Spending      KES {kes(t['spending']):>10}   ({kes(t['spending_per_month'])} a month)",
        f"  Difference    KES {kes(t['net']):>10}",
        f"  To savings    KES {kes(t['saved']):>10}",
        f"  Charges       KES {kes(a.fees['total']):>10}   ({a.fees['count']} charges)",
        f"  Fuliza        KES {kes(a.fuliza['borrowed']):>10}   ({a.fuliza['times']} times)",
        *([f"  Reversed      KES {kes(t['reversed']):>10}   ({t['reversed_count']} returned, not counted above)"]
          if t["reversed_count"] else []),
        "",
        "Spending by category",
    ]
    for cat, row in a.categories.head(10).iterrows():
        lines.append(f"  {cat:<24} {kes(row['amount']):>10}  {row['share']:>5.0%}")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
