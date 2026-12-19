"""What each transaction is, who it was with, and which spending category it belongs to.

The kind comes from the wording M-Pesa uses in the Details column ("Pay Bill Online to ...", "Funds received from ...").
The category comes from rules: the defaults in rules.toml, plus any you add in your own file, which win.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

# (kind, label, patterns), checked in order: charges first, because "Customer Transfer of Funds Charge" also starts
# like a transfer.
KINDS: list[tuple[str, str, list[str]]] = [
    ("fee", "M-Pesa charges", [r"\bcharge\b", r"\bfee\b"]),
    ("reversal", "Reversals", [r"revers"]),
    ("fuliza_draw", "Fuliza borrowed", [r"^overdraft of credit party", r"^fuliza"]),
    ("fuliza_repay", "Fuliza repaid", [r"^od loan repayment", r"overdraw"]),
    ("savings_in", "Moved to savings", [r"^(m-shwari|kcb m-pesa|mshwari|lock savings|m-shwari lock)\b.*\bdeposit",
                                        r"^(m-shwari|kcb m-pesa)\b.*\bloan repayment"]),
    ("savings_out", "Taken from savings", [r"^(m-shwari|kcb m-pesa|mshwari|lock savings)\b.*\bwithdraw",
                                           r"^(m-shwari|kcb m-pesa)\b.*\bloan\b"]),
    ("income", "Business payments", [r"^business payment from", r"^promotion payment from", r"^salary payment",
                                     r"^b2c payment", r"^international transfer"]),
    ("received", "Received from people", [r"^funds received from", r"^customer transfer from"]),
    ("deposit", "Cash deposits", [r"^deposit of funds", r"^cash deposit", r"^customer deposit"]),
    ("withdrawal", "Cash withdrawals", [r"withdrawal at agent", r"^customer withdrawal", r"^atm withdrawal",
                                        r"^agent withdrawal"]),
    ("airtime", "Airtime and bundles", [r"^airtime purchase", r"bundle purchase", r"^recharge for customer",
                                        r"^customer airtime"]),
    ("paybill", "Pay Bill", [r"^pay ?bill"]),
    ("buy_goods", "Buy Goods", [r"^merchant payment", r"^customer merchant payment", r"^buy goods",
                                r"^customer payment to small business"]),
    ("sent", "Sent to people", [r"^customer transfer", r"^customer send money", r"^send money", r"^pochi"]),
]
KIND_LABEL = {k: label for k, label, _ in KINDS} | {"other": "Not recognised"}
_COMPILED = [(k, [re.compile(p, re.I) for p in pats]) for k, _, pats in KINDS]

# Kinds that move your own money around rather than earning or spending it.
INTERNAL = {"fuliza_draw", "fuliza_repay", "savings_in", "savings_out", "reversal"}

# "... to 888880 - KPLC PREPAID Acc. 371880" / "... from 0722***418 - JANE DOE"
PARTY = re.compile(
    r"\b(?:to|from|at agent till|till|agent till)\s+(?P<number>[0-9*]{4,14})\s*-\s*(?P<name>.*?)"
    r"(?:\s+acc\.?\s*(?P<account>.*?))?(?:\s+via\s+api.*|\s+original conversation.*|\s+by\s*)?$",
    re.I,
)


def kind_of(details: str) -> str:
    text = details.strip()
    for kind, patterns in _COMPILED:
        if any(p.search(text) for p in patterns):
            return kind
    return "other"


@dataclass
class Party:
    number: str | None
    name: str | None
    account: str | None


def party_of(details: str) -> Party:
    m = PARTY.search(details.strip())
    if not m:
        return Party(None, None, None)
    name = re.sub(r"\s+", " ", m.group("name") or "").strip(" .-") or None
    account = (m.group("account") or "").strip() or None
    return Party(m.group("number"), name, account)


# ---- categories ----

@dataclass
class Rule:
    category: str
    names: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    accounts: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)

    def matches(self, kind: str, party: Party, details: str) -> bool:
        tests = []
        if self.kinds:
            tests.append(kind in self.kinds)
        if self.names:
            tests.append(bool(party.name) and any(n.lower() in party.name.lower() for n in self.names))
        if self.numbers:
            tests.append(party.number in self.numbers)
        if self.accounts:
            tests.append(bool(party.account) and any(a.lower() == party.account.lower() for a in self.accounts))
        if self.details:
            tests.append(any(d.lower() in details.lower() for d in self.details))
        # A rule with several conditions needs all of them: "number 4002011 with account B7" means rent, not any bill.
        return bool(tests) and all(tests)


class RuleError(ValueError):
    pass


def _as_list(value, where) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (str, int)):
        return [str(value)]
    if isinstance(value, list) and all(isinstance(v, (str, int)) for v in value):
        return [str(v) for v in value]
    raise RuleError(f"{where}: expected text or a list of text")


def load_rules(path: str | Path | None = None) -> list[Rule]:
    """Your rules (if any) first, then the defaults: the first rule that matches wins."""
    texts = []
    if path:
        try:
            texts.append((str(path), Path(path).read_text(encoding="utf-8")))
        except OSError as err:
            raise RuleError(f"Can't read the rules file {path}: {err.strerror}") from err
    texts.append(("built-in rules", resources.files(__package__).joinpath("rules.toml").read_text(encoding="utf-8")))
    rules: list[Rule] = []
    for where, text in texts:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as err:
            raise RuleError(f"{where} isn't valid TOML: {err}") from err
        for i, r in enumerate(data.get("rule", []), 1):
            here = f"{where}, rule {i}"
            if not isinstance(r, dict) or not isinstance(r.get("category"), str) or not r["category"].strip():
                raise RuleError(f"{here}: every rule needs a category")
            unknown = set(r) - {"category", "name", "number", "account", "kind", "details"}
            if unknown:
                raise RuleError(f"{here}: unknown key {sorted(unknown)[0]!r} (use name, number, account, kind or details)")
            kinds = _as_list(r.get("kind"), here)
            for k in kinds:
                if k not in KIND_LABEL:
                    raise RuleError(f"{here}: unknown kind {k!r}")
            rule = Rule(r["category"].strip(), _as_list(r.get("name"), here), _as_list(r.get("number"), here),
                        _as_list(r.get("account"), here), kinds, _as_list(r.get("details"), here))
            if not (rule.names or rule.numbers or rule.accounts or rule.kinds or rule.details):
                raise RuleError(f"{here}: say what to match (name, number, account, kind or details)")
            rules.append(rule)
    return rules


# What a transaction is called when no rule names it.
FALLBACK = {
    "fee": "M-Pesa charges",
    "airtime": "Airtime and bundles",
    "withdrawal": "Cash withdrawals",
    "sent": "Sent to people",
    "paybill": "Other bills and shops",
    "buy_goods": "Other bills and shops",
    "savings_in": "Savings",
    "fuliza_repay": "Fuliza repayments",
    "income": "Business payments",
    "received": "Received from people",
    "deposit": "Cash deposits",
    "fuliza_draw": "Fuliza",
    "savings_out": "From savings",
    "reversal": "Reversals",
    "other": "Not recognised",
}


def category_of(kind: str, party: Party, details: str, rules: list[Rule]) -> str:
    if kind not in INTERNAL and kind != "fee":
        for rule in rules:
            if rule.matches(kind, party, details):
                return rule.category
    return FALLBACK.get(kind, "Not recognised")
