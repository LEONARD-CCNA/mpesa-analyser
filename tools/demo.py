"""Builds the sample statement in examples/ and the demo report in docs/ from the fictional story in the tests.

    python tools/demo.py
"""

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from factory import CURRENT, render, story  # noqa: E402

from mpesa_analyser import analyse, read_statement  # noqa: E402
from mpesa_analyser.report import render as render_report  # noqa: E402

pdf = render(story(7), ROOT / "examples" / "sample-statement.pdf", CURRENT)
analysis = analyse(read_statement(pdf), ROOT / "examples" / "rules.toml")
html = render_report(analysis, custom_rules=True, now=datetime(2026, 12, 19))
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs" / "index.html").write_text(html, encoding="utf-8")
print(f"Wrote {pdf.relative_to(ROOT)} and docs/index.html")
