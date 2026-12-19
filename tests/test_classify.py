import pytest

from mpesa_analyser.classify import RuleError, category_of, kind_of, load_rules, party_of

KINDS = [
    ("Customer Transfer to 0722***418 - JANE DOE", "sent"),
    ("Customer Transfer of Funds Charge", "fee"),
    ("Funds received from 0711***902 - NJERI WAMBUI", "received"),
    ("Pay Bill Online to 888880 - KPLC PREPAID Acc. 37188004211", "paybill"),
    ("Pay Bill to 247247 - EQUITY PAYBILL Acc. 0700000000", "paybill"),
    ("Pay Bill Charge", "fee"),
    ("Merchant Payment Online to 5174532 - NAIVAS SUPERMARKET", "buy_goods"),
    ("Merchant Payment to 5099804 - UBER KENYA", "buy_goods"),
    ("Customer Withdrawal At Agent Till 223344 - MWANGI COMMS", "withdrawal"),
    ("Withdrawal Charge", "fee"),
    ("Deposit of Funds at Agent Till 223344 - MWANGI COMMS", "deposit"),
    ("Airtime Purchase", "airtime"),
    ("Customer Bundle Purchase to 4093441 - SAFARICOM DATA BUNDLES by", "airtime"),
    ("OverDraft of Credit Party", "fuliza_draw"),
    ("OD Loan Repayment to 232323 - M-PESA Overdraw", "fuliza_repay"),
    ("M-Shwari Deposit", "savings_in"),
    ("M-Shwari Withdraw", "savings_out"),
    ("KCB M-PESA Deposit", "savings_in"),
    ("Business Payment from 3016655 - EMPLOYER LTD via API. Original conversation ID is X", "income"),
    ("Reversal of transaction ABC123", "reversal"),
    ("Something new from Safaricom", "other"),
]


@pytest.mark.parametrize("details,kind", KINDS)
def test_kinds(details, kind):
    assert kind_of(details) == kind


def test_who_a_payment_was_with():
    p = party_of("Pay Bill Online to 888880 - KPLC PREPAID Acc. 37188004211")
    assert (p.number, p.name, p.account) == ("888880", "KPLC PREPAID", "37188004211")
    p = party_of("Business Payment from 3016655 - EMPLOYER LTD via API. Original conversation ID is X")
    assert (p.number, p.name) == ("3016655", "EMPLOYER LTD")
    p = party_of("Customer Bundle Purchase to 4093441 - SAFARICOM DATA BUNDLES by")
    assert p.name == "SAFARICOM DATA BUNDLES"
    assert party_of("Airtime Purchase").name is None


def test_built_in_categories():
    rules = load_rules()

    def cat(details):
        return category_of(kind_of(details), party_of(details), details, rules)

    assert cat("Pay Bill Online to 888880 - KPLC PREPAID Acc. 1") == "Electricity"
    assert cat("Merchant Payment to 5099804 - BOLT") == "Transport"
    assert cat("Merchant Payment Online to 5174532 - NAIVAS SUPERMARKET") == "Groceries"
    assert cat("Pay Bill Online to 400200 - UNKNOWN LTD Acc. 1") == "Other bills and shops"
    assert cat("Customer Transfer of Funds Charge") == "M-Pesa charges"
    assert cat("OD Loan Repayment to 232323 - M-PESA Overdraw") == "Fuliza repayments"


def test_your_rules_win_and_need_every_condition(tmp_path):
    f = tmp_path / "mine.toml"
    f.write_text('[[rule]]\ncategory = "Rent"\nnumber = "4002011"\naccount = "B7"\n'
                 '[[rule]]\ncategory = "Lunch"\nname = "NAIVAS"\nkind = "buy_goods"\n')
    rules = load_rules(f)

    def cat(details):
        return category_of(kind_of(details), party_of(details), details, rules)

    assert cat("Pay Bill Online to 4002011 - MAKAO Acc. B7") == "Rent"
    assert cat("Pay Bill Online to 4002011 - MAKAO Acc. C9") == "Other bills and shops"
    assert cat("Merchant Payment Online to 5174532 - NAIVAS SUPERMARKET") == "Lunch"


@pytest.mark.parametrize("text,message", [
    ("[[rule]]\nname = 'X'\n", "needs a category"),
    ("[[rule]]\ncategory = 'X'\n", "say what to match"),
    ("[[rule]]\ncategory = 'X'\ncolour = 'red'\n", "unknown key 'colour'"),
    ("[[rule]]\ncategory = 'X'\nkind = 'shopping'\n", "unknown kind"),
    ("[[rule]\ncategory = 'X'\n", "isn't valid TOML"),
])
def test_bad_rules_say_what_is_wrong(tmp_path, text, message):
    f = tmp_path / "bad.toml"
    f.write_text(text)
    with pytest.raises(RuleError, match=message):
        load_rules(f)


def test_a_missing_rules_file(tmp_path):
    with pytest.raises(RuleError, match="Can't read"):
        load_rules(tmp_path / "nope.toml")
