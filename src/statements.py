"""Opens the Statements tab, picks a detailed statement for the last 364 days
(Axis rejects ranges of 365 days or more), and scrolls until every row is loaded.
Each step saves the page and raises a clear error if its control isn't found."""
import re
from datetime import date, datetime, timedelta

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from . import config

MAX_RANGE_DAYS = 364


def _fail(page: Page, step: str) -> None:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    (config.OUTPUT_DIR / "debug_statements_failed.html").write_text(page.content(), encoding="utf-8")
    raise RuntimeError(f"Could not find the control for: {step}. Page saved to output/debug_statements_failed.html.")


def open_statements_tab(page: Page) -> None:
    tab = page.locator(".mat-tab-label", has_text="STATEMENTS").first
    try:
        tab.click(timeout=10000)
    except PlaywrightTimeoutError:
        _fail(page, "Statements tab")
    page.wait_for_timeout(3000)


def choose_detailed(page: Page) -> None:
    """Opens the "I want the" dropdown and picks the detailed statement option."""
    dropdown = page.locator("#stmt-filter-label").locator("xpath=..").locator("mat-select").first
    try:
        dropdown.click(timeout=10000)
        page.locator("mat-option", has_text="Detailed").first.click(timeout=10000)
    except PlaywrightTimeoutError:
        _fail(page, "Detailed statement option in the dropdown")
    page.wait_for_timeout(2000)


def _parse_header(text: str) -> date:
    """'Oct 2026' or 'October 2026' -> first day of that month."""
    for fmt in ("%b %Y", "%B %Y"):
        try:
            return datetime.strptime(text.strip().title(), fmt).date().replace(day=1)
        except ValueError:
            continue
    raise RuntimeError(f"Unrecognised calendar header: {text!r}")


def _pick_date(page: Page, field, target: date) -> None:
    """Opens the calendar on a date field and clicks the target day, moving the
    calendar month by month (Angular Material datepicker)."""
    field.click(timeout=10000)
    calendar = page.locator(".mat-calendar").first
    try:
        calendar.wait_for(state="visible", timeout=10000)
    except PlaywrightTimeoutError:
        _fail(page, "date calendar")
    for _ in range(24):
        header = calendar.locator(".mat-calendar-period-button").inner_text().strip()
        shown = _parse_header(header)
        wanted = target.replace(day=1)
        if shown == wanted:
            break
        button = ".mat-calendar-previous-button" if shown > wanted else ".mat-calendar-next-button"
        calendar.locator(button).click()
        page.wait_for_timeout(300)
    # Angular Material labels each day cell with its full date, e.g. "October 8, 2025".
    full_label = f"{target:%B} {target.day}, {target.year}"
    cell = calendar.locator(f'[aria-label="{full_label}"]').first
    if cell.count() == 0:
        cell = calendar.locator(".mat-calendar-body-cell-content", has_text=re.compile(rf"^{target.day}$")).first
    try:
        cell.click(timeout=10000)
    except PlaywrightTimeoutError:
        (config.OUTPUT_DIR).mkdir(exist_ok=True)
        (config.OUTPUT_DIR / "debug_calendar_failed.html").write_text(page.content(), encoding="utf-8")
        _fail(page, f"calendar day {full_label}")
    page.wait_for_timeout(500)


def set_date_range(page: Page) -> tuple[date, date]:
    end = date.today()
    start = end - timedelta(days=MAX_RANGE_DAYS)
    fields = page.locator(".dynamic-date input:visible")
    if fields.count() < 2:
        _fail(page, "From and To date fields")
    _pick_date(page, fields.nth(0), start)
    _pick_date(page, fields.nth(1), end)
    return start, end


def submit(page: Page) -> None:
    """Clicks the Go button. The label is matched exactly: a substring match on
    "Go" also matches "Logout", which is what this step clicked before."""
    button = page.get_by_role("button", name=re.compile(r"^\s*go\s*$", re.I)).first
    if button.count() == 0:
        button = page.get_by_role("button", name=re.compile(r"^\s*submit\s*$", re.I)).first
    try:
        button.click(timeout=10000)
    except PlaywrightTimeoutError:
        _fail(page, "Go / Submit button")
    page.wait_for_timeout(4000)


def load_all_rows(page: Page, max_rounds: int = 200) -> None:
    """Scrolls the table until its row count stops growing."""
    previous = -1
    for _ in range(max_rounds):
        count = page.locator("mat-row").count()
        if count == previous:
            return
        previous = count
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(1500)
