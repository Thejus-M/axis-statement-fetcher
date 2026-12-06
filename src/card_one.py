"""Variant 1: the card in the SAME Chrome window as the login. No route, no window.open
override, no second window or profile, no logout, nothing closed until you press Enter.
Window size is real (no viewport emulation). Saves the card tab's text, HTML and a
screenshot to output/debug/ (private). AXIS_ENGINE=patchright uses Patchright (variant 2)."""
import os
import sys
from datetime import datetime

from . import browser, cards, config, login, popups
from .guard import RunLog, card_tab_allowed, install_page_guards, read_line

ENGINE = os.environ.get("AXIS_ENGINE", "playwright")


def _sync_playwright():
    if ENGINE == "patchright":
        from patchright.sync_api import sync_playwright  # variant 2: no Runtime.enable
    else:
        from playwright.sync_api import sync_playwright
    return sync_playwright


def run() -> int:
    runlog = RunLog.start(f"AXIS-ONE-{ENGINE}", config.OUTPUT_DIR)
    code = 1
    try:
        with _sync_playwright()() as p:
            context, page = browser.open_chrome(p, no_emulation=True)
            install_page_guards(context, page)
            login.open_login_page(page)
            login.login(page)
            popups.dismiss(page)
            # The dashboard's side menu (CARDS) needs a wide page; without it the click cannot be made.
            page.set_viewport_size({"width": 1366, "height": 900})
            found = cards.list_cards(page)
            cards.note_new(found)
            print(f"{len(found)} credit card(s): " + ", ".join(f"****{c['last4']}" for c in found), flush=True)
            if not found:
                return 1
            last4 = found[0]["last4"]
            with card_tab_allowed():
                card_page = cards.open_card(page, 0, last4)
                if card_page is None:
                    print(f"****{last4}: the card tab did not open.", flush=True)
                    return 1
                card_page.wait_for_timeout(15000)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                folder = config.OUTPUT_DIR / "debug"
                folder.mkdir(parents=True, exist_ok=True)
                base = folder / f"{stamp}-one-{ENGINE}-{last4}"
                txt = base.with_suffix(".txt")
                txt.write_text(card_page.url + "\n\n" + card_page.locator("body").inner_text(), encoding="utf-8")
                base.with_suffix(".html").write_text(card_page.content(), encoding="utf-8")
                card_page.screenshot(path=str(base.with_suffix(".png")))
                for ext in (".txt", ".html", ".png"):
                    os.chmod(base.with_suffix(ext), 0o600)
                print(f"Card page URL: {card_page.url.split('?')[0]}", flush=True)
                print(f"Saved: {base}.txt/.html/.png", flush=True)
            print("Nothing is closed. Press Enter here when you are done.", flush=True)
            read_line("Press Enter to end (this closes the login window): ", hidden=False, timeout=3600)
        code = 0
        return 0
    finally:
        runlog.finish("done" if code == 0 else "error", "card-one run ended", code)


if __name__ == "__main__":
    sys.exit(run())
