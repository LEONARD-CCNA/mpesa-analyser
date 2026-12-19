import csv

import openpyxl
import pytest
from conftest import PASSWORD

from mpesa_analyser.cli import main
from mpesa_analyser.report import hide_name


def test_report_with_a_password_from_the_environment(statements, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MPESA_PDF_PASSWORD", PASSWORD)
    out = tmp_path / "r.html"
    assert main(["report", str(statements["current"]), "-o", str(out), "--rules", "examples/rules.toml"]) == 0
    html = out.read_text(encoding="utf-8")
    assert "On average, each month" in html and "Rent" in html
    assert "<script src" not in html and "http://" not in html.replace("http://www.w3.org", "")  # nothing from outside
    assert "464 of 464 balances add up" in capsys.readouterr().err


def test_without_a_password_and_no_terminal_it_explains(statements, monkeypatch, capsys):
    monkeypatch.delenv("MPESA_PDF_PASSWORD", raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit, match="MPESA_PDF_PASSWORD"):
        main(["summary", str(statements["current"])])


def test_password_prompt(statements, monkeypatch, capsys):
    monkeypatch.delenv("MPESA_PDF_PASSWORD", raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    answers = iter(["wrong", PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
    assert main(["summary", str(statements["current"]), "-q"]) == 0
    out = capsys.readouterr()
    assert "Spending by category" in out.out
    assert "doesn't open" in out.err


def test_exports(statements, tmp_path):
    assert main(["export", str(statements["older"]), "-o", str(tmp_path / "t.csv"), "-q"]) == 0
    rows = list(csv.DictReader(open(tmp_path / "t.csv", encoding="utf-8")))
    assert rows[0]["Category"] == "Business payments" and len(rows) > 400
    assert main(["export", str(statements["older"]), "-o", str(tmp_path / "t.xlsx"), "-q"]) == 0
    wb = openpyxl.load_workbook(tmp_path / "t.xlsx")
    assert wb.sheetnames == ["Transactions", "By month", "By category"]
    assert main(["export", str(statements["older"]), "-o", str(tmp_path / "t.json"), "-q"]) == 1


def test_bad_inputs(tmp_path, capsys):
    with pytest.raises(SystemExit, match="doesn't exist"):
        main(["summary", str(tmp_path / "missing.pdf")])
    (tmp_path / "x.pdf").write_text("hello")
    assert main(["summary", str(tmp_path / "x.pdf")]) == 1
    assert "doesn't look like a PDF" in capsys.readouterr().err


def test_hidden_names_for_sharing(statements, tmp_path):
    out = tmp_path / "shared.html"
    main(["report", str(statements["older"]), "-o", str(out), "--hide-names", "-q"])
    html = out.read_text(encoding="utf-8")
    assert "BRIAN OTIENO" not in html and "0733***215" not in html
    assert "B. O. (…215)" in html
    assert "NAIVAS SUPERMARKET THIKA RD" in html  # businesses keep their names
    assert hide_name("JANE WANJIRU DOE (0722***418)") == "J. W. D. (…418)"


def test_report_escapes_what_it_reads(tmp_path):
    import random
    from datetime import datetime
    from decimal import Decimal

    from factory import Ledger, Txn, render
    led = Ledger(random.Random(2))
    led.add(Txn(datetime(2026, 3, 1, 9), "Funds received from 0711***111 - <SCRIPT>ALERT(1)</SCRIPT>", paid_in=Decimal("900")))
    for day in range(2, 9):
        led.add(Txn(datetime(2026, 3, day, 9), "Merchant Payment to 123456 - <B>SHOP</B>", withdrawn=Decimal("100")))
    pdf = render(led.rows, tmp_path / "evil.pdf")
    main(["report", str(pdf), "-o", str(tmp_path / "e.html"), "-q"])
    html = (tmp_path / "e.html").read_text(encoding="utf-8")
    assert "<SCRIPT>" not in html and "<B>SHOP" not in html
    assert "&lt;B&gt;SHOP&lt;/B&gt;" in html
