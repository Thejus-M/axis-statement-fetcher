"""Entry point: .venv/bin/python -m src.main

Logs in (password, then the Login OTP), reads the Accounts page balance and the
detailed statement for the last 364 days, and writes the output the Transactions
widget reads (axis_transactions.json, axis_account_balances.json,
axis-fetch-status.json). It stops paging once it reaches a transaction a
previous run already saved."""
from playwright.sync_api import Page, sync_playwright

from . import browser, config, login, record, statements, transactions


def _save(page: Page, name: str) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    (config.OUTPUT_DIR / name).write_text(page.content(), encoding="utf-8")


def run() -> None:
    record.write_status("starting", "Opening Axis…")
    with sync_playwright() as p:
        b = browser.launch(p)
        context, page = browser.new_page(b)
        page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        record.write_status("logging-in", "Logging in to Axis…")
        login.login(page)

        page.wait_for_timeout(5000)
        record.write_status("reading-accounts", "Reading your Axis account…")
        page.get_by_text("ACCOUNTS", exact=True).first.click()
        page.wait_for_timeout(5000)
        last4 = record.account_last4(page)
        record.write_balance(last4, record.current_balance(page))

        record.write_status("reading-statements", "Reading detailed statements…")
        statements.open_statements_tab(page)
        statements.choose_detailed(page)
        start, end = statements.set_date_range(page)
        print(f"Date range: {start:%d %b %Y} to {end:%d %b %Y}")
        statements.submit(page)

        known = record.known_ids()
        rows = transactions.collect_all(
            page,
            stop_when_known=lambda t: record.to_widget_row(t, last4)["id"] in known,
        )
        saved = record.write_transactions([record.to_widget_row(t, last4) for t in rows])
        record.write_status("done", f"Axis: {len(rows)} new transactions, {len(saved)} saved.")
        transactions.print_table(rows)

        context.close()
        b.close()


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        record.write_status("error", f"Axis fetch failed: {exc}")
        raise
