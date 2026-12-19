"""The HTML report: one file, no outside resources, readable offline and printable."""

from __future__ import annotations

import re
from datetime import datetime
from importlib import resources

import pandas as pd
from jinja2 import Environment, select_autoescape
from markupsafe import Markup

from . import charts
from .analyse import Analysis
from .charts import kes


def date(d, year: bool = False) -> str:
    """1 Jun or 1 Jun 2026, without strftime's platform-specific no-padding flag."""
    return f"{d.day} {d:%b}" + (f" {d:%Y}" if year else "")


def signed(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "") + kes(abs(v))


def pct(v: float, places: int = 0) -> str:
    return f"{v * 100:.{places}f}%"


def hide_name(who: str | None) -> str | None:
    """Initials for names and only the last digits of numbers, for a report you want to share."""
    if not who:
        return who
    number = re.search(r"\(([0-9*]+)\)", who)
    name = re.sub(r"\s*\([0-9*]+\)", "", who).strip()
    initials = ". ".join(w[0] for w in name.split() if w[:1].isalpha()) + ("." if name else "")
    tail = f" (…{number.group(1)[-3:]})" if number else ""
    return (initials + tail).strip()


def render(a: Analysis, *, hide_names: bool = False, custom_rules: bool = False, now: datetime | None = None) -> str:
    env = Environment(autoescape=select_autoescape(default=True, default_for_string=True))
    template = env.from_string(resources.files(__package__).joinpath("report.html.j2").read_text(encoding="utf-8"))
    anon = hide_name if hide_names else (lambda s: s)

    monthly = a.monthly
    labels = [p.strftime("%b") if i and p.month != 1 else p.strftime("%b %Y") for i, p in enumerate(monthly.index)]
    notes = ["part" if part else "" for part in monthly["partial"]]
    monthly_chart = charts.columns(labels, [("Income", monthly["income"].tolist(), "s1"),
                                            ("Spending", monthly["spending"].tolist(), "s2")],
                                   notes=notes, label="Income and spending by month")
    months = [{"label": p.strftime("%B %Y"), **row} for p, row in zip(monthly.index, monthly.to_dict("records"))]

    cats = a.categories.reset_index()
    categories = [{"name": r["category"], **r} for r in cats.to_dict("records")]
    category_chart = charts.ranked_bars([(c["name"], c["amount"]) for c in categories], label="Spending by category")

    by_type = a.fees["by_type"]
    fee_parts = [(name, float(row["sum"]), "s1" if i == 0 else "s2") for i, (name, row) in enumerate(by_type.head(2).iterrows())]
    if len(by_type) > 2:
        rest = float(by_type["sum"].iloc[2:].sum())
        fee_parts[-1] = ("Other charges", fee_parts[-1][1] + rest, "s2") if len(fee_parts) == 2 else fee_parts[-1]
    fee_split = charts.split_bar(fee_parts, label="M-Pesa charges by what they were for") if len(fee_parts) > 1 else ""
    other_fees = [{"name": n, "amount": r["sum"], "count": int(r["count"])} for n, r in by_type.iterrows()
                  if n not in ("Sending money", "Withdrawing cash")]

    balance = a.daily_balance
    weekly = [(d, v) for d, v in balance.items() if d.dayofweek == 6 or d == balance.index[-1]]

    wd = a.weekdays
    busiest = wd["mean"].idxmax()

    def rows(df, column):
        return [{"what": anon(_short(r["details"])) if "*" in r["details"] else _short(r["details"]), "when": date(r["time"], True), "category": r["category"],
                 "amount": r[column]} for r in df.to_dict("records")]

    def people(df):
        return [{**r, "who": anon(r["who"])} for r in df.to_dict("records")]

    return template.render(
        holder=a.holder, t=a.totals, fees=a.fees, fuliza=a.fuliza, q=a.quality,
        kes=kes, pct=pct, signed=signed, date=date,
        monthly_chart=Markup(monthly_chart), months=months, any_partial=bool(monthly["partial"].any()),
        category_chart=Markup(category_chart), categories=categories, custom_rules=custom_rules,
        businesses=a.businesses.to_dict("records"),
        recurring=[{**r, "account": r["account"] if isinstance(r["account"], str) else None,
                    "name": anon(r["name"]) if r["type"] == "Sent to people" else r["name"]}
                   for r in a.recurring.to_dict("records")],
        fee_split=Markup(fee_split), fee_parts=fee_parts, other_fees=other_fees,
        balance_chart=Markup(charts.balance_line(balance, label="Balance at the end of each day")),
        weekly_balance=weekly,
        weekday_chart=Markup(charts.weekday_columns(wd, label="Spending on an average day of the week")),
        weekdays=list(wd.iterrows()), busiest=busiest, busiest_value=wd.loc[busiest, "mean"],
        people_sent=people(a.people_sent), people_received=people(a.people_received),
        largest_out=rows(a.largest_out, "withdrawn"), largest_in=rows(a.largest_in, "paid_in"),
        generated=date(now or datetime.now(), True),
    )


def _short(details: str) -> str:
    """The useful part of a details line: who it was with."""
    m = re.search(r"(?:to|from|till)\s+[0-9*]{4,14}\s*-\s*(.+?)(?:\s+acc\.|\s+via api|\s+by\s*$|$)", details, re.I)
    if m:
        number = re.search(r"([0-9*]{4,14})\s*-", details)
        return f"{m.group(1).strip()} ({number.group(1)})" if number and "*" in number.group(1) else m.group(1).strip()
    return details
