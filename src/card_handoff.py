"""Credit card in a plain Google Chrome, with no automation attached, and no window closed.

Why: the Axis card site blocks automation on the card page (devtools-opened).
So: 1. Playwright logs in and captures the card's one-time link. The page's
window.open call is recorded, so no card tab is opened or closed in the login window.
2. The link opens in a plain Chrome window with its own empty profile folder
(output/card-chrome-profile), so two windows can run at once.
3. The card window is captured with grim and read with tesseract (private, output/debug/).
4. The login window stays open until you press Enter. Nothing is logged out.
AXIS_CARD_WAIT=<seconds> sets how long to wait for the card page (default 30)."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

from . import browser, cards, config, login, popups
from .guard import RunLog, card_tab_allowed, install_page_guards, read_line

WAIT_S = int(os.environ.get("AXIS_CARD_WAIT", "30"))
CHROME = "google-chrome-stable"
CARD_PROFILE = config.OUTPUT_DIR / "card-chrome-profile"


def plain_chrome_command(link: str) -> list[str]:
    """Opens the link in plain Chrome, with its own profile folder, in a normal window."""
    return [CHROME, f"--user-data-dir={CARD_PROFILE}", "--no-first-run",
            "--no-default-browser-check", "--new-window", link]


def copy_login_cookies() -> bool:
    """Copies the login profile's cookies (and the key that opens them) into the card
    profile, so the card window starts with the Axis device cookies. False on failure."""
    import shutil
    src = browser.PROFILE_DIR
    dst = CARD_PROFILE / "Default"
    try:
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "Default" / "Cookies", dst / "Cookies")
        shutil.copy2(src / "Local State", CARD_PROFILE / "Local State")
        return True
    except OSError as exc:
        print(f"Cookies not copied: {exc}", flush=True)
        return False


def window_geometry() -> str | None:
    """"x,y WxH" of the Chrome window that shows the card (hyprctl), or None."""
    try:
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=10).stdout
        for c in json.loads(out or "[]"):
            if "olive" in c.get("title", ""):
                x, y = c["at"]
                w, h = c["size"]
                return f"{x},{y} {w}x{h}"
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        pass
    return None


def capture(last4: str) -> tuple[str, str]:
    """Screenshot of the card window (or the whole screen) and its text (tesseract)."""
    folder = config.OUTPUT_DIR / "debug"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = folder / f"{stamp}-plain-card-{last4}"
    png = f"{base}.png"
    geo = window_geometry()
    subprocess.run(["grim", "-g", geo, png] if geo else ["grim", png], check=True, timeout=30)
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
        CARD_PROFILE.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            context, page = browser.open_chrome(p)
            install_page_guards(context, page)
            # The login window is NOT closed: it stays open until you press Enter at the end.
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
            copy_login_cookies()
            print(f"****{last4}: opening the card in a plain Chrome window (new profile). Nothing is closed.", flush=True)
            subprocess.Popen(plain_chrome_command(link), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(WAIT_S)
            png, txt = capture(last4)
            print(f"Screenshot: {png}", flush=True)
            if os.path.exists(txt):
                print(f"Text: {txt}", flush=True)
            print("The login window stays open. Press Enter here when you are done with it.", flush=True)
            read_line("Press Enter to end this script (this closes the login window): ",
                      hidden=False, timeout=3600)
        code = 0
        return 0
    finally:
        runlog.finish("done" if code == 0 else "error", "axis-card run ended", code)


if __name__ == "__main__":
    sys.exit(run())
