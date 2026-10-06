"""Reads the transaction rows shown on an Axis page and prints them neatly.

Axis renders an Angular Material table: each transaction is a `mat-row` with
four desktop cells (date, description, amount, action). Mobile duplicates are
single-cell rows and are skipped."""
import re
from dataclasses import dataclass

from playwright.sync_api import Page

_AMOUNT_RE = re.compile(r"([+-])?\s*₹\s*([\d,]+\.\d{2})")


@dataclass
class Txn:
    date: str
    description: str
    amount: float
    raw_amount: str


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def parse_rows(page: Page) -> list[Txn]:
    rows = page.locator("mat-row")
    out: list[Txn] = []
    for i in range(rows.count()):
        cells = rows.nth(i).locator("mat-cell")
        if cells.count() < 4:
            continue
        date = _clean(cells.nth(0).inner_text())
        description = _clean(cells.nth(1).inner_text())
        raw_amount = _clean(cells.nth(2).inner_text())
        match = _AMOUNT_RE.search(raw_amount)
        if not date or not match:
            continue
        value = float(match.group(2).replace(",", ""))
        if match.group(1) == "-":
            value = -value
        out.append(Txn(date, description, value, raw_amount))
    return out


def print_table(txns: list[Txn]) -> None:
    if not txns:
        print("No transactions found on this page.")
        return
    width_desc = min(max(len(t.description) for t in txns), 70)
    header = f"{'Date':<12}  {'Description':<{width_desc}}  {'Amount':>16}"
    print(header)
    print("-" * len(header))
    for t in txns:
        desc = t.description if len(t.description) <= width_desc else t.description[: width_desc - 1] + "…"
        print(f"{t.date:<12}  {desc:<{width_desc}}  {_indian(t.amount):>16}")
    debits = sum(t.amount for t in txns if t.amount < 0)
    credits = sum(t.amount for t in txns if t.amount > 0)
    print("-" * len(header))
    print(f"{len(txns)} transactions   money in: {_indian(credits)}   money out: {_indian(debits)}")


def _indian(value: float) -> str:
    """-5000.0 -> '-₹5,000.00' (lakh/crore grouping)."""
    sign = "-" if value < 0 else ""
    int_part, dec_part = f"{abs(value):.2f}".split(".")
    head, tail = int_part[:-3], int_part[-3:]
    if head:
        head = ",".join([head[::-1][i:i + 2][::-1] for i in range(0, len(head), 2)][::-1])
        tail = head + "," + tail
    return f"{sign}₹{tail}.{dec_part}"


NEXT_PAGE_BUTTON = "button.mat-paginator-navigation-next"
PAGE_LABEL = ".mat-paginator-range-label"


def collect_all(page: Page, stop_when_known, max_pages: int = 500) -> list[Txn]:
    """Reads the statement table page by page, clicking the paginator's next
    button until it is disabled (the last page). Stops early once a row for
    which `stop_when_known(txn)` is true has been seen: that row and everything
    after it was already saved by an earlier run. Duplicate rows are dropped."""
    seen: set[tuple[str, str, str]] = set()
    out: list[Txn] = []
    for _ in range(max_pages):
        known_here = False
        for t in parse_rows(page):
            key = (t.date, t.description, t.raw_amount)
            if key in seen:
                continue
            seen.add(key)
            if stop_when_known(t):
                known_here = True
                break
            out.append(t)
        if known_here:
            break
        next_button = page.locator(NEXT_PAGE_BUTTON).first
        if next_button.count() == 0 or next_button.is_disabled():
            break
        before = page.locator(PAGE_LABEL).first.inner_text() if page.locator(PAGE_LABEL).count() else ""
        next_button.click()
        page.wait_for_timeout(1500)
        after = page.locator(PAGE_LABEL).first.inner_text() if page.locator(PAGE_LABEL).count() else ""
        if after == before:
            break
        print(f"  page {after.strip()}")
    return out
