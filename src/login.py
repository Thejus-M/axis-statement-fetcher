"""Axis NetBanking login: customer ID and password from .env, then the
6-digit Mobile App Code typed at the terminal (or sent on stdin by the
widget). Selectors are confirmed from saved page dumps.

Safety rules: a rejected password or a locked account stops at once (a
retry can lock the account); at most 3 wrong codes; a code nobody enters
within 5 minutes ends the run; the widget can send "resend" for a new code.
Login only counts as done once the dashboard's ACCOUNTS menu is visible."""
import re
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from . import config, human, popups, record
from .guard import ActionNeeded, FetchError, drain_stdin, dump, fail, first_line, read_clipboard, read_otp

CUSTOMER_ID_INPUT = "#custid"
PASSWORD_INPUT = "#pass"
LOGIN_BUTTON = "#APLOGIN"
CAPTCHA_INPUT = ".captcha-input input, input.captcha-input"
# Two-factor screen ("Enter Mobile App Code for Login"): six single-digit boxes
# and a Confirm button that enables when they are full; RESEND OTP link.
OTP_INPUT = "input.designotp"
OTP_CONFIRM_BUTTON = "button:has-text('Confirm')"
# The SMS-OTP page (2026-12-06) calls it "Submit"; disabled until the six boxes are full.
OTP_SUBMIT_BUTTON = "button.submitbtn[id^='otp_CNFOTP']"
OTP_RESEND = "#resendOTP"
DASHBOARD_READY = "#navList1"
ERROR_TEXT = "mat-error:visible, .mat-snack-bar-container:visible, .error-msg:visible, .toast-message:visible"

MAX_WRONG_OTPS = 3
MAX_RESENDS = 2
OTP_WAIT_S = 300
# What the clipboard holds before Axis sends the OTP: a code there now is not this login's.
_clip_before_otp = ""


def open_login_page(page: Page) -> None:
    """Opens the login page, retrying network failures and slow loads twice."""
    pauses = (5, 15)
    for attempt in range(len(pauses) + 1):
        last = attempt == len(pauses)
        try:
            response = page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        except PlaywrightError as exc:
            if last:
                raise FetchError(f"Can't reach Axis NetBanking ({first_line(exc, 80)}).")
            time.sleep(pauses[attempt])
            continue
        if response is not None and response.status >= 500:
            raise FetchError(f"Axis NetBanking returned HTTP {response.status}. Try again later.")
        try:
            page.locator(CUSTOMER_ID_INPUT).wait_for(state="visible", timeout=30000)
            return
        except PlaywrightTimeoutError:
            if "access denied" in page.title().lower():
                raise FetchError("Axis blocked the request (Access Denied). Try again later.")
            popups.dismiss(page)
            if last:
                fail(page, config.OUTPUT_DIR, "login-page", "The Axis login page didn't load")
            time.sleep(pauses[attempt])


def _wait_any(page: Page, checks: dict, timeout_s: float) -> str | None:
    """Name of the first check whose locator is visible, polling every 250 ms."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for name, locator in checks.items():
            if locator.count() and locator.first.is_visible():
                return name
        page.wait_for_timeout(250)
    return None


def _error_text(page: Page) -> str:
    errors = page.locator(ERROR_TEXT)
    return " ".join(" ".join(errors.nth(i).inner_text().split()) for i in range(errors.count()))


LOGIN_TO_SELECT = "mat-select[formcontrolname='menuKey']"


def choose_login_to(page: Page, option: str) -> None:
    """The login page's "Login directly to" box: pick an option (e.g. "Credit Cards")
    before Login, so the login goes straight to that part of the site."""
    select = page.locator(LOGIN_TO_SELECT).first
    if not select.count():
        raise FetchError("The login page has no 'Login directly to' box.")
    select.click(timeout=8000)
    page.locator("mat-option").filter(has_text=option).first.click(timeout=8000)
    print(f"Login directly to: {option}", flush=True)


def _otp_dialog_open(page: Page) -> bool:
    """True while the Axis OTP dialog is on screen (its text or its boxes)."""
    dialog = page.locator("mat-dialog-container, .cdk-overlay-container [role=dialog]")
    try:
        if page.locator(OTP_INPUT).count() and page.locator(OTP_INPUT).first.is_visible():
            return True
        return dialog.count() > 0 and bool(re.search(r"Enter OTP|OTP Sent", dialog.first.inner_text(), re.I))
    except Exception:
        return False


def login(page: Page, login_to: str | None = None) -> None:
    popups.dismiss(page)
    human.pause(1.5, 3.5, page)          # a person reads the page first
    human.type_text(page.locator(CUSTOMER_ID_INPUT), config.AXIS_USERNAME)
    human.pause(0.5, 1.5, page)
    human.type_text(page.locator(PASSWORD_INPUT), config.AXIS_PASSWORD)
    if page.locator(CAPTCHA_INPUT).count() and page.locator(CAPTCHA_INPUT).first.is_visible():
        raise ActionNeeded("Axis is asking for a CAPTCHA. Log in once on the Axis website, then fetch again.")
    human.pause(0.6, 1.6, page)
    if login_to:
        choose_login_to(page, login_to)
    global _clip_before_otp
    _clip_before_otp = re.sub(r"\s", "", read_clipboard())
    human.click(page.locator(LOGIN_BUTTON))

    outcome = _wait_any(page, {
        "otp": page.locator(OTP_INPUT),
        "home": page.locator(DASHBOARD_READY),
        "error": page.locator(ERROR_TEXT),
        "popup": page.locator(popups.DIALOGS),
    }, timeout_s=30)
    if outcome in ("error", "popup"):
        if _otp_dialog_open(page):
            # The OTP dialog, not a popup: wait for its boxes instead of closing it.
            outcome = _wait_any(page, {"otp": page.locator(OTP_INPUT)}, 20)
        else:
            popups.dismiss(page)  # raises for locked / wrong password / maintenance
    if outcome in ("error", "popup"):
        text = _error_text(page)
        if re.search(r"invalid|incorrect|wrong", text, re.I):
            raise ActionNeeded("Axis rejected the customer ID or password in .env. "
                               "Stopped after one try so the account doesn't lock.")
        outcome = _wait_any(page, {"otp": page.locator(OTP_INPUT), "home": page.locator(DASHBOARD_READY)}, 15)
    if outcome == "home":
        return _after_login(page)
    if outcome != "otp":
        if page.locator(CAPTCHA_INPUT).count() and page.locator(CAPTCHA_INPUT).first.is_visible():
            raise ActionNeeded("Axis is asking for a CAPTCHA. Log in once on the Axis website, then fetch again.")
        fail(page, config.OUTPUT_DIR, "after-login", "No OTP screen appeared after login")
    _enter_otp(page)
    _after_login(page)


SECURITY_TITLE = "Verification of Security Questions"
SECURITY_INPUT = "input:visible:not([type=hidden]):not([type=checkbox]):not([type=radio])"


def _security_answers() -> list[tuple[str, str]]:
    pairs = []
    for part in config.AXIS_SECURITY_ANSWERS.split(";"):
        key, _, answer = part.partition("=")
        if key.strip() and answer.strip():
            pairs.append((key.strip().lower(), answer.strip()))
    return pairs


def _on_security_page(page: Page) -> bool:
    try:
        return SECURITY_TITLE.lower() in page.locator("body").inner_text(timeout=2000).lower()
    except PlaywrightError:
        return False


def answer_security_questions(page: Page) -> bool:
    """Axis shows "Verification of Security Questions" (a full page, not a
    popup) when it sees a new browser. Answers it from AXIS_SECURITY_ANSWERS
    in .env. Returns False when that page is not showing. An unknown question
    stops the run with the question's text and the .env line to add, and the
    page is saved; the answers are never printed."""
    try:
        body = page.locator("body").inner_text(timeout=2000)
    except PlaywrightError:
        return False
    if SECURITY_TITLE.lower() not in body.lower():
        return False
    questions = [" ".join(q.split()) for q in re.findall(r"Q\d+\s*\.\s*(.+?\?)", body)]
    inputs = page.locator(SECURITY_INPUT)
    if not questions or not inputs.count():
        fail(page, config.OUTPUT_DIR, "security-questions", "Axis asked security questions that I could not read")
    known = _security_answers()
    chosen = []
    for question in questions:
        answer = next((a for key, a in known if key in question.lower()), None)
        if answer is None:
            raise ActionNeeded(
                f"Axis asks a security question: \"{question}\". Add its answer to .env as "
                "AXIS_SECURITY_ANSWERS=\"<word from the question>=<answer>\" (separate more with ;), "
                "then fetch again.")
        chosen.append(answer)
    record.write_status("logging-in", "Answering the Axis security question…")
    for i, answer in enumerate(chosen[:inputs.count()]):
        human.type_text(inputs.nth(i), answer)
    del chosen
    confirm = page.locator(OTP_CONFIRM_BUTTON).first
    human.pause(0.5, 1.2, page)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            ready = confirm.is_visible() and confirm.is_enabled() \
                and "mat-button-disabled" not in (confirm.get_attribute("class") or "")
        except PlaywrightError:
            ready = False        # the page changed under us
        if ready:
            break
        if not _on_security_page(page):
            return True          # Axis already moved on
        page.wait_for_timeout(300)
    else:
        fail(page, config.OUTPUT_DIR, "security-confirm", "The Confirm button on the Axis security page never became active")
    human.click(confirm)
    page.wait_for_timeout(1500)
    if _on_security_page(page) and _error_text(page):
        raise ActionNeeded("Axis refused the security answer in .env. Check AXIS_SECURITY_ANSWERS, then fetch again. "
                           "Stopped so Axis doesn't lock the login.")
    return True


def _after_login(page: Page) -> None:
    record.write_status("logging-in", "Logged in. Opening your accounts…")
    popups.dismiss(page)  # offers, KYC/profile nags, password-expiry reminders
    for _ in range(3):    # a new-browser question page, then maybe a "What's New" popup after it
        if not answer_security_questions(page):
            break
        popups.dismiss(page)


def _shown(page: Page, selector: str) -> bool:
    loc = page.locator(selector)
    return loc.count() > 0 and loc.first.is_visible()


def _otp_result(page: Page) -> str:
    """"ok" once the dashboard shows; "wrong" if the code was refused;
    "expired"; "kicked" if Axis sent us back to the login form.
    The login form sits under the OTP dialog while Axis checks the code, so
    it counts as "kicked" only once the OTP boxes are gone for 3 s."""
    deadline = time.monotonic() + 45
    gone_since = None
    while time.monotonic() < deadline:
        if _shown(page, DASHBOARD_READY) or "Dashboard" in page.title():
            return "ok"
        if _shown(page, CUSTOMER_ID_INPUT) and not _shown(page, OTP_INPUT):
            gone_since = gone_since or time.monotonic()
            if time.monotonic() - gone_since >= 3:
                return "kicked"
        else:
            gone_since = None
        if answer_security_questions(page):
            continue
        text = _error_text(page)
        if re.search(r"expired|time ?out", text, re.I):
            return "expired"
        if re.search(r"attempts|exceeded|locked", text, re.I):
            raise ActionNeeded("Too many wrong codes; Axis ended the login. Wait a while, then fetch again.")
        if text:
            return "wrong"
        if page.locator(popups.DIALOGS).count():
            popups.dismiss(page)
        page.wait_for_timeout(500)
    return "wrong" if "Two-Factor" in page.title() else "kicked"


def _resend(page: Page) -> bool:
    link = page.locator(OTP_RESEND)
    if link.count() and link.first.is_visible():
        link.first.click()
        return True
    return False


def _enter_otp(page: Page) -> None:
    boxes = page.locator(OTP_INPUT)
    digits = boxes.count()
    wrong = resends = 0
    message = "Enter the Login OTP sent to your mobile."
    auto_note = " It fills in by itself when the SMS arrives."
    baseline = _clip_before_otp
    print("OTP page saved:", dump(page, config.OUTPUT_DIR, "otp-page"), flush=True)  # before any digit is typed
    while True:
        record.write_status("otp-needed", message + auto_note, digits=digits, auto=True)
        print(message, flush=True)
        drain_stdin()
        otp, source = read_otp("Login OTP (or 'resend'): ", digits, OTP_WAIT_S, baseline)
        if otp is None:
            raise FetchError(f"No OTP came within {OTP_WAIT_S // 60} minutes.")
        if source == "clipboard":
            print("OTP taken from the clipboard (sms-otp-clip).", flush=True)
            record.write_status("otp-filled", "OTP filled in from the SMS.")
        # A code that fails must not be picked up again from the clipboard.
        baseline = otp if source == "clipboard" else (re.sub(r"\s", "", read_clipboard()) or baseline)
        if otp.lower() in ("r", "resend"):
            if resends < MAX_RESENDS and _resend(page):
                resends += 1
                message = "A new code was requested. Enter it when it arrives."
            else:
                message = "A new code can't be requested right now. Enter the current one."
            continue
        if not otp.isdigit() or len(otp) != digits:
            message = f"Enter the {digits}-digit OTP. The last entry was empty or not {digits} digits."
            continue
        print(f"OTP received from the {source}; typing it in {digits} boxes.", flush=True)
        for i, digit in enumerate(otp):
            human.type_text(boxes.nth(i), digit)
        del otp
        # Diagnostics: how many digits each box holds (never the digits themselves).
        print(f"Boxes hold {[len(boxes.nth(i).input_value()) for i in range(digits)]} characters.", flush=True)
        submit = page.locator(OTP_SUBMIT_BUTTON).first
        try:
            submit.wait_for(state="visible", timeout=10000)
            page.wait_for_function("el => !el.disabled && !el.classList.contains('mat-button-disabled')",
                                   arg=submit.element_handle(), timeout=10000)
        except PlaywrightTimeoutError:
            # Still disabled after 10 s: say why, keep a page dump, and try Enter once.
            print(f"Submit button not enabled (count: {submit.count()}, visible: {submit.is_visible() if submit.count() else False}); "
                  "pressed Enter in the last box.", flush=True)
            dump(page, config.OUTPUT_DIR, "otp-submit")
            boxes.nth(digits - 1).press("Enter")
        else:
            human.click(submit)
        record.write_status("otp-checking", "Checking the OTP…")
        result = _otp_result(page)
        if result == "ok":
            return
        if result == "kicked":
            print(f"Back on the login page: {page.title()!r} at {page.url.split('?')[0]}", flush=True)
            fail(page, config.OUTPUT_DIR, "after-otp", "Axis returned to the login page after the OTP. Fetch again")
        for i in range(digits):
            boxes.nth(i).fill("")
        if result == "expired":
            if resends < MAX_RESENDS and _resend(page):
                resends += 1
                message = "That code expired. A new one was sent; enter it."
                continue
            raise FetchError("The OTP expired. Fetch again.")
        wrong += 1
        if wrong >= MAX_WRONG_OTPS:
            raise ActionNeeded(f"{wrong} wrong OTPs; stopped so Axis doesn't lock the login. Fetch again later.")
        message = f"That OTP was wrong (try {wrong} of {MAX_WRONG_OTPS}). Enter it again."
