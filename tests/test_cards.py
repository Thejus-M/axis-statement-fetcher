from src.cards import parse_cards


def test_reads_every_credit_card():
    tiles = ["4111-XXXX-XXXX-9876\nAxis Bank Gold Credit Card\nPay bill",
             "5555-XXXX-XXXX-0042\nAxis Bank Classic Credit Card\nPay bill",
             "4111-XXXX-XXXX-9876\nAxis Bank Gold Credit Card"]
    assert parse_cards(tiles) == [
        {"last4": "9876", "name": "Axis Bank Gold Credit Card"},
        {"last4": "0042", "name": "Axis Bank Classic Credit Card"}]


def test_no_cards():
    assert parse_cards(["You do not have a Debit Card with us yet."]) == []
