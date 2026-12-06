"""The card opens in plain Chrome, with our profile and as its own window."""
import unittest

from src import card_handoff
from src.card_handoff import plain_chrome_command


class PlainChromeTest(unittest.TestCase):
    def test_command_uses_profile_and_app_window(self):
        cmd = plain_chrome_command("https://olive.axis.bank.in/?ssoId=x")
        self.assertEqual(cmd[0], "google-chrome-stable")
        self.assertIn("--user-data-dir=" + str(card_handoff.CARD_PROFILE), cmd)
        self.assertIn("https://olive.axis.bank.in/?ssoId=x", cmd)
        self.assertNotIn("--remote-debugging-port", " ".join(cmd))


if __name__ == "__main__":
    unittest.main()


import tempfile
from pathlib import Path
from unittest import mock


class CookieCopyTest(unittest.TestCase):
    def test_login_cookies_are_copied_to_card_profile(self):
        from src import card_handoff
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "login"; dst = Path(tmp) / "card"
            (src / "Default").mkdir(parents=True)
            (src / "Default" / "Cookies").write_bytes(b"cookies")
            (src / "Local State").write_text("{}")
            with mock.patch.object(browser, "PROFILE_DIR", src), mock.patch.object(card_handoff, "CARD_PROFILE", dst):
                self.assertTrue(card_handoff.copy_login_cookies())
            self.assertEqual((dst / "Default" / "Cookies").read_bytes(), b"cookies")
            self.assertTrue((dst / "Local State").exists())

    def test_missing_cookies_return_false(self):
        from src import card_handoff
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(browser, "PROFILE_DIR", Path(tmp) / "none"), mock.patch.object(card_handoff, "CARD_PROFILE", Path(tmp) / "card"):
                self.assertFalse(card_handoff.copy_login_cookies())
