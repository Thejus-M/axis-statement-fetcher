"""Axis runs in real Google Chrome by default; the profile folder is ours, not the user's everyday one."""
import os
import unittest
from unittest import mock

from src import browser, config


class FakePage:
    def __init__(self):
        self.closed = False


class FakeContext:
    def __init__(self):
        self.pages = [FakePage()]
        self.closed = False

    def new_page(self):
        return FakePage()

    def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self):
        self.kwargs = None

    def launch_persistent_context(self, **kwargs):
        self.kwargs = kwargs
        return FakeContext()


class FakePlaywright:
    def __init__(self):
        self.chromium = FakeChromium()


class BrowserModeTest(unittest.TestCase):
    def test_default_mode_is_chrome(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AXIS_BROWSER", None)
            self.assertEqual(browser.mode(), "chrome")

    def test_chromium_can_still_be_chosen(self):
        with mock.patch.dict(os.environ, {"AXIS_BROWSER": "chromium"}):
            self.assertEqual(browser.mode(), "chromium")

    def test_open_chrome_uses_real_chrome_profile_in_project(self):
        pw = FakePlaywright()
        context, page = browser.open_chrome(pw)
        kw = pw.chromium.kwargs
        self.assertEqual(kw["channel"], "chrome")
        self.assertFalse(kw["headless"])
        self.assertEqual(kw["user_data_dir"], str(config.OUTPUT_DIR / "chrome-profile"))
        self.assertIn("--disable-blink-features=AutomationControlled", kw["args"])
        self.assertIn("--enable-automation", kw["ignore_default_args"])
        self.assertIs(page, context.pages[0])  # the first page is used, no extra tab
        self.assertNotIn("user_agent", kw)      # no spoofed user agent


if __name__ == "__main__":
    unittest.main()


class SandboxTest(unittest.TestCase):
    def test_chrome_runs_with_sandbox_and_no_banner_flag(self):
        pw = FakePlaywright()
        browser.open_chrome(pw)
        self.assertTrue(pw.chromium.kwargs["chromium_sandbox"])
        self.assertNotIn("--no-sandbox", pw.chromium.kwargs["args"])
