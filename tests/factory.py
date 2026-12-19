"""Synthetic statements for tests and the demo.

Every page carries a large "SAMPLE DATA, NOT A REAL STATEMENT" watermark, there is no company branding, and the
account holder is fictional. The only things copied from real statements are the column layout and the wording of
transaction details, because those are what the parser has to understand.
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

D = Decimal


@dataclass
class Txn:
    time: datetime
    details: str
    paid_in: Decimal = D("0")
    withdrawn: Decimal = D("0")
    status: str = "COMPLETED"
    receipt: str = ""
    balance: Decimal = D("0")


# Approximate send-money and agent-withdrawal charges, enough to make realistic fee rows.
SEND_FEES = [(100, 0), (500, 7), (1000, 13), (1500, 23), (2500, 33), (3500, 53), (5000, 57), (7500, 78), (10000, 90),
             (15000, 100), (20000, 105), (250000, 108)]
WITHDRAW_FEES = [(100, 11), (2500, 29), (3500, 52), (5000, 69), (7500, 87), (10000, 115), (15000, 167), (20000, 185),
                 (250000, 197)]


def fee(table, amount: Decimal) -> Decimal:
    for top, charge in table:
        if amount <= top:
            return D(charge)
    return D(table[-1][1])


@dataclass
class Ledger:
    """Builds a statement by applying transactions in time order, keeping the running balance right."""

    rng: random.Random
    balance: Decimal = D("0")
    rows: list[Txn] = field(default_factory=list)

    def receipt(self) -> str:
        return "T" + "".join(self.rng.choice(string.ascii_uppercase + string.digits) for _ in range(9))

    fuliza_limit: Decimal = D("5000")

    def owed(self) -> Decimal:
        drawn = sum((t.paid_in for t in self.rows if t.details == "OverDraft of Credit Party"), D(0))
        repaid = sum((t.withdrawn for t in self.rows if t.details.startswith("OD Loan Repayment")), D(0))
        return drawn - repaid

    def pay(self, t: Txn, charge: Decimal = D("0"), charge_text: str = "") -> Txn | None:
        """Pays from the balance, borrowing the shortfall from Fuliza up to its limit, or skips the payment."""
        short = t.withdrawn + charge - self.balance
        if short > 0:
            if self.owed() + short > self.fuliza_limit:
                return None
            self.add(Txn(t.time - timedelta(seconds=3), "OverDraft of Credit Party", paid_in=short))
        return self.add(t, charge, charge_text)

    def add(self, t: Txn, charge: Decimal = D("0"), charge_text: str = "") -> Txn:
        t.receipt = t.receipt or self.receipt()
        if t.status != "COMPLETED":
            t.balance = self.balance
            self.rows.append(t)
            return t
        self.balance += t.paid_in - t.withdrawn
        t.balance = self.balance
        self.rows.append(t)
        if charge:
            self.balance -= charge
            self.rows.append(Txn(t.time, charge_text, withdrawn=charge, receipt=t.receipt, balance=self.balance))
        return t


PEOPLE = ["0722***418 AMANI MFANO SNR", "0711***902 NJERI WAMBUI", "0733***215 BRIAN OTIENO", "0720***664 FAITH CHEPKOECH",
          "0745***130 KEVIN MUTUA", "0798***551 GRACE ACHIENG"]
RIDES = ["BOLT", "UBER KENYA"]


def story(seed: int = 7, start: datetime = datetime(2026, 5, 25), months: int = 6) -> list[Txn]:
    """Six months of a fictional young professional in Nairobi: salary, rent, bills, shopping, family, Fuliza."""
    rng = random.Random(seed)
    led = Ledger(rng)
    day = start
    end = start + timedelta(days=round(months * 30.44))
    while day < end:
        clock = [day.replace(hour=6)]

        def at(h, m=None):
            # Times only move forward within a day, so the running balance follows the order on the statement.
            t = day.replace(hour=h, minute=rng.randrange(60) if m is None else m, second=rng.randrange(60))
            if t <= clock[0]:
                t = min(clock[0] + timedelta(minutes=rng.randrange(1, 40), seconds=rng.randrange(60)),
                        day.replace(hour=23, minute=59, second=59))
            clock[0] = t
            return t

        dom = day.day
        if dom == 25:  # salary
            led.add(Txn(at(9), "Business Payment from 3016655 - MFANO TECH SOLUTIONS LTD via API. Original conversation ID is AG_2026_" + led.receipt()[:6],
                        paid_in=D("82000")))
            led.pay(Txn(at(10), "M-Shwari Deposit", withdrawn=D("8000")))
            led.pay(Txn(at(20), "Pay Bill Online to 4002011 - MAKAO BORA HOMES Acc. B7-ROYSAMBU", withdrawn=D("22000")))
        if dom == 1:  # internet
            led.pay(Txn(at(19), "Pay Bill Online to 444900 - ZUKU Acc. 99102231", withdrawn=D("2999")))
        if dom == 3:  # send money home
            amt = D(rng.choice([3000, 4000, 5000]))
            led.pay(Txn(at(12), "Customer Transfer to 0722***418 - AMANI MFANO SNR", withdrawn=amt),
                    fee(SEND_FEES, amt), "Customer Transfer of Funds Charge")
        if dom in (6, 20):  # electricity tokens
            led.pay(Txn(at(20), "Pay Bill Online to 888880 - KPLC PREPAID Acc. 37188004211", withdrawn=D(rng.choice([1000, 1500]))))
        if dom == 10:
            led.pay(Txn(at(15), "Pay Bill Online to 444400 - NAIROBI WATER Acc. 1120034", withdrawn=D(rng.randrange(600, 1100))))
        if dom == 15 and rng.random() < 0.5:
            led.add(Txn(at(14), "M-Shwari Withdraw", paid_in=D("3000")))

        # Everyday spending: a big shop on Saturdays, small things most days.
        buys = []
        if day.weekday() == 5:
            buys.append(("5174532", "NAIVAS SUPERMARKET THIKA RD", (2500, 6000)))
        if rng.random() < 0.5:
            buys.append(rng.choice([("8803121", "QUICKMART ROYSAMBU", (200, 1500)), ("6633011", "MAMA NJOKI VEGETABLES", (100, 500))]))
        if rng.random() < 0.18:
            buys.append(("9001447", "JAVA HOUSE TRM", (450, 1200)))
        if rng.random() < 0.04:
            buys.append(("7712085", "GOODLIFE PHARMACY", (250, 1800)))
        for till, name, (lo, hi) in buys:
            amt = D(rng.randrange(lo, hi))
            led.pay(Txn(at(rng.randrange(8, 21)), f"Merchant Payment Online to {till} - {name}", withdrawn=amt))
        if rng.random() < 0.4:
            ride = rng.choice(RIDES)
            amt = D(rng.randrange(180, 700))
            led.pay(Txn(at(rng.choice([7, 8, 18, 19, 22])), f"Merchant Payment to 50{rng.randrange(10000, 99999)} - {ride}", withdrawn=amt))
        if rng.random() < 0.3:
            amt = D(rng.choice([20, 50, 99, 100, 250]))
            if led.balance >= amt:
                led.add(Txn(at(rng.randrange(7, 23)), "Customer Bundle Purchase to 4093441 - SAFARICOM DATA BUNDLES by", withdrawn=amt))
        if rng.random() < 0.15:
            amt = D(rng.choice([50, 100, 200]))
            if led.balance >= amt:
                led.add(Txn(at(rng.randrange(7, 23)), "Airtime Purchase", withdrawn=amt))
        if rng.random() < 0.12:
            who = rng.choice(PEOPLE[1:])
            amt = D(rng.randrange(2, 30) * 100)
            if led.balance - amt - fee(SEND_FEES, amt) > 0:
                led.add(Txn(at(rng.randrange(9, 22)), f"Customer Transfer to {who[:10]} - {who[11:]}", withdrawn=amt),
                        fee(SEND_FEES, amt), "Customer Transfer of Funds Charge")
        if rng.random() < 0.1:
            who = rng.choice(PEOPLE[1:])
            led.add(Txn(at(rng.randrange(9, 22)), f"Funds received from {who[:10]} - {who[11:]}", paid_in=D(rng.randrange(2, 25) * 100)))
        if rng.random() < 0.07:
            amt = D(rng.choice([1000, 2000, 3000]))
            if led.balance - amt - fee(WITHDRAW_FEES, amt) > 0:
                led.add(Txn(at(rng.randrange(9, 20)), "Customer Withdrawal At Agent Till 223344 - MWANGI COMMS ROYSAMBU", withdrawn=amt),
                        fee(WITHDRAW_FEES, amt), "Withdrawal Charge")
        if rng.random() < 0.02:
            led.add(Txn(at(rng.randrange(9, 20)), "Merchant Payment Online to 5174532 - NAIVAS SUPERMARKET THIKA RD",
                        withdrawn=D("1200"), status="FAILED"))
        # Repay Fuliza when money comes in
        owed = led.owed()
        if owed > 0 and led.balance > owed + 1000:
            led.add(Txn(at(23, 30), "OD Loan Repayment to 232323 - M-PESA Overdraw", withdrawn=owed))
        day += timedelta(days=1)
    return led.rows


# ---- rendering ----

@dataclass
class Layout:
    """The two layouts seen on real statements, so both are tested."""

    name: str = "current"
    paid_in_label: str = "Paid in"
    withdrawn_label: str = "Withdraw"
    status_case: str = "upper"          # COMPLETED or Completed
    negative_withdrawals: bool = False  # older statements show -500.00 in the Withdrawn column
    blank_zeros: bool = False           # older statements leave Paid In empty instead of 0.00
    time_on_second_line: bool = False   # narrow columns wrap the time under the date
    headers_right_aligned: bool = False


CURRENT = Layout()
OLDER = Layout("older", "Paid In", "Withdrawn", "title", negative_withdrawals=True, blank_zeros=True,
               time_on_second_line=True, headers_right_aligned=True)

COLS = {"receipt": 28, "time": 96, "details": 168, "status": 352, "paid_in": 458, "withdrawn": 512, "balance": 567}
DETAILS_WIDTH = 175
ROW_FONT = 7.5
LEADING = 9.5


def money(v: Decimal) -> str:
    return f"{v:,.2f}"


def render(rows: list[Txn], path: Path, layout: Layout = CURRENT, password: str | None = None,
           holder: str = "AMANI MFANO (SAMPLE)") -> Path:
    """Writes rows (oldest first) as a statement, newest first like the real thing."""
    enc = StandardEncryption(password, canPrint=1, strength=128) if password else None
    c = canvas.Canvas(str(path), pagesize=A4, encrypt=enc)
    c.setTitle("Sample statement for testing mpesa-analyser")
    width, height = A4
    ordered = list(reversed(rows))

    pages: list[list[Txn]] = []
    page: list[Txn] = []
    y = height - 210  # the first page has the summary
    for t in ordered:
        lines = len(simpleSplit(t.details, "Helvetica", ROW_FONT, DETAILS_WIDTH))
        need = max(lines, 2 if layout.time_on_second_line else 1) * LEADING + 4
        if y - need < 50:
            pages.append(page)
            page, y = [], height - 80
        page.append(t)
        y -= need
    pages.append(page)

    def watermark():
        c.saveState()
        c.setFillGray(0.86)
        c.setFont("Helvetica-Bold", 40)
        c.translate(width / 2, height / 2)
        c.rotate(35)
        c.drawCentredString(0, 20, "SAMPLE DATA")
        c.setFont("Helvetica-Bold", 22)
        c.drawCentredString(0, -16, "NOT A REAL STATEMENT")
        c.restoreState()

    def header_row(y):
        c.setFont("Helvetica-Bold", 7.5)
        labels = [("receipt", "Receipt No."), ("time", "Completion Time"), ("details", "Details"),
                  ("status", "Transaction Status"), ("paid_in", layout.paid_in_label),
                  ("withdrawn", layout.withdrawn_label), ("balance", "Balance")]
        for key, label in labels:
            if key in ("paid_in", "withdrawn", "balance"):
                if layout.headers_right_aligned:
                    c.drawRightString(COLS[key], y, label)
                else:
                    c.drawString(COLS[key] - 40, y, label)
            else:
                c.drawString(COLS[key], y, label)
        c.setLineWidth(0.4)
        c.line(28, y - 4, 567, y - 4)

    status_text = (lambda s: s.upper()) if layout.status_case == "upper" else (lambda s: s.title())
    for n, page in enumerate(pages, 1):
        watermark()
        c.setFont("Helvetica", 7)
        c.drawString(28, 30, "Generated by the mpesa-analyser test suite. Fictional data for testing only.")
        c.drawRightString(567, 30, f"Page {n} of {len(pages)}")
        if n == 1:
            c.setFont("Helvetica-Bold", 13)
            c.drawString(28, height - 50, "SAMPLE STATEMENT")
            c.setFont("Helvetica", 8)
            c.drawString(28, height - 66, f"Customer Name: {holder}")
            c.drawString(28, height - 78, "Mobile Number: 0700***000")
            first, last = rows[0].time, rows[-1].time
            c.drawString(28, height - 90, f"Statement Period: {first:%d %b %Y} - {last:%d %b %Y}")
            c.setFont("Helvetica-Bold", 8)
            c.drawString(28, height - 110, "SUMMARY")
            c.drawString(28, height - 122, "TRANSACTION TYPE")
            c.drawRightString(330, height - 122, "PAID IN")
            c.drawRightString(420, height - 122, "PAID OUT")
            c.setFont("Helvetica", 8)
            done = [t for t in rows if t.status == "COMPLETED"]
            c.drawString(28, height - 134, "TOTAL:")
            c.drawRightString(330, height - 134, money(sum((t.paid_in for t in done), D(0))))
            c.drawRightString(420, height - 134, money(sum((t.withdrawn for t in done), D(0))))
            c.setFont("Helvetica-Bold", 8)
            c.drawString(28, height - 160, "DETAILED STATEMENT")
            y = height - 180
        else:
            y = height - 60
        header_row(y)
        y -= 16
        for t in page:
            c.setFont("Helvetica", ROW_FONT)
            c.drawString(COLS["receipt"], y, t.receipt)
            if layout.time_on_second_line:
                c.drawString(COLS["time"], y, f"{t.time:%Y-%m-%d}")
                c.drawString(COLS["time"], y - LEADING, f"{t.time:%H:%M:%S}")
            else:
                c.drawString(COLS["time"], y, f"{t.time:%Y-%m-%d %H:%M:%S}")
            lines = simpleSplit(t.details, "Helvetica", ROW_FONT, DETAILS_WIDTH)
            for i, line in enumerate(lines):
                c.drawString(COLS["details"], y - i * LEADING, line)
            c.drawString(COLS["status"], y, status_text(t.status))
            if not (layout.blank_zeros and t.paid_in == 0):
                c.drawRightString(COLS["paid_in"], y, money(t.paid_in))
            if t.withdrawn or not layout.blank_zeros:
                shown = -t.withdrawn if layout.negative_withdrawals and t.withdrawn else t.withdrawn
                c.drawRightString(COLS["withdrawn"], y, money(shown))
            c.drawRightString(COLS["balance"], y, money(t.balance))
            y -= max(len(lines), 2 if layout.time_on_second_line else 1) * LEADING + 4
        c.showPage()
    c.save()
    return path
