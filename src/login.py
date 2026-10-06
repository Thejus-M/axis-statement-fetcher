"""Axis NetBanking login: customer ID and password from .env, then an OTP
typed at the terminal when the page asks for it. The OTP is never stored.
Selectors for the login form are confirmed from a saved page dump; the OTP
screen's markup is not yet confirmed, so a run saves it for inspection."""
import getpass
import time

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from . import config

CUSTOMER_ID_INPUT = "#custid"
PASSWORD_INPUT = "#pass"
LOGIN_BUTTON = "#APLOGIN"
OTP_INPUT = 'input[id*="otp" i], input[name*="otp" i], input[formcontrolname*="otp" i]'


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
            "No OTP field appeared after login. The page was saved to "
            "output/debug_after_login.html for inspection."
        )

    otp = getpass.getpass("Enter the OTP Axis sent you: ").strip()
    page.locator(OTP_INPUT).first.fill(otp)
    del otp
    time.sleep(0.1)
    (config.OUTPUT_DIR / "debug_otp_page.html").write_text(page.content(), encoding="utf-8")
