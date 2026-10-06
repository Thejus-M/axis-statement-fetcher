"""Opens the Statements tab, picks a detailed statement for the last 364 days
(Axis rejects ranges of 365 days or more), and scrolls until every row is loaded.
Each step saves the page and raises a clear error if its control isn't found."""
from datetime import date, timedelta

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
    option = page.get_by_text("Detailed", exact=False).first
    try:
        option.click(timeout=10000)
    except PlaywrightTimeoutError:
        _fail(page, "Detailed statement option")
    page.wait_for_timeout(1500)


def set_date_range(page: Page) -> tuple[date, date]:
    end = date.today()
    start = end - timedelta(days=MAX_RANGE_DAYS)
    fields = page.locator("input:visible")
    if fields.count() < 2:
        _fail(page, "From and To date fields")
    fields.nth(0).fill(start.strftime("%d/%m/%Y"))
    fields.nth(1).fill(end.strftime("%d/%m/%Y"))
    return start, end


def submit(page: Page) -> None:
    button = page.locator("button:visible", has_text="Go").first
    if button.count() == 0:
        button = page.locator("button:visible", has_text="Submit").first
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
