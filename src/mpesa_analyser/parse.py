"""Reads the detailed-statement table out of an M-Pesa statement PDF.

Statements differ in small ways: "Paid in"/"Withdraw" or "Paid In"/"Withdrawn", COMPLETED or Completed, withdrawals
shown as 500.00 or -500.00, empty cells instead of 0.00, and details or times wrapped onto a second line. So instead of
trusting a table extractor, this works from the characters on the page:

1. Drop anything that isn't ordinary text, such as a watermark or stamp (large or rotated characters).
2. Find the header row on each page and take the column edges from where its words start.
3. Group characters into lines, and lines into rows: a row starts at a line whose first column holds a receipt number,
   and takes the lines under it until the next receipt or anything else in the first column, like a footer.
4. Read the amounts from the right of the row, then check every row against the running balance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import BinaryIO

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

RECEIPT = re.compile(r"^[A-Z0-9]{10}$")
DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
TIME = re.compile(r"(\d{1,2}:\d{2}:\d{2})")
MONEY = re.compile(r"^-?[\d,]*\d\.\d{2}$")
STATUSES = {"COMPLETED", "FAILED", "CANCELLED", "PENDING", "REVERSED", "DECLINED", "EXPIRED"}


class StatementError(Exception):
    """The file can't be read as a statement, with a message that says why."""


class PasswordNeeded(StatementError):
    """The PDF is locked and no password, or the wrong one, was given."""


@dataclass
class Row:
    receipt: str
    time: datetime
    details: str
    status: str
    paid_in: Decimal
    withdrawn: Decimal
    balance: Decimal
    page: int
    balance_ok: bool | None = None  # filled in by check_balances


@dataclass
class Statement:
    rows: list[Row]                  # oldest first
    holder: str | None = None
    period: str | None = None
    pages: int = 0
    skipped_lines: list[str] = field(default_factory=list)

    @property
    def completed(self) -> list[Row]:
        return [r for r in self.rows if r.status == "COMPLETED"]

    @property
    def balance_checks(self) -> tuple[int, int]:
        """(rows whose balance adds up, rows checked)."""
        checked = [r for r in self.rows if r.balance_ok is not None]
        return sum(r.balance_ok for r in checked), len(checked)


def to_money(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None


# ---- page geometry ----

@dataclass
class Columns:
    """Where each column starts, in points from the left of the page."""

    time: float
    details: float
    status: float
    paid_in: float      # centre of the header word(s)
    withdrawn: float
    header_bottom: float

    def of(self, x: float) -> str:
        if x < self.time - 1:
            return "receipt"
        if x < self.details - 1:
            return "time"
        if x < self.status - 1:
            return "details"
        return "right"


def _plain_text(page):
    """The page without watermarks and stamps: they are big or rotated, ordinary statement text is neither."""
    return page.filter(lambda o: o.get("object_type") != "char" or (o.get("upright", True) and o.get("size", 0) <= 13))


def _lines(chars, tolerance=2.0):
    """Groups characters into lines by their vertical position, each sorted left to right."""
    lines: list[list[dict]] = []
    for ch in sorted(chars, key=lambda c: (round(c["top"], 1), c["x0"])):
        if lines and abs(lines[-1][0]["top"] - ch["top"]) <= tolerance:
            lines[-1].append(ch)
        else:
            lines.append([ch])
    return [sorted(line, key=lambda c: c["x0"]) for line in lines]


def _words(chars, gap=1.6):
    """Joins characters into words where the space between them is small, giving (text, x0, x1)."""
    words: list[list] = []
    for ch in chars:
        if ch["text"].isspace():
            continue
        if words and ch["x0"] - words[-1][2] <= gap:
            words[-1][0] += ch["text"]
            words[-1][2] = ch["x1"]
        else:
            words.append([ch["text"], ch["x0"], ch["x1"]])
    return [tuple(w) for w in words]


def _spaced(line, gap=1.6):
    """The line as text, with a space wherever characters are far apart, and the x range of every character."""
    text, spans = [], []
    prev = None
    for ch in line:
        if ch["text"].isspace():
            continue
        if prev is not None and ch["x0"] - prev > gap:
            text.append(" ")
            spans.append((prev, ch["x0"]))
        text.append(ch["text"])
        spans.append((ch["x0"], ch["x1"]))
        prev = ch["x1"]
    return "".join(text), spans


def _find_columns(lines) -> tuple[Columns, int] | None:
    """Finds the header row by its words, even when two of them run together (like "StatusPaid in")."""
    for i, line in enumerate(lines):
        text, spans = _spaced(line)
        low = text.lower()
        if "receipt" not in low or "balance" not in low:
            continue

        def start(pattern):
            m = re.search(pattern, low)
            return spans[m.start()][0] if m else None

        def centre(pattern):
            m = re.search(pattern, low)
            return (spans[m.start()][0] + spans[m.end() - 1][1]) / 2 if m else None

        time = start(r"completion|date|time")
        details = start(r"details|description")
        status = start(r"transaction\s*status|transaction|status")
        paid_in = centre(r"paid\s*in|money\s*in")
        withdrawn = centre(r"withdrawn|withdrawals?|withdraw|paid\s*out|money\s*out")
        if None in (time, details, status, paid_in, withdrawn) or not (time < details < status < paid_in):
            continue
        return Columns(time, details, status, paid_in, withdrawn, max(c["bottom"] for c in line)), i
    return None


# ---- reading ----

def read_statement(source: str | Path | BinaryIO, password: str | None = None) -> Statement:
    """Reads every transaction in a statement PDF. Raises PasswordNeeded or StatementError with a readable message."""
    try:
        pdf = pdfplumber.open(source, password=password or "")
    except PDFPasswordIncorrect as err:
        raise PasswordNeeded("This statement is locked. Enter its password." if not password
                             else "That password doesn't open this statement.") from err
    except Exception as err:  # pdfplumber wraps pdfminer's errors, and files that aren't PDFs fail in many ways
        if any(isinstance(a, PDFPasswordIncorrect) for a in getattr(err, "args", ())):
            raise PasswordNeeded("This statement is locked. Enter its password." if not password
                                 else "That password doesn't open this statement.") from err
        raise StatementError(f"This doesn't look like a PDF statement ({type(err).__name__}).") from err

    rows: list[Row] = []
    holder = period = None
    skipped: list[str] = []
    columns: Columns | None = None
    with pdf:
        for number, page in enumerate(pdf.pages, 1):
            lines = _lines(_plain_text(page).chars)
            found = _find_columns(lines)
            if found:
                columns, header_at = found
                body = lines[header_at + 1:]
                for line in lines[:header_at]:
                    text = "".join(c["text"] for c in line)
                    if holder is None and (m := re.search(r"(?:Customer\s*Name|Name)\s*:\s*(.+)", text, re.I)):
                        holder = m.group(1).strip()
                    if period is None and (m := re.search(r"Statement\s*Period\s*:\s*(.+)", text, re.I)):
                        period = m.group(1).strip()
            elif columns:
                body = lines  # a page that continues the table without repeating the header
            else:
                continue
            _read_rows(body, columns, number, rows, skipped)
        pages = len(pdf.pages)
    if not rows:
        raise StatementError("No transactions found. Is this the detailed M-Pesa statement, with a table of receipts?")
    rows = _fill_single_amounts(rows)
    rows.reverse()  # statements list the newest first
    check_balances(rows)
    return Statement(rows, holder, period, pages, skipped)


def _read_rows(lines, cols: Columns, page: int, rows: list[Row], skipped: list[str]) -> None:
    current: dict | None = None
    last_bottom = None

    def finish():
        nonlocal current
        if current:
            row = _make_row(current, cols, page)
            if row:
                rows.append(row)
            else:
                skipped.append(" ".join(current["receipt"] + current["time"] + current["details"]))
        current = None

    for line in lines:
        parts: dict[str, list] = {"receipt": [], "time": [], "details": [], "right": []}
        for ch in line:
            parts[cols.of((ch["x0"] + ch["x1"]) / 2)].append(ch)
        receipt_words = [w[0] for w in _words(parts["receipt"])]
        top = min(c["top"] for c in line)
        starts_row = len(receipt_words) == 1 and RECEIPT.match(receipt_words[0]) and parts["time"]
        if starts_row:
            finish()
            current = {"receipt": receipt_words, "time": [], "details": [], "right": []}
        elif current is None or receipt_words or (last_bottom is not None and top - last_bottom > 14):
            # Something in the first column that isn't a receipt (a footer, a disclaimer), or a big gap: the row ended.
            finish()
            continue
        for key in ("time", "details", "right"):
            current[key].extend(w[0] for w in _words(parts[key]))
        last_bottom = max(c["bottom"] for c in line)
        current.setdefault("right_words", []).extend(_words(parts["right"]))
    finish()


def _make_row(raw: dict, cols: Columns, page: int) -> Row | None:
    when = " ".join(raw["time"])
    d, t = DATE.search(when), TIME.search(when)
    if not d:
        return None
    try:
        time = datetime.strptime(f"{d.group(1)} {t.group(1) if t else '00:00:00'}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    status_words, amounts = [], []
    for text, x0, x1 in raw.get("right_words", []):
        if MONEY.match(text):
            amounts.append((to_money(text), (x0 + x1) / 2))
        elif text.isalpha():
            status_words.append(text)
    if not amounts:
        return None
    status = next((w.upper() for w in status_words if w.upper() in STATUSES), " ".join(status_words).upper() or "UNKNOWN")
    balance = amounts[-1][0]
    rest = amounts[:-1]
    paid_in = withdrawn = Decimal("0")
    unknown = None
    if len(rest) >= 2:
        paid_in, withdrawn = abs(rest[-2][0]), abs(rest[-1][0])
    elif len(rest) == 1:
        value, x = rest[0]
        if value < 0:
            withdrawn = -value
        elif abs(x - cols.paid_in) < abs(x - cols.withdrawn) - 8:
            paid_in = value
        elif abs(x - cols.withdrawn) < abs(x - cols.paid_in) - 8:
            withdrawn = value
        else:
            unknown = value  # settled from the running balance in _fill_single_amounts
    row = Row(raw["receipt"][0], time, " ".join(raw["details"]).strip(), status, paid_in, withdrawn, balance, page)
    row._unknown = unknown  # type: ignore[attr-defined]
    return row


def _fill_single_amounts(rows: list[Row]) -> list[Row]:
    """For a lone amount we couldn't place by position, the balance of the row below (older) tells which way it went."""
    for i, row in enumerate(rows):
        value = getattr(row, "_unknown", None)
        if value is None:
            continue
        older = next((r for r in rows[i + 1:] if r.status == "COMPLETED"), None)
        if older is not None and older.balance - value == row.balance:
            row.withdrawn = value
        else:
            row.paid_in = value
    for row in rows:
        row.__dict__.pop("_unknown", None)
    return rows


def check_balances(rows: list[Row]) -> None:
    """Marks each completed row whose balance equals the previous balance plus what came in, minus what went out.

    Rows in the same second can be listed in either order, so a row also passes if it adds up against the row after it.
    """
    done = [r for r in rows if r.status == "COMPLETED"]
    for i, row in enumerate(done):
        if i == 0:
            continue
        expected = done[i - 1].balance + row.paid_in - row.withdrawn
        ok = expected == row.balance
        if not ok and i + 1 < len(done) and done[i + 1].time == row.time:
            ok = done[i + 1].balance + row.paid_in - row.withdrawn == row.balance or \
                done[i - 1].balance + done[i + 1].paid_in - done[i + 1].withdrawn + row.paid_in - row.withdrawn == row.balance
        row.balance_ok = ok
