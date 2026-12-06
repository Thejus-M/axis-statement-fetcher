"""Headless Chromium, set up exactly like the HDFC fetcher's (which works
headless): Chromium's full headless mode, automation flag off, a regular
desktop Chrome user-agent, a desktop viewport. No window opens.
AXIS_HEADED=1 shows the window, e.g. to watch a run or debug a page."""
import os

from playwright.sync_api import Browser, Playwright

from . import config
from .guard import launch_with_install

# Same desktop user-agent as the HDFC fetcher: sites refuse Playwright's
# default headless one.
_DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
HEADED = os.environ.get("AXIS_HEADED") == "1"


def launch(playwright: Playwright, on_status=None) -> Browser:
    # channel="chromium" is Chromium's full headless mode. launch_with_install
    # downloads the browser build first when a rebuilt .venv has a newer
    # playwright than the one the cached build belongs to.
    return launch_with_install(lambda: playwright.chromium.launch(
        headless=not HEADED,
        channel="chromium",
        args=["--disable-blink-features=AutomationControlled"],
    ), on_status)


def new_page(browser: Browser):
    context = browser.new_context(
        user_agent=_DESKTOP_USER_AGENT,
        viewport={"width": 1366, "height": 900},
        device_scale_factor=3,
    )
    return context, context.new_page()


# The real Google Chrome, with its own profile folder kept between runs (not the
# user's everyday Chrome profile: that one holds the Google account). Axis sees a
# normal Chrome: no spoofed user agent, no automation switch.
PROFILE_DIR = config.OUTPUT_DIR / "chrome-profile"


def mode() -> str:
    """"chrome" (default: real Google Chrome) or "chromium" (Playwright's own, headless)."""
    return os.environ.get("AXIS_BROWSER", "chrome")


def open_chrome(playwright: Playwright, no_emulation: bool = False):
    """(context, page) in real Google Chrome, shown on screen. The profile folder
    keeps Axis's cookies between runs. Closing the context ends the browser.
    no_emulation: no viewport override; the real window size is used (the card
    site compares the window with the page size, so emulation can look like devtools)."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(PROFILE_DIR, 0o700)
    args = ["--no-first-run", "--no-default-browser-check", "--disable-blink-features=AutomationControlled"]
    size = {"no_viewport": True} if no_emulation else {"viewport": {"width": 1366, "height": 900}}
    if no_emulation:
        args.append("--window-size=1366,900")
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        channel="chrome",
        headless=False,
        ignore_default_args=["--enable-automation"],
        chromium_sandbox=True,  # no --no-sandbox flag, so Chrome shows no warning banner
        args=args,
        **size,
    )
    page = context.pages[0] if context.pages else context.new_page()
    return context, page
