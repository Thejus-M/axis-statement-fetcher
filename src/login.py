"""Axis NetBanking login: customer ID and password from .env, then an OTP
typed at the terminal when the page asks for it. The OTP is never stored.
Selectors for the login form are confirmed from a saved page dump; the OTP
screen's markup is not yet confirmed, so a run saves it for inspection."""
import getpass
import sys

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from . import config

CUSTOMER_ID_INPUT = "#custid"
PASSWORD_INPUT = "#pass"
LOGIN_BUTTON = "#APLOGIN"
# Two-factor screen ("Enter Mobile App Code for Login"): six single-digit boxes
# (confirmed from the saved page) and a Confirm button that enables when full.
OTP_INPUT = "input.designotp"
OTP_CONFIRM_BUTTON = 'button:has-text("Confirm")'


def login(page: Page) -> None:
    if not config.AXIS_USERNAME or not config.AXIS_PASSWORD:
        raise RuntimeError("Set AXIS_USERNAME and AXIS_PASSWORD in the project's .env file.")

    page.locator(CUSTOMER_ID_INPUT).fill(config.AXIS_USERNAME)
    page.locator(PASSWORD_INPUT).fill(config.AXIS_PASSWORD)
    page.locator(LOGIN_BUTTON).click()
    page.wait_for_timeout(3000)

    _enter_otp(page)


def _enter_otp(page: Page) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    try:
        page.wait_for_selector(OTP_INPUT, state="visible", timeout=20000)
    except PlaywrightTimeoutError:
        (config.OUTPUT_DIR / "debug_after_login.html").write_text(page.content(), encoding="utf-8")
        raise RuntimeError(
            "No OTP screen appeared after login. The page was saved to "
            "output/debug_after_login.html for inspection."
        )

    print("Generate a Login OTP in your Axis Mobile App, then type it here.", flush=True)
    # From the widget the code arrives on stdin (a pipe, never a file). In a
    # terminal, getpass hides what is typed.
    if sys.stdin.isatty():
        otp = getpass.getpass("Login OTP: ").strip()
    else:
        otp = sys.stdin.readline().strip()
    boxes = page.locator(OTP_INPUT)
    if boxes.count() != len(otp) or not otp.isdigit():
        raise RuntimeError(f"Expected a {boxes.count()}-digit numeric OTP.")
    for i, digit in enumerate(otp):
        boxes.nth(i).fill(digit)
    del otp
    page.locator(OTP_CONFIRM_BUTTON).click()
    page.wait_for_timeout(3000)
    (config.OUTPUT_DIR / "debug_otp_done.html").write_text(page.content(), encoding="utf-8")
