"""Saves the public Axis login page markup (no credentials used) so the login
form can be built from real selectors. Run: .venv/bin/python -m src.probe_login"""
from playwright.sync_api import sync_playwright

from . import browser, config


def main() -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = browser.launch(p)
        context, page = browser.new_page(b)
        response = page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        print("status:", response.status if response else None, "url:", page.url)
        (config.OUTPUT_DIR / "debug_login.html").write_text(page.content(), encoding="utf-8")
        print("saved output/debug_login.html")
        context.close()
        b.close()


if __name__ == "__main__":
    main()
