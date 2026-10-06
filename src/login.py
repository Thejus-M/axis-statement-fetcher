"""Axis NetBanking login: customer ID and password from .env, then an OTP
typed at the terminal (or sent on stdin by the widget) when the page asks for
it. An empty or wrong OTP asks again. The OTP is never stored.
Selectors for the login form are confirmed from a saved page dump; the OTP
screen's markup is not yet confirmed, so a run saves it for inspection."""
import getpass
import sys

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from . import config, record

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


def _read_otp() -> str:
    """The OTP comes from the terminal (hidden input) or, from the widget,
    as one line on stdin. It is never written to a file."""
    if sys.stdin.isatty():
        return getpass.getpass("Login OTP: ").strip()
    line = sys.stdin.readline()
    if not line:
        raise RuntimeError("No OTP was sent on stdin.")
    return line.strip()


def _otp_accepted(page: Page) -> bool:
    """A correct OTP moves the page off the "Two-Factor Authentication" screen
    (its title) within a few seconds; a wrong one stays on it. The OTP inputs
    stay in the page markup after login, so their visibility can't be used."""
    for _ in range(30):
        page.wait_for_timeout(500)
        if "Two-Factor" not in page.title():
            return True
    return False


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

    boxes = page.locator(OTP_INPUT)
    message = "Enter the Login OTP from your Axis Mobile App."
    while True:
        record.write_status("otp-needed", message, digits=boxes.count())
        print(message, flush=True)
        otp = _read_otp()
        digits = boxes.count()
        if not otp.isdigit() or len(otp) != digits:
            # Empty or wrong length: ask again without touching the page.
            message = f"Enter the {digits}-digit OTP. The last entry was empty or not {digits} digits."
            continue
        for i, digit in enumerate(otp):
            boxes.nth(i).fill(digit)
        del otp
        page.locator(OTP_CONFIRM_BUTTON).click()
        if _otp_accepted(page):
            break
        message = "That OTP was wrong. Enter it again."

    record.write_status("logging-in", "OTP accepted. Opening your accounts…")
    (config.OUTPUT_DIR / "debug_otp_done.html").write_text(page.content(), encoding="utf-8")
