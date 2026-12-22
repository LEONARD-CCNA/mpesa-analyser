from decimal import Decimal

import pytest
from conftest import PASSWORD

from mpesa_analyser import analyse, read_statement


@pytest.fixture(scope="module")
def a(statements):
    return analyse(read_statement(statements["current"], PASSWORD))


def total(rows, pred, field):
    return float(sum((getattr(t, field) for t in rows if t.status == "COMPLETED" and pred(t)), Decimal(0)))


def test_statement_totals_match_the_source(a, truth):
    assert a.totals["paid_in"] == total(truth, lambda t: True, "paid_in")
    assert a.totals["withdrawn"] == total(truth, lambda t: True, "withdrawn")
    assert a.totals["closing"] == float(truth[-1].balance)
    assert a.totals["opening"] == 0


def test_income_and_spending_leave_out_internal_moves(a, truth):
    internal = ("OverDraft", "OD Loan", "M-Shwari")
    assert a.totals["income"] == total(truth, lambda t: not t.details.startswith(internal), "paid_in")
    assert a.totals["spending"] == total(truth, lambda t: not t.details.startswith(internal), "withdrawn")
    assert a.totals["saved"] == total(truth, lambda t: t.details == "M-Shwari Deposit", "withdrawn") - \
        total(truth, lambda t: t.details == "M-Shwari Withdraw", "paid_in")


def test_months_add_up_and_partial_months_are_marked(a):
    assert a.monthly["spending"].sum() == pytest.approx(a.totals["spending"])
    assert a.monthly["partial"].tolist() == [True, False, False, False, False, False, True]


def test_categories_add_up_to_spending(a):
    assert a.categories["amount"].sum() == pytest.approx(a.totals["spending"])
    assert a.categories["share"].sum() == pytest.approx(1)
    assert a.categories.index[0] == "Groceries"


def test_charges_are_tied_to_what_they_were_for(a, truth):
    assert a.fees["total"] == total(truth, lambda t: "Charge" in t.details, "withdrawn")
    by = a.fees["by_type"]["sum"]
    assert by["Withdrawing cash"] == total(truth, lambda t: t.details == "Withdrawal Charge", "withdrawn")
    assert by["Sending money"] == total(truth, lambda t: t.details == "Customer Transfer of Funds Charge", "withdrawn")


def test_fuliza(a, truth):
    draws = [t for t in truth if t.details == "OverDraft of Credit Party"]
    assert a.fuliza["times"] == len(draws)
    assert a.fuliza["borrowed"] == float(sum(t.paid_in for t in draws))
    assert a.fuliza["repaid"] == total(truth, lambda t: t.details.startswith("OD Loan"), "withdrawn")


def test_regular_payments_are_found(a):
    names = set(a.recurring["name"])
    assert {"MAKAO BORA HOMES", "ZUKU", "AMANI MFANO SNR"} <= names
    rent = a.recurring.set_index("name").loc["MAKAO BORA HOMES"]
    assert rent["typical"] == 22000 and rent["day"] == 25
    assert "NAIVAS SUPERMARKET THIKA RD" not in names  # every week, but never the same amount


def test_people_are_grouped_by_number_and_name(a):
    top = a.people_sent.iloc[0]
    assert top["who"] == "AMANI MFANO SNR (0722***418)"


def test_balance_series_has_every_day(a):
    days = a.daily_balance
    assert (days.index[1:] - days.index[:-1]).days.max() == 1
    assert days.iloc[-1] == a.totals["closing"]


def test_data_checks(a):
    q = a.quality
    assert q["balance_ok"] == q["balance_checked"]
    assert q["statuses"] == {"FAILED": q["not_completed"]}
    assert q["unrecognised"] == 0


def _statement(*rows):
    """A statement built directly from (day, details, paid in, withdrawn), for cases the story doesn't have."""
    from datetime import datetime
    from decimal import Decimal

    from mpesa_analyser.parse import Row, Statement
    balance, out = Decimal("10000"), []
    for i, (day, details, paid_in, withdrawn) in enumerate(rows):
        balance += Decimal(paid_in) - Decimal(withdrawn)
        out.append(Row(f"TAAAAAAAA{i}", datetime(2026, 6, day, 9, i), details, "COMPLETED", Decimal(paid_in),
                       Decimal(withdrawn), balance, 1))
    return Statement(out, None, None, 1)


def test_a_reversed_payment_isnt_spending():
    a = analyse(_statement(
        (1, "Customer Transfer to 0711***902 - NJERI WAMBUI", 0, 1500),
        (2, "Customer Transfer to 0733***215 - WRONG PERSON", 0, 1500),
        (3, "Customer Transfer Reversal", 1500, 0),
        (4, "Merchant Payment to 5012345 - BOLT", 0, 300),
    ))
    assert a.totals["spending"] == 1800
    assert (a.totals["reversed"], a.totals["reversed_count"]) == (1500, 1)
    assert a.people_sent["who"].tolist() == ["NJERI WAMBUI (0711***902)"]  # the latest match is the one returned


def test_a_reversal_that_names_its_receipt_matches_that_payment():
    a = analyse(_statement(
        (1, "Customer Transfer to 0711***902 - NJERI WAMBUI", 0, 1500),
        (2, "Customer Transfer to 0733***215 - BRIAN OTIENO", 0, 1500),
        (3, "Reversal of transaction TAAAAAAAA0", 1500, 0),
    ))
    assert a.people_sent["who"].tolist() == ["BRIAN OTIENO (0733***215)"]


def test_a_reversal_with_nothing_to_match_changes_nothing():
    a = analyse(_statement(
        (1, "Customer Transfer to 0711***902 - NJERI WAMBUI", 0, 1500),
        (3, "Customer Transfer Reversal", 700, 0),
    ))
    assert a.totals["spending"] == 1500 and a.totals["reversed_count"] == 0


def test_money_received_and_taken_back_isnt_income():
    a = analyse(_statement(
        (1, "Funds received from 0720***664 - FAITH CHEPKOECH", 900, 0),
        (2, "Funds received from 0798***551 - GRACE ACHIENG", 400, 0),
        (3, "Customer Transfer Reversal", 0, 900),
    ))
    assert a.totals["income"] == 400
