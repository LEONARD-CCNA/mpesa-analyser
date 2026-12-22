"""The transactions as CSV or Excel, for checking figures or doing your own analysis."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .analyse import Analysis

COLUMNS = {
    "receipt": "Receipt", "time": "Time", "details": "Details", "status": "Status", "paid_in": "Paid in",
    "withdrawn": "Withdrawn", "balance": "Balance", "type": "Type", "category": "Category", "name": "With",
    "number": "Number", "account": "Account", "fee_for": "Charge for", "balance_ok": "Balance adds up", "reversed": "Reversed later",
}


def table(a: Analysis) -> pd.DataFrame:
    return a.df[list(COLUMNS)].rename(columns=COLUMNS)


def write(a: Analysis, path: str | Path) -> Path:
    path = Path(path)
    t = table(a)
    if path.suffix.lower() == ".csv":
        t.to_csv(path, index=False, date_format="%Y-%m-%d %H:%M:%S")
    elif path.suffix.lower() == ".xlsx":
        cats = a.categories.reset_index().rename(columns={"category": "Category", "amount": "Total", "count": "Payments",
                                                          "share": "Share", "per_month": "Per month"})
        monthly = a.monthly.reset_index()
        monthly["month"] = monthly["month"].astype(str)
        monthly.columns = ["Month", "Income", "Spending", "Charges", "Fuliza", "Transactions", "Difference", "Part month"]
        with pd.ExcelWriter(path, engine="openpyxl") as xl:
            t.to_excel(xl, sheet_name="Transactions", index=False)
            monthly.to_excel(xl, sheet_name="By month", index=False)
            cats.to_excel(xl, sheet_name="By category", index=False)
            for sheet in xl.sheets.values():
                sheet.freeze_panes = "A2"
                for col in sheet.columns:
                    width = max(len(str(c.value or "")) for c in col[:200])
                    sheet.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
                    if col[0].value in ("Paid in", "Withdrawn", "Balance", "Income", "Spending", "Charges", "Fuliza",
                                        "Difference", "Total", "Per month"):
                        for c in col[1:]:
                            c.number_format = "#,##0.00"
                    if col[0].value == "Share":
                        for c in col[1:]:
                            c.number_format = "0.0%"
    else:
        raise ValueError("Export to a .csv or .xlsx file.")
    return path
