"""The card link's one-time ssoId never reaches a log line."""
import unittest

from src import cards


class MaskedTest(unittest.TestCase):
    def test_query_with_ssoid_is_removed(self):
        url = "https://olive.axis.bank.in/?ssoId=e5e79681-de63-4819-9a15-0c4954915469"
        self.assertEqual(cards.masked(url), "https://olive.axis.bank.in/")
        self.assertNotIn("ssoId", cards.masked(url))

    def test_fragment_and_empty_are_handled(self):
        self.assertEqual(cards.masked("https://olive.axis.bank.in/link-broken#x"), "https://olive.axis.bank.in/link-broken")
        self.assertEqual(cards.masked(""), "")


if __name__ == "__main__":
    unittest.main()
