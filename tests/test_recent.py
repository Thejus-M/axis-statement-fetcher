"""The Accounts page's last-ten list: payments the website shows that the statement does not list yet."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import record  # noqa: E402
from src.transactions import Txn  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "last_ten.html"


def txn(iso, desc, amount):
    return Txn(date="", iso_date=iso, description=desc, amount=amount, raw_amount="", balance=0.0, raw_balance="")


def rec(iso, desc, amount):
    return {"iso_date": iso, "description": desc, "amount": amount}


class Missing(unittest.TestCase):
    def test_two_equal_payments_when_the_statement_has_one(self):
        # 2026-11-30: two ₹3,000 payments, the statement listed one
        recent = [rec("2026-11-30", "UPI/P2A/600000009999/X/", -3000.0), rec("2026-11-30", "UPI/P2A/610532431508/Demo/", -3000.0)]
        stmt = [txn("2026-11-30", "UPI/P2A/610532431508/Demo/", -3000.0)]
        got = record.missing_from_statement(recent, stmt)
        self.assertEqual([g["description"] for g in got], ["UPI/P2A/600000009999/X/"])

    def test_two_identical_payments_when_the_statement_has_one(self):
        recent = [rec("2026-11-30", "UPI/A", -3000.0), rec("2026-11-30", "UPI/A", -3000.0)]
        got = record.missing_from_statement(recent, [txn("2026-11-30", "UPI/A", -3000.0)])
        self.assertEqual(len(got), 1)

    def test_a_row_in_the_statement_is_not_pending(self):
        recent = [rec("2026-11-28", "UPI/P2M/636623237731/DEMO FUND/HDFC BANK", -1250.0)]
        stmt = [txn("2026-11-28", "UPI/P2M/636623237731/DEMO FUND/HDFC BANK", -1250.0)]
        self.assertEqual(record.missing_from_statement(recent, stmt), [])

    def test_a_small_text_difference_never_makes_a_copy(self):
        recent = [rec("2026-11-28", "UPI/P2M/636623237731/DEMO FUND", -1250.0)]
        stmt = [txn("2026-11-28", "UPI/P2M/636623237731/DEMO FUND/HDFC BANK", -1250.0)]
        self.assertEqual(record.missing_from_statement(recent, stmt), [])

    def test_two_equal_pending_rows_get_two_ids(self):
        rows = record.to_pending_rows([rec("2026-11-30", "UPI/A", -3000.0), rec("2026-11-30", "UPI/A", -3000.0)], "7001")
        self.assertEqual(len({r["id"] for r in rows}), 2)
        self.assertTrue(all(r["status"] == "unsettled" for r in rows))


class ReadsThePage(unittest.TestCase):
    def test_the_real_markup(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            page = b.new_page()
            page.set_content(FIXTURE.read_text(encoding="utf-8"))
            got = record.recent_rows(page)
            page.set_content("<html><body>no list here</body></html>")
            empty = record.recent_rows(page)
            b.close()
        self.assertEqual(len(got), 10)
        self.assertTrue(all(g["iso_date"] and g["description"] for g in got))
        self.assertIn({"iso_date": "2026-10-03", "description": "UPI/P2M/660266819314/DEMO FUND/HDFC BANK", "amount": -1000.0}, got)
        self.assertEqual(empty, [])


if __name__ == "__main__":
    unittest.main()


def test_plan_windows_default_and_full():
    from datetime import date
    from src.statements import plan_windows, MAX_RANGE_DAYS
    today = date(2026, 12, 5)
    assert plan_windows(today, date(2026, 12, 1), False) == [(date(2026, 11, 24), today)]
    # a last row older than a year is capped at one 364-day window
    (s, e), = plan_windows(today, date(2020, 1, 1), False)
    assert (e - s).days == MAX_RANGE_DAYS
    full = plan_windows(today, date(2026, 12, 1), True)
    assert full[0] == (date(2025, 12, 6), today)
    assert all((a[0] - b[1]).days == 1 for a, b in zip(full, full[1:]))
    assert plan_windows(today, None, False) == full
