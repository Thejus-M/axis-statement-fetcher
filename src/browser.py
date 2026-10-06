from playwright.sync_api import Browser, Playwright

_DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def launch(playwright: Playwright) -> Browser:
    return playwright.chromium.launch(headless=True, channel="chromium")


def new_page(browser: Browser):
    context = browser.new_context(
        user_agent=_DESKTOP_USER_AGENT,
        viewport={"width": 1366, "height": 900},
    )
    return context, context.new_page()
