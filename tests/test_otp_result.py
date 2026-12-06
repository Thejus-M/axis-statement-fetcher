"""_otp_result: the login form under the OTP dialog is not a kick-back while Axis checks the code."""
import unittest
from unittest import mock

from src import login


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t


class Loc:
    def __init__(self, page, selector):
        self.page, self.selector = page, selector

    def count(self):
        return 1

    @property
    def first(self):
        return self

    def is_visible(self):
        return self.page.visible(self.selector)


class FakePage:
    """visible(selector) decides, from the fake clock, which elements show."""
    def __init__(self, clock, visible):
        self.clock, self._visible = clock, visible

    def visible(self, selector):
        return self._visible(selector, self.clock.t)

    def locator(self, selector):
        return Loc(self, selector)

    def wait_for_timeout(self, ms):
        self.clock.t += ms / 1000

    def title(self):
        return "Login | AxisOmniChannel"


class OtpResultTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        patches = [
            mock.patch.object(login.time, "monotonic", self.clock.monotonic),
            mock.patch.object(login, "answer_security_questions", return_value=False),
            mock.patch.object(login, "_error_text", return_value=""),
            mock.patch.object(login.popups, "dismiss", return_value=None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_checking_under_dialog_then_dashboard_is_ok(self):
        # Login form and OTP boxes both show for 10 s (Axis checking), then the dashboard.
        def shown(sel, t):
            if sel == login.DASHBOARD_READY:
                return t >= 10
            return sel in (login.CUSTOMER_ID_INPUT, login.OTP_INPUT)
        self.assertEqual(login._otp_result(FakePage(self.clock, shown)), "ok")

    def test_login_form_without_dialog_is_kicked_after_three_seconds(self):
        def shown(sel, t):
            return sel == login.CUSTOMER_ID_INPUT
        self.assertEqual(login._otp_result(FakePage(self.clock, shown)), "kicked")
        self.assertGreaterEqual(self.clock.t, 3)
        self.assertLess(self.clock.t, 5)


if __name__ == "__main__":
    unittest.main()


class PopupRuleTest(unittest.TestCase):
    def test_otp_input_is_never_a_popup(self):
        from src import popups
        self.assertIn("input.designotp", popups.NOT_POPUPS)
