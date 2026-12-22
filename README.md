# mpesa-analyser

Reads an M-Pesa statement PDF and shows where the money went: income and spending month by month, spending by category, regular payments, M-Pesa charges, Fuliza, your balance over time and who you send money to. It runs on your own computer, so your statement is never uploaded anywhere. Python, pdfplumber and pandas.

**[See the demo report](https://leonard-ccna.github.io/mpesa-analyser/)**, made from a sample statement with six months of a made-up person's money. Every figure in it was read out of [`examples/sample-statement.pdf`](examples/sample-statement.pdf) by the same code you'd run on your own.

![The top of the report: KES 77,787 spent a month on average of KES 84,816 coming in, five totals, and a month-by-month chart of income against spending](docs/images/overview.png)

## Use it

You need Python 3.11 or newer.

```bash
pip install git+https://github.com/LEONARD-CCNA/mpesa-analyser
mpesa-analyser report statement.pdf
```

That writes `statement-report.html` next to the PDF; open it in any browser. Statements come locked, so you're asked for the password. It's never taken on the command line, where it would stay in your shell history. For scripts, set `MPESA_PDF_PASSWORD` instead.

```bash
mpesa-analyser summary statement.pdf                  # the main figures in the terminal
mpesa-analyser export statement.pdf -o money.xlsx     # every transaction, plus by month and by category
mpesa-analyser export statement.pdf -o money.csv
mpesa-analyser report statement.pdf --hide-names      # people as initials, for a report you'll share
mpesa-analyser report statement.pdf --rules my-rules.toml
```

Get the full statement (not the mini statement) from the M-Pesa app or `*234#`. It arrives as a PDF by email.

From Python:

```python
from mpesa_analyser import read_statement, analyse

statement = read_statement("statement.pdf", password="...")
a = analyse(statement)
a.df              # a pandas DataFrame, one row per transaction, with its type and category
a.categories      # spending by category
a.monthly         # income, spending, charges and Fuliza by month
```

## What the report shows

- **Income and spending**, which leave out money you only moved around: Fuliza you borrowed isn't income, and money put into M-Shwari isn't spending. A payment that was later reversed is taken off too, so sending money to the wrong number and getting it back doesn't count as spending. The statement's own totals are shown as well, so the two can be compared.
- **Month by month**, with months the statement only partly covers marked, so they aren't mistaken for quiet ones.
- **Spending by category** and the businesses you paid most.
- **Regular payments**: the same place in at least three months, for about the same amount (rent, internet, money sent home).
- **M-Pesa charges**, each tied to what it was for through its receipt number: sending money, withdrawing cash, Pay Bill.
- **Fuliza**: how often, how much, on how many days, and how much was repaid.
- **Your balance** at the end of each day, with the lowest point marked.
- **When you spend** by day of the week, the people you send to and receive from, and the largest transactions.
- **Checks on the data**: whether every row's balance adds up, failed transactions left out, and anything it didn't recognise.

Every chart has a table under it with the same numbers, and the report works offline and prints cleanly.

![M-Pesa charges split between sending money and withdrawing cash, the Fuliza summary, and the daily balance falling from payday to payday](docs/images/charges-fuliza-balance.png)

## Your own categories

Built-in rules cover common businesses (KPLC, Naivas, Zuku, Bolt, Java and many more, in [`rules.toml`](src/mpesa_analyser/rules.toml)). Anything else paid by Pay Bill or Buy Goods lands in "Other bills and shops" until you name it. Your rules are checked first:

```toml
# Rent: your landlord's Pay Bill number with your house's account number.
[[rule]]
category = "Rent"
number = "4002011"
account = "B7-ROYSAMBU"

[[rule]]
category = "Family"
kind = "sent"
number = "0722***418"
```

A rule can match on `name` (words in the name), `number` (Pay Bill, till or phone), `account`, `kind` and `details`, and needs all of the ones it lists. The kinds are `sent`, `received`, `paybill`, `buy_goods`, `withdrawal`, `deposit`, `airtime`, `income`, `fee`, `fuliza_draw`, `fuliza_repay`, `savings_in`, `savings_out`, `reversal` and `other`. A mistake in the file gets a message saying which rule and what's wrong. There's a fuller example in [`examples/rules.toml`](examples/rules.toml).

## How the statement is read

Statements differ in small ways: "Paid in" and "Withdraw" or "Paid In" and "Withdrawn", COMPLETED or Completed, withdrawals shown as `500.00` or `-500.00`, empty cells instead of `0.00`, and details or times wrapped onto a second line. So [`parse.py`](src/mpesa_analyser/parse.py) doesn't trust a table extractor. It works from the characters on the page:

1. It drops anything that isn't ordinary text, like a stamp or watermark, which are big or rotated.
2. It finds the header row on each page and takes the column edges from where its words start. Words that run together, like "StatusPaid in", are still found.
3. It groups characters into lines, and lines into rows. A row starts at a receipt number and takes the lines under it, until the next receipt or anything else in the first column, like a page footer.
4. It reads the amounts from the right of the row. A lone amount whose column isn't clear is settled by whether the running balance went up or down.
5. It checks every row: the previous balance, plus what came in, minus what went out, must equal the balance shown. The report says how many rows passed.

A charge shares its transaction's receipt number, which is how the report knows a KES 29 charge was for withdrawing cash.

## Tests

`pytest` runs 62 tests. They don't need a real statement: [`tests/factory.py`](tests/factory.py) writes sample statements from a six-month story (salary, rent, shopping, Fuliza, failed payments), in both layouts seen on real statements, then checks that every row comes back exactly. Each sample page is watermarked "SAMPLE DATA, NOT A REAL STATEMENT", carries no company branding, and belongs to a made-up person.

- every row read exactly, in both layouts, including wrapped details and times, negative withdrawals and empty cells
- locked statements: no password, the wrong one, RC4 and AES-256 encryption
- files that aren't statements, watermarks kept out of the text, and lone amounts settled by the balance
- all 21 transaction types, who each payment was with, the built-in categories, your own rules and bad rules files
- every total checked against the story the statement was made from: income, spending, savings, charges, Fuliza, months and categories
- the command line: the password prompt, exports to CSV and Excel, hidden names, and that the report escapes what it reads

CI runs them on Python 3.11, 3.12 and 3.13 on Linux and 3.13 on Windows, runs the command on the sample statement, and checks the demo report is up to date.

## What I practised

- **Data cleaning on a messy real-world source**: text extraction by position, wrapped cells, format variations and a running-balance check that proves the parse.
- **pandas**: grouping, time series by day and month, reindexing for missing days, and a tidy table ready for analysis.
- **Data visualisation**: charts chosen for the question (ranked bars, grouped columns, a balance line), a colour-blind-safe palette, labels and tables so no number depends on colour or hovering.
- **Testing**: synthetic data generated from a known story, so every figure has an exact expected value.
- **Privacy by design**: nothing leaves the computer, passwords never on the command line, PDFs and exports kept out of git, and a way to share a report without names.

## Known limits

- It reads the PDF statement. It doesn't read the M-Pesa app's history or SMS messages.
- Categories come from names and numbers, so a payment to a small shop with an unusual name stays in "Other bills and shops" until you add a rule.
- Fuliza's daily charges don't appear as separate lines on the statement, so they aren't counted.
- It has been tested on generated statements in two layouts, not on every statement Safaricom has ever issued. If yours isn't read correctly, the "Checks on the data" section will say so; please open an issue describing what went wrong, without attaching your statement.

## Licence

MIT. Not made by or affiliated with Safaricom. M-Pesa and Fuliza are Safaricom's names for its services.
