"""Saves Axis data into the shared transactions database (see src/store.py
and omarchy-transactions/txdb), and writes the progress file the widget
shows while a fetch runs."""
import hashlib
import re
from datetime import datetime

from playwright.sync_api import Page

from . import config
from . import store
from .guard import FetchError, atomic_write_json
from .transactions import Txn

STATUS_FILE = "axis-fetch-status.json"

BALANCE_SELECTOR = ".currBalVal"
_BALANCE_RE = re.compile(r"Current balance\s*₹\s*(-?[\d,]+\.\d{2})")
_AMOUNT_RE = re.compile(r"(-)?\s*₹?\s*([\d,]+\.\d{2})")
_ACCOUNT_RE = re.compile(r"(\d{10,})\s*(?:Savings|Current) Account")


def account_last4(page: Page) -> str:
    """Last four digits of the account, read from the accounts page. The full
    number is never stored. Stops the run if there is none, or more than one
    (the statement could then belong to a different account)."""
    text = page.locator("body").inner_text().replace("\xa0", " ")
    numbers = sorted({m[-4:] for m in _ACCOUNT_RE.findall(text)})
    if config.AXIS_ACCOUNT_LAST4:
        if config.AXIS_ACCOUNT_LAST4 not in numbers:
            raise FetchError(f"Account ending {config.AXIS_ACCOUNT_LAST4} (AXIS_ACCOUNT_LAST4) is not on the Accounts page.")
        return config.AXIS_ACCOUNT_LAST4
    if not numbers:
        raise FetchError("Couldn't read the Axis account number on the Accounts page.")
    if len(numbers) > 1:
        raise FetchError("More than one Axis account found; set AXIS_ACCOUNT_LAST4 in .env to choose one.")
    return numbers[0]


def current_balance(page: Page) -> float | None:
    """The balance as shown on the accounts page; None when it can't be read
    (the saved balance is then left as it was)."""
    tile = page.locator(BALANCE_SELECTOR)
    if tile.count():
        match = _AMOUNT_RE.search(tile.first.inner_text().replace("\xa0", " "))
        if match:
            value = float(match.group(2).replace(",", ""))
            return -value if match.group(1) else value
    match = _BALANCE_RE.search(page.locator("body").inner_text().replace("\xa0", " "))
    return float(match.group(1).replace(",", "")) if match else None


def to_widget_rows(txns: list[Txn], last4: str) -> list[dict]:
    """Widget rows, oldest first. The id hashes date, description, amount and
    account; the n-th identical row on the same day gets "|n" added, so two
    real identical transactions are both kept while every id saved before
    this change (always a first occurrence) stays the same."""
    seen: dict[str, int] = {}
    rows = []
    for seq, t in enumerate(txns):
        iso = t.iso_date
        key = f"{iso}|{t.description}|{t.raw_amount}|{last4}"
        n = seen.get(key, 0)
        seen[key] = n + 1
        rows.append({
            "id": "axis-" + hashlib.sha256((key if n == 0 else f"{key}|{n}").encode("utf-8")).hexdigest()[:16],
            "date": iso,
            "merchant": t.description,
            "amount": t.amount,
            "currency": "INR",
            "bank": "AXIS",
            "accountType": "checking",
            "last4": last4,
            "source": "bank-scrape",
            "rawStatementRowId": f"{iso}|{t.raw_amount}|{t.raw_balance}",
            "balance": t.balance,
            "seq": seq,
            "raw": {"date_text": t.date, "description": t.description, "amount_text": t.raw_amount,
                    "balance_text": t.raw_balance, "occurrence": n},
        })
    return rows


def write_transactions(new_rows: list[dict], last4: str, start: str, end: str) -> tuple[int, int]:
    """Replaces this account's saved rows inside [start, end] with the rows
    just read (a complete, checked read of that window) and keeps everything
    else. Returns (rows added that weren't saved before, total saved)."""
    conn = store.conn()
    aid = store.ingest.ensure_account(conn, "AXIS", "checking", last4)
    for row in new_rows:
        row["raw"].update(window_start=start, window_end=end)
    added = store.ingest.replace_window(conn, aid, new_rows, start, end)
    return added, store.ingest.count(conn, "AXIS")


def write_balance(last4: str, balance: float | None) -> None:
    """Leaves the saved balance alone when the new one couldn't be read."""
    conn = store.conn()
    store.ingest.set_balance(conn, store.ingest.ensure_account(conn, "AXIS", "checking", last4), balance)


def write_status(stage: str, message: str = "", digits: int | None = None) -> None:
    status = {"stage": stage, "message": message, "qr": "", "card": "", "step": "",
              "updated": datetime.now().isoformat(timespec="milliseconds")}
    if digits is not None:
        status["digits"] = digits  # how many OTP boxes the widget should show
    atomic_write_json(config.OUTPUT_DIR / STATUS_FILE, status, mode=0o644)
