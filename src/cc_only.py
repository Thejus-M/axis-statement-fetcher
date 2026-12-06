"""Credit cards only: .venv/bin/python -m src.cc_only (or bin/axis-cc)

Logs in, then for every credit card in the CARDS menu opens the card and saves
each tab's page to output/debug/ (card-<last4>-*.html/.png) and its text to
output/debug/card-<last4>-*.txt. Skips the savings statement, so a run takes
about a minute after the OTP. Writes nothing to the transactions database and
does not touch the widget's status file. Used to build the card reader."""
import os
import subprocess
import sys
from contextlib import suppress
from datetime import datetime

from playwright.sync_api import sync_playwright

from . import browser, cards, config, login, popups
from .guard import RunLog, card_tab_allowed, install_page_guards, read_line

LOGOUT_BUTTON = ".logoutButtonDesktop"


def _status(*_a, **_k) -> None:  # keep the widget's status file untouched
    pass


def _save_text(page, last4: str, label: str) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = config.OUTPUT_DIR / "debug" / f"{stamp}-card-{last4}-{label}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page.locator("body").inner_text(), encoding="utf-8")
    path.chmod(0o600)
    print("text saved:", path, flush=True)


def run() -> int:
    # Without a run log the card tab's diagnostic lines (cards._watch) go nowhere.
    runlog = RunLog.start("AXIS-CC", config.OUTPUT_DIR)
    with sync_playwright() as p:
        b = None
        if browser.mode() == "chrome":
            context, page = browser.open_chrome(p)
        else:
            b = browser.launch(p, _status)
            context, page = browser.new_page(b)
        install_page_guards(context, page)
        logged_in = False
        try:
            login.open_login_page(page)
            login.login(page)
            logged_in = True
            popups.dismiss(page)
            found = cards.list_cards(page)
            print(f"{len(found)} credit card(s): " + ", ".join(f"****{c['last4']} {c['name']}" for c in found), flush=True)
            cards.note_new(found)
            if os.environ.get("AXIS_CARD_BROWSER", "tab") == "zen":
                # The card opens in the default browser (Zen), which Axis accepts when a person logs in.
                # Our browser only takes the card's link; it does not read the card in this mode.
                for i, c in enumerate(found):
                    with card_tab_allowed():
                        link = cards.card_link(page, i, c["last4"])
                    if link is None:
                        print(f"****{c['last4']}: no card link seen; nothing opened.", flush=True)
                        continue
                    subprocess.Popen(["xdg-open", link], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    print(f"****{c['last4']} is open in your default browser. Look at it, "
                          "then press Enter here to log out.", flush=True)
                    read_line("Press Enter to log out: ", hidden=False, timeout=600)
                return 0
            failed = 0
            for i, c in enumerate(found):
                # The card's own tab must stay open while it is read (the page guard closes other new tabs).
                with card_tab_allowed():
                    card_page = cards.open_card(page, i, c["last4"])
                    if card_page is None:
                        print(f"****{c['last4']}: card page did not open (flyout saved)", flush=True)
                        failed += 1
                        continue
                    try:
                        card_page.wait_for_timeout(6000)
                        popups.dismiss(card_page)
                        _save_text(card_page, c["last4"], "main")
                        cards._save_tabs(card_page, c["last4"])
                        _save_text(card_page, c["last4"], "last-tab")
                        # The card tab stays open until you press Enter: you can look at it in the window.
                        print(f"****{c['last4']} card tab is open. Look at it, then press Enter here to log out.",
                              flush=True)
                        read_line("Press Enter to log out: ", hidden=False, timeout=600)
                    finally:
                        if card_page is not page:
                            with suppress(Exception):
                                card_page.close()
            return 1 if failed else 0
        finally:
            if logged_in:
                with suppress(Exception):
                    page.locator(LOGOUT_BUTTON).first.click(timeout=5000)
                    popups.dismiss(page)
            with suppress(Exception):
                context.close()
            if b is not None:
                with suppress(Exception):
                    b.close()
            runlog.finish("done", "axis-cc run ended", 0)


if __name__ == "__main__":
    sys.exit(run())
