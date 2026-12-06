"""The page guard closes new tabs, except a card's own tab inside card_tab_allowed()."""
import unittest

from src import guard


class FakePage:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True

    def on(self, *_a, **_k):
        pass

    def set_default_timeout(self, *_a):
        pass

    def set_default_navigation_timeout(self, *_a):
        pass


class FakeContext:
    def __init__(self):
        self.handlers = {}

    def on(self, event, fn):
        self.handlers[event] = fn

    def open_tab(self):
        tab = FakePage()
        self.handlers["page"](tab)
        return tab


class TabGuardTest(unittest.TestCase):
    def setUp(self):
        self.ctx = FakeContext()
        self.main = FakePage()
        guard.install_page_guards(self.ctx, self.main)

    def test_stray_tab_is_closed(self):
        tab = self.ctx.open_tab()
        self.assertTrue(tab.closed)

    def test_card_tab_stays_open_inside_block(self):
        with guard.card_tab_allowed():
            tab = self.ctx.open_tab()
        self.assertFalse(tab.closed)

    def test_flag_is_cleared_after_block(self):
        with guard.card_tab_allowed():
            pass
        tab = self.ctx.open_tab()
        self.assertTrue(tab.closed)

    def test_flag_is_cleared_after_exception(self):
        with self.assertRaises(RuntimeError):
            with guard.card_tab_allowed():
                raise RuntimeError("boom")
        self.assertFalse(guard._card_tab_allowed[0])

    def test_main_page_is_never_closed(self):
        with guard.card_tab_allowed():
            self.ctx.handlers["page"](self.main)
        self.assertFalse(self.main.closed)


if __name__ == "__main__":
    unittest.main()
