"""Credit card read in a plain Google Chrome, with no automation attached.

Why: the Axis card site sends a browser that has a developer tool attached to
/link-broken?code=devtools-opened (seen 2026-12-06 in real Chrome too). So:
1. Playwright logs in (this works) and captures the card's one-time link. The
   link is never loaded in Playwright's browser.
2. Playwright closes. Nothing is attached to the browser any more.
3. Plain Chrome opens the link, with the same profile folder (Axis session kept).
4. The window is captured with grim and read with tesseract into output/debug/
   (private). No logout: logging out would end the session the card link needs.
AXIS_CARD_WAIT=<seconds> sets how long to wait for the card page (default 25)."""
import os
import subprocess
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

from . import browser, cards, config, login, popups
from .guard import RunLog, card_tab_allowed, install_page_guards

WAIT_S = int(os.environ.get("AXIS_CARD_WAIT", "25"))
CHROME = "google-chrome-stable"


def plain_chrome_command(link: str) -> list[str]:
    """The command that opens the link in plain Chrome with our profile folder."""
    # A normal window (the app window has no history and the site reads the Back button).
    return [CHROME, f"--user-data-dir={browser.PROFILE_DIR}", "--no-first-run",
            "--no-default-browser-check", "--new-window", link]


def capture(last4: str) -> tuple[str, str]:
    """Screenshot of the whole screen and its text (tesseract). Returns the two paths."""
    folder = config.OUTPUT_DIR / "debug"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = folder / f"{stamp}-plain-card-{last4}"
    png = f"{base}.png"
    subprocess.run(["grim", png], check=True, timeout=30)
    os.chmod(png, 0o600)
    subprocess.run(["tesseract", png, str(base)], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=120)
    txt = f"{base}.txt"
    if os.path.exists(txt):
        os.chmod(txt, 0o600)
    return png, txt


def run() -> int:
    runlog = RunLog.start("AXIS-CARD", config.OUTPUT_DIR)
    code = 1
    try:
        link, last4 = None, ""
        with sync_playwright() as p:
            context, page = browser.open_chrome(p)
            install_page_guards(context, page)
            try:
                login.open_login_page(page)
                login.login(page)
                popups.dismiss(page)
                found = cards.list_cards(page)
                cards.note_new(found)
                print(f"{len(found)} credit card(s): " + ", ".join(f"****{c['last4']}" for c in found), flush=True)
                if not found:
                    print("No credit card is listed on the Axis site.", flush=True)
                    return 1
                last4 = found[0]["last4"]
                with card_tab_allowed():
                    link = cards.card_link(page, 0, last4)
                if link is None:
                    print(f"****{last4}: no card link was seen; nothing to open.", flush=True)
                    return 1
            finally:
                # Playwright closes here: from now on nothing is attached to the browser.
                context.close()
        print(f"****{last4}: opening the card in plain Chrome (no automation attached).", flush=True)
        subprocess.Popen(plain_chrome_command(link), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(WAIT_S)
        png, txt = capture(last4)
        print(f"Screenshot: {png}", flush=True)
        if os.path.exists(txt):
            print(f"Text: {txt}", flush=True)
        code = 0
        return 0
    finally:
        runlog.finish("done" if code == 0 else "error", "axis-card run ended", code)


if __name__ == "__main__":
    sys.exit(run())
