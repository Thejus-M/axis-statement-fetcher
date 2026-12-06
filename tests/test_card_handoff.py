"""The card opens in plain Chrome, with our profile and as its own window."""
import unittest

from src import browser
from src.card_handoff import plain_chrome_command


class PlainChromeTest(unittest.TestCase):
    def test_command_uses_profile_and_app_window(self):
        cmd = plain_chrome_command("https://olive.axis.bank.in/?ssoId=x")
        self.assertEqual(cmd[0], "google-chrome-stable")
        self.assertIn(f"--user-data-dir={browser.PROFILE_DIR}", cmd)
        self.assertIn("--app=https://olive.axis.bank.in/?ssoId=x", cmd)
        self.assertNotIn("--remote-debugging-port", " ".join(cmd))


if __name__ == "__main__":
    unittest.main()
