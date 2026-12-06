"""Test: does "Login directly to: Credit Cards" show the card inside the Axis login window?

Old idea, kept for reference: does the dashboard's CREDIT CARDS box show the card inside the Axis login window?

Logs in (Playwright), records the URL, clicks the CREDIT CARDS box on the dashboard,
then records the URL, the number of tabs, and the page text. Saves a screenshot and
the text to output/debug/ (private). Nothing is closed until you press Enter."""
import re
import sys
from datetime import datetime

from playwright.sync_api import sync_playwright

from . import browser, config, login, popups
from .guard import RunLog, install_page_guards, read_line

BOX = re.compile(r"^\s*CREDIT CARDS\s*$", re.I)


def run() -> int:
    runlog = RunLog.start("DASH-CARDS", config.OUTPUT_DIR)
    try:
        with sync_playwright() as p:
            context, page = browser.open_chrome(p)
            install_page_guards(context, page)
            login.open_login_page(page)
            login.login(page, login_to="Credit Cards")
            popups.dismiss(page)
            page.wait_for_timeout(8000)
            print(f"After login (Credit Cards): {page.url.split('?')[0]} tabs={len(context.pages)}", flush=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            folder = config.OUTPUT_DIR / "debug"
            folder.mkdir(parents=True, exist_ok=True)
            txt = folder / f"{stamp}-dash-cards.txt"
            txt.write_text(page.url + "\n\n" + page.locator("body").inner_text(), encoding="utf-8")
            txt.chmod(0o600)
            html = folder / f"{stamp}-dash-cards.html"
            html.write_text(page.content(), encoding="utf-8")
            html.chmod(0o600)
            print(f"HTML: {html}", flush=True)
            shot = folder / f"{stamp}-dash-cards.png"
            page.screenshot(path=str(shot))
            shot.chmod(0o600)
            print(f"Text: {txt}", flush=True)
            print("The login window stays open. Press Enter here when you are done.", flush=True)
            read_line("Press Enter to end (this closes the login window): ", hidden=False, timeout=3600)
        return 0
    finally:
        runlog.finish("done", "dash-cards test ended", 0)


if __name__ == "__main__":
    sys.exit(run())
