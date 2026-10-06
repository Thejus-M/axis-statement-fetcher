"""Entry point: .venv/bin/python -m src.main"""
from playwright.sync_api import sync_playwright

from . import browser, config, login


def run() -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = browser.launch(p)
        context, page = browser.new_page(b)
        page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        login.login(page)
        print("Logged in step complete. Next: read the statement pages.")
        context.close()
        b.close()


if __name__ == "__main__":
    run()
