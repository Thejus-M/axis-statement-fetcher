"""Entry point: .venv/bin/python -m src.main

Logs in (password, then the Login OTP), reads the Accounts page balance and
the detailed statement for the last 364 days, checks the statement is
complete (row count and running balance), and writes the output the
Transactions widget reads (axis_transactions.json,
axis_account_balances.json, axis-fetch-status.json). The status file always
ends as done, error or cancelled (see guard.run_main)."""
import sys
from contextlib import suppress

from playwright.sync_api import sync_playwright

from . import browser, cards, config, login, popups, record, statements, transactions
from .guard import ActionNeeded, FetchError, fail, install_page_guards, run_main

ACCOUNTS_NAV = "#navList1"
LOGOUT_BUTTON = ".logoutButtonDesktop"


def run() -> str:
    if not config.AXIS_USERNAME or not config.AXIS_PASSWORD:
        raise ActionNeeded("Set AXIS_USERNAME and AXIS_PASSWORD in the project's .env file.")
    record.write_status("starting", "Opening Axis…")
    with sync_playwright() as p:
        b = browser.launch(p, record.write_status)
        context, page = browser.new_page(b)
        install_page_guards(context, page)
        logged_in = False
        try:
            login.open_login_page(page)
            record.write_status("logging-in", "Logging in to Axis…")
            login.login(page)
            logged_in = True

            record.write_status("reading-accounts", "Reading your Axis account…")
            popups.dismiss(page)
            try:
                page.locator(ACCOUNTS_NAV).click(timeout=15000)
                page.locator(record.BALANCE_SELECTOR).first.wait_for(state="visible", timeout=30000)
            except Exception:
                popups.dismiss(page)
                fail(page, config.OUTPUT_DIR, "accounts", "The Axis Accounts page didn't open")
            last4 = record.account_last4(page)
            balance = record.current_balance(page)
            # what the website shows now, also the payments the statement does not list yet
            recent = record.recent_rows(page)
            accounts_html = ""
            with suppress(Exception):
                accounts_html = page.content()

            record.write_status("reading-statements", "Reading detailed statements…")
            statements.open_statements_tab(page)
            statements.choose_detailed(page)
            start, end = statements.set_date_range(page)
            print(f"Date range: {start:%d %b %Y} to {end:%d %b %Y}")
            if statements.submit(page) == "empty":
                rows = []
            else:
                expected = transactions.expected_count(page)
                rows = transactions.collect_all(page, on_page=lambda: popups.dismiss(page))
                transactions.check_complete(rows, expected)

            # Only reached when the read is complete and checked. The rows first, then the payments the
            # website shows that the statement does not list yet (pending), then the balance (which works
            # out every row's balance after, pending ones too).
            added, total = record.write_transactions(
                record.to_widget_rows(rows, last4), last4, start.isoformat(), end.isoformat())
            pending = []
            if recent is not None:
                pending = record.to_pending_rows(record.missing_from_statement(recent, rows), last4)
                record.write_pending(pending, last4, since="")
            record.write_balance(last4, balance)
            note = "" if balance is not None else " (balance not read)"
            if recent is None:
                note += " (the recent list was not read)"
            if pending:
                note += f" ({len(pending)} not in the statement yet, shown as pending)"
            if record.balance_off(last4) and accounts_html:
                # the website's balance and the rows still disagree: keep the page to see why
                with suppress(Exception):
                    (config.OUTPUT_DIR / "debug_recent.html").write_text(accounts_html, encoding="utf-8")
            note += cards.run(page)
            if sys.stdout.isatty():  # the widget log gets counts only
                transactions.print_table(rows)
            return f"Axis: {added} new, {len(rows)} in the last {statements.MAX_RANGE_DAYS} days, {total} saved{note}.", added, total
        finally:
            if logged_in:
                with suppress(Exception):
                    page.locator(LOGOUT_BUTTON).first.click(timeout=5000)
                    popups.dismiss(page)
            with suppress(Exception):
                context.close()
            with suppress(Exception):
                b.close()


if __name__ == "__main__":
    run_main(run, record.write_status, "Axis", config.OUTPUT_DIR)
