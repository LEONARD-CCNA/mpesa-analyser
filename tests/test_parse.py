from decimal import Decimal
from pathlib import Path

import pytest
from conftest import PASSWORD
from factory import CURRENT, OLDER, Ledger, Txn, render

from mpesa_analyser.parse import PasswordNeeded, StatementError, read_statement


def same(row, t):
    return (row.receipt, row.time, row.details, row.status, row.paid_in, row.withdrawn, row.balance) == \
        (t.receipt, t.time, t.details, t.status, t.paid_in, t.withdrawn, t.balance)


@pytest.mark.parametrize("layout", ["current", "older"])
def test_every_row_is_read_exactly(statements, truth, layout):
    st = read_statement(statements[layout], PASSWORD if layout == "current" else None)
    assert len(st.rows) == len(truth)
    wrong = [(r, t) for r, t in zip(st.rows, truth) if not same(r, t)]
    assert not wrong, wrong[:3]
    assert st.holder == "AMANI MFANO (SAMPLE)"
    assert st.period.startswith("25 May 2026")


def test_balances_all_add_up(statements):
    st = read_statement(statements["older"])
    ok, checked = st.balance_checks
    assert checked == len(st.completed) - 1  # the first row has nothing before it
    assert ok == checked


def test_wrapped_details_and_times_are_joined(statements):
    st = read_statement(statements["older"])  # this layout wraps both
    salary = next(r for r in st.rows if r.details.startswith("Business Payment"))
    assert "MFANO TECH SOLUTIONS LTD via API" in salary.details
    assert salary.time.hour == 9


def test_negative_withdrawals_and_blank_cells(statements):
    st = read_statement(statements["older"])
    rent = next(r for r in st.rows if "MAKAO" in r.details)
    assert (rent.paid_in, rent.withdrawn) == (Decimal("0"), Decimal("22000"))


def test_failed_transactions_are_kept_but_marked(statements):
    st = read_statement(statements["current"], PASSWORD)
    failed = [r for r in st.rows if r.status == "FAILED"]
    assert failed and all(r.balance_ok is None for r in failed)


def test_a_locked_statement_asks_for_its_password(statements):
    with pytest.raises(PasswordNeeded, match="locked"):
        read_statement(statements["current"])
    with pytest.raises(PasswordNeeded, match="doesn't open"):
        read_statement(statements["current"], "00000000")


def test_files_that_are_not_statements(tmp_path):
    text = tmp_path / "notes.pdf"
    text.write_text("not a pdf")
    with pytest.raises(StatementError, match="doesn't look like a PDF"):
        read_statement(text)
    from reportlab.pdfgen import canvas
    blank = tmp_path / "blank.pdf"
    c = canvas.Canvas(str(blank))
    c.drawString(72, 720, "Dear customer, thank you.")
    c.save()
    with pytest.raises(StatementError, match="No transactions found"):
        read_statement(blank)


def test_a_lone_amount_is_placed_by_the_running_balance(tmp_path):
    """With headers in odd places, a single amount is settled by whether the balance went up or down."""
    import random
    from datetime import datetime
    led = Ledger(random.Random(1))
    led.add(Txn(datetime(2026, 1, 1, 9), "Funds received from 0711***111 - A B", paid_in=Decimal("500")))
    led.add(Txn(datetime(2026, 1, 1, 10), "Merchant Payment to 123456 - SHOP", withdrawn=Decimal("200")))
    led.add(Txn(datetime(2026, 1, 1, 11), "Funds received from 0711***111 - A B", paid_in=Decimal("50")))
    odd = OLDER.__class__(**{**OLDER.__dict__, "negative_withdrawals": False, "headers_right_aligned": False})
    st = read_statement(render(led.rows, tmp_path / "odd.pdf", odd))
    assert [(r.paid_in, r.withdrawn) for r in st.rows] == [
        (Decimal("500"), Decimal("0")), (Decimal("0"), Decimal("200")), (Decimal("50"), Decimal("0"))]
    assert st.balance_checks == (2, 2)


def test_watermarks_dont_leak_into_the_text(statements):
    st = read_statement(statements["current"], PASSWORD)
    text = " ".join(r.details for r in st.rows)
    assert "SAMPLE" not in text and "STATEMENT" not in text


def test_aes_encrypted_statements(tmp_path, truth):
    pikepdf = pytest.importorskip("pikepdf")
    plain = render(truth[:20], tmp_path / "plain.pdf", CURRENT)
    locked = tmp_path / "aes.pdf"
    with pikepdf.open(plain) as pdf:
        pdf.save(locked, encryption=pikepdf.Encryption(user="1234", owner="owner-secret", R=6))
    assert len(read_statement(locked, "1234").rows) == 20
