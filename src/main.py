"""Entry point: .venv/bin/python -m src.main

Logs in (password, then the Login OTP typed at the terminal), then saves the
accounts and statements pages to output/ so their real markup can be read."""
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

from . import browser, config, login, transactions


def _save(page: Page, name: str) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    (config.OUTPUT_DIR / name).write_text(page.content(), encoding="utf-8")
    print(f"Saved output/{name}")


def run() -> None:
    with sync_playwright() as p:
        b = browser.launch(p)
        context, page = browser.new_page(b)
        page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        login.login(page)

        page.wait_for_timeout(5000)
        # Login lands on the Dashboard; the accounts list is one click away in the sidebar.
        page.get_by_text("ACCOUNTS", exact=True).first.click()
        page.wait_for_timeout(5000)
        _save(page, "debug_accounts.html")

        # Angular Material tab: <div class="mat-tab-label ..."> with the label text.
        statements = page.locator(".mat-tab-label", has_text="STATEMENTS").first
        try:
            statements.click(timeout=10000)
            page.wait_for_timeout(4000)
        except PlaywrightTimeoutError:
            print("Statements tab not found; saving the page as it is.")
        _save(page, "debug_statements.html")

        print()
        transactions.print_table(transactions.parse_rows(page))

        context.close()
        b.close()


if __name__ == "__main__":
    run()
