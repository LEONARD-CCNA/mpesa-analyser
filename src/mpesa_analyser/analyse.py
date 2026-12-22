"""Turns a parsed statement into a table and the figures the report shows.

Statements count every shilling that moves, so Fuliza you borrowed shows as money in and money you moved to M-Shwari
shows as money out. "Income" and "spending" here leave those internal moves out; the statement's own totals are kept
too, so the two can be compared.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .classify import INTERNAL, KIND_LABEL, category_of, kind_of, load_rules, party_of
from .parse import Statement

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
FEE_FOR = {"sent": "Sending money", "withdrawal": "Withdrawing cash", "paybill": "Pay Bill",
           "buy_goods": "Buy Goods", "airtime": "Airtime", "other": "Other charges"}


def to_frame(statement: Statement, rules_path: str | Path | None = None) -> pd.DataFrame:
    """One row per transaction, oldest first, with its kind, who it was with and its category."""
    rules = load_rules(rules_path)
    records = []
    for r in statement.rows:
        kind = kind_of(r.details)
        party = party_of(r.details)
        records.append({
            "receipt": r.receipt,
            "time": r.time,
            "details": r.details,
            "status": r.status,
            "paid_in": float(r.paid_in),
            "withdrawn": float(r.withdrawn),
            "balance": float(r.balance),
            "kind": kind,
            "type": KIND_LABEL[kind],
            "number": party.number,
            "name": party.name,
            "account": party.account,
            "category": category_of(kind, party, r.details, rules),
            "balance_ok": r.balance_ok,
        })
    df = pd.DataFrame.from_records(records)
    df["time"] = pd.to_datetime(df["time"])
    df["date"] = df["time"].dt.normalize()
    df["month"] = df["time"].dt.to_period("M")
    df["amount"] = df["paid_in"] - df["withdrawn"]
    df["internal"] = df["kind"].isin(INTERNAL)
    done = df["status"] == "COMPLETED"
    df["income"] = df["paid_in"].where(done & ~df["internal"], 0.0)
    df["spending"] = df["withdrawn"].where(done & ~df["internal"], 0.0)

    _net_off_reversals(df)

    # Charges share their transaction's receipt number, which says what they were for.
    kind_by_receipt = df[df["kind"] != "fee"].drop_duplicates("receipt").set_index("receipt")["kind"]
    df["fee_for"] = None
    fees = df["kind"] == "fee"
    df.loc[fees, "fee_for"] = [FEE_FOR.get(kind_by_receipt.get(rc, _fee_kind_from_text(d)), "Other charges")
                               for rc, d in zip(df.loc[fees, "receipt"], df.loc[fees, "details"])]
    return df


REVERSAL_DAYS = 30  # M-Pesa settles reversal requests within days; this leaves room for slow ones


def _net_off_reversals(df: pd.DataFrame) -> None:
    """Takes payments that were reversed out of spending (and income that was taken back out of income).

    A reversal is a separate row that moves the money back, so without this a wrong payment that was returned would
    still count as money spent. Each reversal is matched to one earlier transaction for exactly the same amount:
    the one whose receipt it names, or else the latest within a month. If none fits, nothing is taken off.
    """
    df["reversed"] = False
    done = df["status"] == "COMPLETED"
    for i in df.index[done & (df["kind"] == "reversal")]:
        row = df.loc[i]
        column, amount = ("spending", row["paid_in"]) if row["paid_in"] > 0 else ("income", row["withdrawn"])
        earlier = df[(df.index < i) & (df[column] == amount) & (amount > 0) & (df["kind"] != "fee")]
        named = earlier[[receipt in row["details"].upper() for receipt in earlier["receipt"]]] if len(earlier) else earlier
        recent = earlier[earlier["time"] >= row["time"] - pd.Timedelta(days=REVERSAL_DAYS)]
        match = named if len(named) else recent
        if len(match):
            original = match.index[-1]
            df.loc[original, column] = 0.0
            df.loc[original, "reversed"] = True


def _fee_kind_from_text(details: str) -> str:
    d = details.lower()
    if "withdraw" in d:
        return "withdrawal"
    if "transfer" in d or "send" in d:
        return "sent"
    if "pay bill" in d or "paybill" in d:
        return "paybill"
    if "merchant" in d:
        return "buy_goods"
    return "other"


@dataclass
class Analysis:
    df: pd.DataFrame            # every transaction
    done: pd.DataFrame          # completed ones only
    totals: dict
    monthly: pd.DataFrame
    categories: pd.DataFrame
    fees: dict
    fuliza: dict
    people_sent: pd.DataFrame
    people_received: pd.DataFrame
    businesses: pd.DataFrame
    recurring: pd.DataFrame
    daily_balance: pd.Series
    weekdays: pd.DataFrame
    largest_out: pd.DataFrame
    largest_in: pd.DataFrame
    quality: dict
    holder: str | None
    period: str | None


def analyse(statement: Statement, rules_path: str | Path | None = None) -> Analysis:
    df = to_frame(statement, rules_path)
    done = df[df["status"] == "COMPLETED"].copy()
    if done.empty:
        raise ValueError("The statement has no completed transactions to analyse.")

    first = done.iloc[0]
    opening = first["balance"] - first["amount"]
    start, end = done["time"].min(), done["time"].max()
    days = (end.normalize() - start.normalize()).days + 1
    totals = {
        "start": start, "end": end, "days": days,
        "opening": opening, "closing": done.iloc[-1]["balance"],
        "paid_in": done["paid_in"].sum(), "withdrawn": done["withdrawn"].sum(),
        "income": done["income"].sum(), "spending": done["spending"].sum(),
        "saved": done.loc[done["kind"] == "savings_in", "withdrawn"].sum()
                 - done.loc[done["kind"] == "savings_out", "paid_in"].sum(),
        "count": len(done),
        "reversed": done.loc[done["reversed"], ["paid_in", "withdrawn"]].sum().sum(),
        "reversed_count": int(done["reversed"].sum()),
    }
    totals["net"] = totals["income"] - totals["spending"]
    months = max(days / 30.44, 1)
    totals["spending_per_month"] = totals["spending"] / months
    totals["income_per_month"] = totals["income"] / months

    # Month by month. Months cut short by the statement period are marked, so they aren't mistaken for quiet ones.
    g = done.groupby("month")
    monthly = pd.DataFrame({
        "income": g["income"].sum(),
        "spending": g["spending"].sum(),
        "fees": done[done["kind"] == "fee"].groupby("month")["withdrawn"].sum(),
        "fuliza": done[done["kind"] == "fuliza_draw"].groupby("month")["paid_in"].sum(),
        "transactions": g.size(),
    }).fillna(0.0)
    monthly["net"] = monthly["income"] - monthly["spending"]
    monthly["partial"] = [(p.start_time < start.normalize()) or (p.end_time.normalize() > end.normalize())
                          for p in monthly.index]

    spend = done[done["spending"] > 0]
    categories = (spend.groupby("category")["spending"].agg(["sum", "count"])
                  .sort_values("sum", ascending=False, kind="stable").rename(columns={"sum": "amount"}))
    categories["share"] = categories["amount"] / max(totals["spending"], 1)
    categories["per_month"] = categories["amount"] / months

    fee_rows = done[done["kind"] == "fee"]
    by_type = fee_rows.groupby("fee_for")["withdrawn"].agg(["sum", "count"]).sort_values("sum", ascending=False, kind="stable")
    withdrawals = done[done["kind"] == "withdrawal"]
    sends = done[done["kind"] == "sent"]
    fees = {
        "total": fee_rows["withdrawn"].sum(),
        "count": len(fee_rows),
        "share_of_spending": fee_rows["withdrawn"].sum() / max(totals["spending"], 1),
        "per_month": fee_rows["withdrawn"].sum() / months,
        "by_type": by_type,
        "withdrawals": len(withdrawals),
        "withdrawal_fees": fee_rows.loc[fee_rows["fee_for"] == "Withdrawing cash", "withdrawn"].sum(),
        "sends": len(sends),
        "send_fees": fee_rows.loc[fee_rows["fee_for"] == "Sending money", "withdrawn"].sum(),
        "free_sends": int((sends["receipt"].isin(fee_rows["receipt"]) == False).sum()),  # noqa: E712
    }

    draws = done[done["kind"] == "fuliza_draw"]
    repays = done[done["kind"] == "fuliza_repay"]
    fuliza = {
        "times": len(draws),
        "borrowed": draws["paid_in"].sum(),
        "repaid": repays["withdrawn"].sum(),
        "days": draws["date"].nunique(),
        "months": draws["month"].nunique(),
        "largest": draws["paid_in"].max() if len(draws) else 0.0,
        "first": draws["time"].min() if len(draws) else None,
        "last": draws["time"].max() if len(draws) else None,
    }

    kept = done[~done["reversed"]]  # a payment that came back doesn't belong in who you paid

    def people(kind, column):
        rows = kept[kept["kind"] == kind]
        if rows.empty:
            return pd.DataFrame(columns=["who", "amount", "count"])
        who = rows["name"].fillna("") + rows["number"].map(lambda n: f" ({n})" if n else "")
        out = rows.assign(who=who.str.strip()).groupby("who")[column].agg(["sum", "count"])
        return out.sort_values("sum", ascending=False, kind="stable").rename(columns={"sum": "amount"}).head(8).reset_index()

    shops = kept[kept["kind"].isin(["paybill", "buy_goods"])]
    businesses = (shops.assign(who=shops["name"].fillna(shops["number"]).fillna("Unknown"))
                  .groupby(["who", "category"])["withdrawn"].agg(["sum", "count"])
                  .sort_values("sum", ascending=False, kind="stable").rename(columns={"sum": "amount"}).head(10).reset_index())

    recurring = _recurring(kept)

    daily_balance = done.groupby("date")["balance"].last()
    full_days = pd.date_range(daily_balance.index.min(), daily_balance.index.max(), freq="D")
    daily_balance = daily_balance.reindex(full_days).ffill()

    per_day = spend.groupby("date")["spending"].sum().reindex(full_days, fill_value=0.0)
    weekdays = per_day.groupby(per_day.index.dayofweek).agg(["mean", "sum"])
    weekdays.index = [WEEKDAYS[i] for i in weekdays.index]

    # The largest payment to and from each place, so one monthly bill doesn't fill the whole list.
    cols = ["time", "details", "category", "withdrawn", "paid_in"]
    who = done["name"].fillna(done["details"])
    largest_out = (spend.assign(who=who).sort_values(["spending", "time"], ascending=[False, True], kind="stable")
                   .drop_duplicates("who").head(8)[cols])
    earned = done[done["income"] > 0]
    largest_in = (earned.assign(who=who).sort_values(["income", "time"], ascending=[False, True], kind="stable")
                  .drop_duplicates("who").head(8)[cols])

    ok, checked = statement.balance_checks
    other = done[done["kind"] == "other"]
    quality = {
        "rows": len(df),
        "completed": len(done),
        "not_completed": int((df["status"] != "COMPLETED").sum()),
        "statuses": df.loc[df["status"] != "COMPLETED", "status"].value_counts().to_dict(),
        "balance_ok": ok,
        "balance_checked": checked,
        "unrecognised": len(other),
        "unrecognised_examples": other["details"].head(5).tolist(),
        "pages": statement.pages,
        "skipped_lines": len(statement.skipped_lines),
    }
    return Analysis(df, done, totals, monthly, categories, fees, fuliza, people("sent", "withdrawn"),
                    people("received", "paid_in"), businesses, recurring, daily_balance, weekdays,
                    largest_out, largest_in, quality, statement.holder, statement.period)


def _recurring(done: pd.DataFrame) -> pd.DataFrame:
    """Payments to the same place in at least three different months, for roughly the same amount each time."""
    out = done[done["kind"].isin(["paybill", "buy_goods", "sent"]) & done["name"].notna()]
    rows = []
    for (name, kind), g in out.groupby(["name", "kind"]):
        per_month = g.groupby("month")["withdrawn"].sum()
        if len(per_month) < 3:
            continue
        median = per_month.median()
        steady = (per_month.sub(median).abs() <= max(0.15 * median, 50)).mean()
        if steady < 0.7 or median < 100:
            continue
        rows.append({
            "name": name, "type": KIND_LABEL[kind], "category": g["category"].iloc[0],
            "typical": float(median), "months": len(per_month),
            "day": int(g.groupby("month")["time"].min().dt.day.median()),
            "account": g["account"].dropna().iloc[0] if g["account"].notna().any() else None,
        })
    if not rows:
        return pd.DataFrame(columns=["name", "type", "category", "typical", "months", "day", "account"])
    return pd.DataFrame(rows).sort_values("typical", ascending=False, kind="stable").reset_index(drop=True)
